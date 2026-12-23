import re
import pdfplumber
from typing import Optional
from core.pdf_geometry import cell_text, credit_descriptions
from core.pdf_parser import parse_amount, _parse_davivienda_cc_date

def parse_credit(file_path: str, full_text: str, password: str | None = None) -> list[dict]:
    """Parse movements from a Davivienda credit-card statement.

    Uses pdfplumber table extraction as primary strategy.  Falls back to
    line-based regex for entries that end up in raw text instead of tables.

    Movement table columns (10):
      0: Fecha (DDMmmYYYY)
      1: DescripciÃ³n (may span lines for foreign-currency entries)
      2: Valor transacciÃ³n
      3: No. cuotas  ("1 de 1", "1 de 36", "0 de 0" for interest)
      4: Valor intereses
      5: Valor a pagar  â†’ cuota_mes
      6: Saldo pendiente â†’ valor_pendiente
      7: Lifemiles obtenidas
      8: NÃºmero de transacciÃ³n
      9: Tasa aplicada %E.A

    Payment table columns (9):
      0: Fecha  1: Total pagado + "PAGO" label  2: Compras  3: Avances
      4: Intereses  5: Intereses de mora  6: Cuota de manejo
      7: Otros cargos  8: Saldo a favor

    Other-charges table columns (4):
      0: Fecha  1: DescripciÃ³n  2: NÃºmero transacciÃ³n  3: Valor a pagar
    """
    movements: list[dict] = []
    seen: set = set()

    _DATE_RE = re.compile(r'^\d{2}[A-Za-z]{3}\d{4}$')
    # Allow compact "1de1" format as well as spaced "1 de 1"
    _CUOTAS_RE = re.compile(r'(\d+)\s*de\s*(\d+)', re.IGNORECASE)

    def _safe_amount(s: str) -> Optional[float]:
        s = (s or '').strip()
        if not s:
            return None
        try:
            return parse_amount(s)
        except Exception:
            return None

    open_kwargs: dict = {}
    if password:
        open_kwargs['password'] = password

    with pdfplumber.open(file_path, **open_kwargs) as pdf:
        for page in pdf.pages:
            for table in page.find_tables():
                extracted = table.extract()
                # Some Davivienda PDFs use merged cells: one row contains all
                # descriptions / cuotas / valores as newline-separated lists,
                # while each subsequent date row carries only the numeric cols.
                # We collect those lists here and inject them into date rows.
                pending_descriptions: list[str] = []
                pending_cuotas: list[str] = []
                pending_valor_pagar: list[str] = []

                for table_row, row in zip(table.rows, extracted):
                    # Detect merged-cell description row (no date, col 1 has \n-separated values)
                    raw1 = row[1] if len(row) > 1 else None
                    if (not (row[0] or '').strip()) and raw1 and '\n' in str(raw1):
                        # --- Option 4: cuota-anchored + annotation enrichment ---
                        # Step 1: build cuotas list first â€” it has exactly N entries,
                        # one per real transaction, so it is our anchor count.
                        raw3 = row[3] if len(row) > 3 else None
                        pending_cuotas = [c.strip() for c in str(raw3 or '').split('\n') if c.strip()]
                        n_txns = len(pending_cuotas)

                        # Step 2: walk description lines. A line is an annotation
                        # (not a new transaction) when:
                        #   (a) it starts with a digit  â†’ numeric amount (e.g. "10.00USDOLLAR")
                        #   (b) it contains a currency  â†’ text annotation (e.g. "PESO COLOMBIANO")
                        # In both cases, merge it into the previous description.
                        # Stop once we have exactly n_txns descriptions (safety guard).
                        _CURRENCY_HINTS = ('DOLLAR', 'DOLAR', 'PESO', 'EURO', 'USD', 'EUR', 'COLOMBIANO')
                        raw_descs: list[str] = []
                        for d in str(raw1).split('\n'):
                            d = d.strip()
                            if not d:
                                continue
                            is_annotation = (
                                (d[0].isdigit() and raw_descs)
                                or any(kw in d.upper() for kw in _CURRENCY_HINTS)
                            )
                            if is_annotation and raw_descs:
                                raw_descs[-1] = f"{raw_descs[-1]} ({d})"
                            elif len(raw_descs) < n_txns:
                                raw_descs.append(d)
                            elif raw_descs:
                                # Overflow line that is NOT an annotation and we already
                                # have enough entries â€” append to last as safety fallback.
                                raw_descs[-1] = f"{raw_descs[-1]} ({d})"
                        pending_descriptions = raw_descs

                        raw5 = row[5] if len(row) > 5 else None
                        pending_valor_pagar = [v.strip() for v in str(raw5 or '').split('\n') if v.strip()]
                        continue

                    # Normalise cells: join multi-line content with a space
                    cells = [
                        ' '.join(str(c).split()) if c is not None else ''
                        for c in row
                    ]
                    if not cells:
                        continue

                    if len(row) > 1 and row[1] and '\n' not in str(row[1]) and table_row.cells[1]:
                        cells[1] = cell_text(page, table_row.cells[1]) or cells[1]
                    date_raw = cells[0].strip()
                    if not _DATE_RE.match(date_raw):
                        continue

                    parsed_date = _parse_davivienda_cc_date(date_raw)
                    if not parsed_date:
                        continue

                    # Inject from pending lists when merged-cell layout leaves cols empty
                    if not cells[1] and pending_descriptions:
                        cells[1] = pending_descriptions.pop(0)
                    if not cells[3] and pending_cuotas:
                        cells[3] = pending_cuotas.pop(0)
                    if len(cells) > 5 and not cells[5] and pending_valor_pagar:
                        cells[5] = pending_valor_pagar.pop(0)

                    num_cols = len(cells)
                    row_text_lower = ' '.join(cells).lower()

                    # â”€â”€ Payment rows (Detalle aplicaciÃ³n de pagos y abonos) â”€â”€
                    # Col 1 contains the total amount + "PAGO" label.
                    col1 = cells[1] if num_cols > 1 else ''
                    if 'pago' in col1.lower() and not _CUOTAS_RE.search(cells[3] if num_cols > 3 else ''):
                        amt_m = re.search(r'\$?\s*([\d.,]+)', col1)
                        if amt_m:
                            pago_amount = _safe_amount(amt_m.group(1))
                            if pago_amount and pago_amount > 0:
                                key = (parsed_date, round(pago_amount, 2), 'PAGO')
                                movements.append({
                                    'date': parsed_date,
                                    'description': 'PAGO TARJETA',
                                    'amount': pago_amount,
                                    'type': 'Ingreso',
                                    'cuota_mes': 0.0,
                                    'valor_pendiente': 0.0,
                                    'num_cuotas_actual': None,
                                    'num_cuotas_total': None,
                                    'aplica_este_extracto': True,
                                    'es_pago_tarjeta': True,
                                    'es_diferido_anterior': False,
                                })
                        continue

                    # â”€â”€ Movement rows (Detalle de movimientos del mes) â”€â”€
                    # Col 3 must have the cuotas pattern.
                    col3 = cells[3] if num_cols > 3 else ''
                    cuotas_m = _CUOTAS_RE.search(col3)
                    if cuotas_m and num_cols >= 7:
                        description = cells[1] if num_cols > 1 else ''
                        if not description:
                            continue

                        amount_raw = cells[2] if num_cols > 2 else ''
                        valor_pagar_raw = cells[5] if num_cols > 5 else ''
                        saldo_pend_raw = cells[6] if num_cols > 6 else ''

                        amount = _safe_amount(amount_raw)
                        if amount is None or amount == 0:
                            continue

                        num_cuotas_actual = int(cuotas_m.group(1))
                        num_cuotas_total = int(cuotas_m.group(2))

                        cuota_mes = abs(_safe_amount(valor_pagar_raw) or 0.0)
                        valor_pendiente = abs(_safe_amount(saldo_pend_raw) or 0.0)

                        # For 1-of-1 purchases: if cuota_mes is $0 it means the
                        # purchase was covered by a payment already made in this
                        # billing cycle â€” it still appears in the statement but
                        # does not contribute to the amount due.
                        aplica = cuota_mes > 0
                        # A multi-cuota entry with cuota_mes==0 would mean it
                        # shows up in "Movimientos meses anteriores" â€” mark deferred.
                        diferido = (not aplica) and (num_cuotas_total > 1)

                        key = (parsed_date, round(abs(amount), 2), description[:30])

                        movements.append({
                            'date': parsed_date,
                            'description': description,
                            'amount': abs(amount),
                            'bank_reference': cells[8] if num_cols > 8 and cells[8].isdigit() else None,
                            'type': 'Egreso',
                            'cuota_mes': cuota_mes,
                            'valor_pendiente': valor_pendiente,
                            'num_cuotas_actual': num_cuotas_actual,
                            'num_cuotas_total': num_cuotas_total,
                            'aplica_este_extracto': aplica,
                            'es_pago_tarjeta': False,
                            'es_diferido_anterior': diferido,
                        })
                        continue

                    # â”€â”€ Other charges (Detalle otros cargos) â€“ 4 columns â”€â”€
                    if num_cols == 4:
                        description = cells[1] if num_cols > 1 else ''
                        valor_raw = cells[3] if num_cols > 3 else ''
                        if not description or not valor_raw:
                            continue
                        amount = _safe_amount(valor_raw)
                        if amount is None or amount == 0:
                            continue

                        key = (parsed_date, round(abs(amount), 2), description[:30])

                        movements.append({
                            'date': parsed_date,
                            'description': description,
                            'amount': abs(amount),
                            'type': 'Egreso',
                            'cuota_mes': abs(amount),
                            'valor_pendiente': 0.0,
                            'num_cuotas_actual': 1,
                            'num_cuotas_total': 1,
                            'aplica_este_extracto': True,
                            'es_pago_tarjeta': False,
                            'es_diferido_anterior': False,
                        })

    # â”€â”€ Text-based fallback for movement rows not captured by tables â”€â”€â”€â”€â”€â”€
    if not movements:
        movements = _parse_davivienda_credit_text(full_text)

    return movements


