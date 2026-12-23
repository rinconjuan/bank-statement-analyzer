import re
import pdfplumber
from core.pdf_parser import parse_amount
from core.constants import INTERNAL_MOVEMENT_KEYWORDS
from core.pdf_geometry import cell_text

def parse_savings(file_path: str, full_text: str, password: str | None = None) -> list[dict]:
    """Parse a Banco Davivienda account statement.

    Table columns: [day, month, '$amount+/-', doc_number, description, office]
    The date year is extracted from the 'INFORME DEL MES' header line.
    The 'EXTRACTO BOLSILLO' (pocket) section is skipped to avoid duplicates.
    """
    movements: list[dict] = []

    # Internal-transfer keywords for the savings pocket ("Bolsillo").
    # Any movement whose description contains one of these strings is skipped
    # because it represents a transfer between the main account balance and the
    # pocket â€” not a real income or expense.
    # Defined in core/constants.py and shared across the whole backend.
    _BOLSILLO_KEYWORDS = INTERNAL_MOVEMENT_KEYWORDS

    # PDF extraction may join label words (INFORMEDELMES, SaldoAnterior).
    year_m = re.search(r'INFORME\s*DEL\s*MES\s*[:\s]+[A-Za-z??????????]+\s*/\s*(\d{4})', full_text, re.I)
    if not year_m:
        raise ValueError('No se pudo determinar el año del extracto Davivienda')
    year = year_m.group(1)
    davivienda_meta = dict.fromkeys(('saldo_anterior', 'nuevo_saldo', 'saldo_bolsillo'))
    for key, label in (('saldo_anterior', r'saldo\s*anterior'),
                       ('nuevo_saldo', r'nuevo\s*saldo'),
                       ('saldo_bolsillo', r'saldo\s*total\s*bolsillo')):
        match = re.search(label + r'\s*:?\s*\$\s*([\d.,]+)', full_text, re.I)
        if match:
            davivienda_meta[key] = parse_amount(match.group(1))

    open_kwargs: dict = {}
    if password:
        open_kwargs['password'] = password

    with pdfplumber.open(file_path, **open_kwargs) as pdf:
        in_bolsillo = False
        for page in pdf.pages:
            # Strategy 1: skip entire pages that belong to the H.02 Bolsillo section.
            # This is the strongest guard â€” if the page header identifies it as H.02
            # or "EXTRACTO BOLSILLO", none of its tables should be processed.
            # IMPORTANT: also set in_bolsillo = True so that continuation pages of a
            # multi-page bolsillo section (which may not repeat the header text) are
            # also skipped.
            page_text = page.extract_text() or ''
            page_text_upper = page_text.upper()
            if 'H.02' in page_text_upper or 'EXTRACTO BOLSILLO' in page_text_upper:
                in_bolsillo = True
            elif 'H.01' in page_text_upper:
                in_bolsillo = False
            for table in page.find_tables():
                for table_row, row in zip(table.rows, table.extract()):
                    cells = [str(c).strip() if c is not None else '' for c in row]
                    row_text = ' '.join(cells).upper()

                    # Detect section header rows
                    if ('EXTRACTO' in row_text and 'BOLSILLO' in row_text) or \
                            'H.02' in row_text or 'BOLSILLO AHORRO' in row_text:
                        in_bolsillo = True
                        continue
                    if 'EXTRACTO' in row_text and 'BOLSILLO' not in row_text:
                        in_bolsillo = False
                        continue

                    if in_bolsillo:
                        continue

                    # Need at least: day, month, amount, doc, description
                    if len(cells) < 5:
                        continue

                    day_str = cells[0]
                    month_str = cells[1]
                    amount_raw = cells[2]
                    description = cells[4] if len(cells) > 4 else ''
                    if description and len(table_row.cells) > 4 and table_row.cells[4]:
                        description = cell_text(page, table_row.cells[4]) or description

                    # Validate day and month are digits in valid ranges
                    if not (day_str.isdigit() and month_str.isdigit()):
                        continue
                    day_i, month_i = int(day_str), int(month_str)
                    if not (1 <= day_i <= 31 and 1 <= month_i <= 12):
                        continue

                    # Amount must end with '+' or '-'
                    if not amount_raw or amount_raw[-1] not in ('+', '-'):
                        continue

                    # Skip header or label rows
                    if description.lower() in ('clase de movimiento', 'oficina', 'fecha', 'valor', 'doc.', ''):
                        continue

                    # Skip bolsillo (pocket) movements â€“ they are internal transfers between
                    # the main account balance and the savings pocket, not real income/expense.
                    if any(kw in description.lower() for kw in _BOLSILLO_KEYWORDS):
                        continue

                    sign = amount_raw[-1]
                    amount_clean = amount_raw[:-1].strip().lstrip('$').strip()
                    try:
                        amount = parse_amount(amount_clean)
                    except Exception:
                        continue

                    if amount == 0:
                        continue

                    date_str = f"{day_i:02d}/{month_i:02d}/{year}"
                    mov_type = 'Ingreso' if sign == '+' else 'Egreso'
                    movements.append({
                        'date': date_str,
                        'description': description,
                        'amount': amount,
                        'type': mov_type,
                        'bank_reference': cells[3] or None,
                    })

    return movements, davivienda_meta