def _parse_davivienda_credit_text(text: str) -> list[dict]:
    """Fallback text-based parser for Davivienda credit-card statements.

    Used when pdfplumber table extraction returns no rows (e.g. image-based
    or non-standard PDFs).  Matches lines that start with a DDMmmYYYY date.
    """
    movements: list[dict] = []
    seen: set = set()

    # Pattern: DDMmmYYYY DESCRIPTION $amount N de N $interest $valor_pagar $saldo_pend ...
    # Handles both spaced "1 de 1" and compact "1de1" formats
    _DATE_RE = re.compile(r'^(\d{2}[A-Za-z]{3}\d{4})\s+(.+?)\s+\$([\d.,]+)\s+(\d+)\s*de\s*(\d+)\s+\$([\d.,]+)\s+\$([\d.,]+)\s+\$([\d.,]+)')
    _PAYMENT_RE = re.compile(r'^(\d{2}[A-Za-z]{3}\d{4})\s+\$([\d.,]+)\s*(?:PAGO|pago)')

    lines = text.split('\n')
    i = 0
    while i < len(lines):
        line = lines[i].strip()

        pm = _PAYMENT_RE.match(line)
        if pm:
            parsed_date = _parse_davivienda_cc_date(pm.group(1))
            if parsed_date:
                try:
                    pago_amount = abs(parse_amount(pm.group(2)))
                except Exception:
                    pago_amount = 0.0
                if pago_amount > 0:
                    key = (parsed_date, round(pago_amount, 2), 'PAGO')
                    movements.append({
                        'date': parsed_date,
                        'description': 'PAGO TARJETA',
                        'amount': pago_amount,
                        'type': 'Ingreso',
                        'cuota_mes': 0.0,
                        'valor_pendiente': 0.0,
                        'num_cuotas_actual': None,
                        'num_cuotas_total': None,
                        'aplica_este_extracto': True,
                        'es_pago_tarjeta': True,
                        'es_diferido_anterior': False,
                    })
            i += 1
            continue

        m = _DATE_RE.match(line)
        if m:
            date_raw, description, amount_s, cuotas_a, cuotas_t, interest_s, valor_pagar_s, saldo_s = (
                m.group(1), m.group(2), m.group(3), m.group(4), m.group(5),
                m.group(6), m.group(7), m.group(8),
            )
            parsed_date = _parse_davivienda_cc_date(date_raw)
            if parsed_date:
                try:
                    amount = abs(parse_amount(amount_s))
                    cuota_mes = abs(parse_amount(valor_pagar_s))
                    valor_pendiente = abs(parse_amount(saldo_s))
                    num_cuotas_actual = int(cuotas_a)
                    num_cuotas_total = int(cuotas_t)
                except Exception:
                    i += 1
                    continue

                aplica = cuota_mes > 0
                diferido = (not aplica) and (num_cuotas_total > 1)

                key = (parsed_date, round(amount, 2), description[:30])
                movements.append({
                    'date': parsed_date,
                    'description': description,
                    'amount': amount,
                    'type': 'Egreso',
                    'cuota_mes': cuota_mes,
                    'valor_pendiente': valor_pendiente,
                    'num_cuotas_actual': num_cuotas_actual,
                    'num_cuotas_total': num_cuotas_total,
                    'aplica_este_extracto': aplica,
                    'es_pago_tarjeta': False,
                    'es_diferido_anterior': diferido,
                })
        i += 1

    return movements




def parse_credit_with_spaced_descriptions(file_path: str, full_text: str, password=None):
    # The table may merge descriptions from adjacent transactions. Recover text
    # using the PDF glyph spacing, then match only unambiguous date/amount pairs.
    from collections import defaultdict
    rows = parse_credit(file_path, full_text, password)
    with pdfplumber.open(file_path, **({'password': password} if password else {})) as pdf:
        spaced = '\n'.join(page.extract_text(x_tolerance=1) or '' for page in pdf.pages)
        geometry_rows = credit_descriptions(pdf.pages)
    text_rows = _parse_davivienda_credit_text(spaced)
    return reconcile_descriptions(reconcile_descriptions(rows, text_rows), geometry_rows, prefer_geometry=True)


def reconcile_descriptions(rows, text_rows, prefer_geometry=False):
    from collections import defaultdict
    table_keys = defaultdict(list)
    text_keys = defaultdict(list)
    for row in rows:
        table_keys[(row['date'], round(row['amount'], 2))].append(row)
    for row in text_rows:
        text_keys[(row['date'], round(row['amount'], 2))].append(row)
    for key, entries in table_keys.items():
        candidates = text_keys.get(key, [])
        if len(entries) == len(candidates) == 1 and entries[0]['type'] == candidates[0]['type']:
            old = entries[0]['description']
            new = candidates[0]['description']
            compact = lambda s: ''.join(s.lower().split())
            if prefer_geometry or compact(old) != compact(new):
                entries[0]['description'] = new
    return rows
