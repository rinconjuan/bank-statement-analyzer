import pdfplumber
import re
import unicodedata
from datetime import datetime
from typing import Optional

from core.constants import INTERNAL_MOVEMENT_KEYWORDS


class PDFPasswordRequiredError(Exception):
    """Raised when a PDF requires a password to open."""
    pass


BANK_PATTERNS = {
    'bancolombia': r'(\d{2}/\d{2}/\d{4})\s+(.+?)\s+([\d,.]+)\s+([\d,.]+)',
    'generic': r'(\d{2}/\d{2})\s+(.+?)\s+(-?\d+[.,]\d{2})',
}

# Lines to skip when scanning for pending COP amounts in Falabella statements.
# These lines follow a USD transaction and should not reset pending_cop.
_FALABELLA_SKIP_PREFIXES = ('TT..CC..', '1-Tarjeta', 'PÃ¡gina')

# Description fragment that identifies an insurance charge â€” these are never
# marked as deferred (es_diferido_anterior) even when cuota_mes == 0.
_FALABELLA_SEGURO_DESC = 'cobro seguro vida deudor'

# Spanish abbreviated month names â†’ zero-padded number (used by Davivienda CC).
_DAVIVIENDA_CC_MONTHS: dict[str, str] = {
    'ene': '01', 'feb': '02', 'mar': '03', 'abr': '04', 'may': '05', 'jun': '06',
    'jul': '07', 'ago': '08', 'sep': '09', 'oct': '10', 'nov': '11', 'dic': '12',
}


def _compact_labels(text: str) -> str:
    normalized = unicodedata.normalize('NFKD', text.casefold())
    return re.sub(r'[^a-z0-9]', '', normalized.encode('ascii', 'ignore').decode())


def detect_bank(text: str) -> str:
    """Detect bank from PDF text using explicit bank signatures.

    Some statements contain merchant names such as "CompraBANCOLOMBIA" inside a
    Davivienda PDF footer/header. Those merchant mentions must not override the
    actual bank identity printed on the statement itself. We therefore prefer
    explicit Davivienda signatures before generic Bancolombia text matches.
    """
    # Compact PDF headers often omit spaces between words.
    header = _compact_labels(text[:2500])
    signatures = (
        ('davivienda', ('bancodavivienda', 'daviviendasa', 'appdavivienda')),
        ('bancolombia', ('bancolombia',)),
        ('bbva', ('bbva',)),
        ('nequi', ('nequi',)),
        ('falabella', ('falabella', 'tarjetacmr')),
    )
    # Prefer explicit bank names over generic statement labels.
    for bank, signals in signatures:
        if any(signal in header for signal in signals):
            return bank
    # Some card PDFs print the bank name alone and join header words.
    if 'davivienda' in header and (
        ('cupodisponible' in header or 'cupototal' in header)
        and 'pagominimo' in header
    ):
        return 'davivienda'
    return 'generic'


def _is_davivienda_credit_card(text: str) -> bool:
    """Return True when a Davivienda statement is a credit-card extract (not savings/checking)."""
    labels = _compact_labels(text)
    return ('cupodisponible' in labels or 'cupototal' in labels) and 'pagominimo' in labels


def _is_davivienda_savings_statement(text: str) -> bool:
    """Return True when the content clearly identifies a Davivienda savings/checking extract."""
    labels = _compact_labels(text)
    return 'davivienda' in labels and (
        'cuentadeahorros' in labels or
        ('informedelmes' in labels and 'saldoanterior' in labels)
    )


def _parse_davivienda_cc_date(s: str) -> Optional[str]:
    """Convert Davivienda CC date formats to DD/MM/YYYY.

    Handles:
    - "07Abr2026"  (movement rows)
    - "25/Abr/2026" (metadata / payment deadline)
    """
    s = s.strip()
    m = re.match(r'^(\d{2})([A-Za-z]{3})(\d{4})$', s)
    if m:
        day, mon, year = m.group(1), m.group(2).lower(), m.group(3)
        mm = _DAVIVIENDA_CC_MONTHS.get(mon)
        if mm:
            return f"{day}/{mm}/{year}"
    m = re.match(r'^(\d{2})/([A-Za-z]{3})/(\d{4})$', s)
    if m:
        day, mon, year = m.group(1), m.group(2).lower(), m.group(3)
        mm = _DAVIVIENDA_CC_MONTHS.get(mon)
        if mm:
            return f"{day}/{mm}/{year}"
    return None


def _is_bancolombia_credit_card(text: str) -> bool:
    """Return True when a Bancolombia statement appears to be a credit-card extract."""
    text_lower = text.lower()
    return (
        'informaciÃ³n de la tarjeta' in text_lower
        or 'informacion de la tarjeta' in text_lower
        or 'deuda a la fecha de corte' in text_lower
        or 'pago mÃ­nimo' in text_lower
        or 'pago minimo' in text_lower
    )


def parse_amount(s: str) -> float:
    """Parse Colombian/European formatted numbers.

    Handles:
    - '$' currency prefix (single or doubled '$$' PDF artifact)
    - Doubled-character PDF artifacts: '$$33..999900,,0000' â†’ 3990.00
    - Negative doubled prefix: '--$$44..339944,,1100' â†’ -4394.10
    - Colombian thousands separator: '1.234.567,89' â†’ 1234567.89
    """
    s = s.strip().replace(' ', '')
    # Decode doubled-character PDF artifacts. Some statements contain 3+ repeated
    # chars, so collapse repeatedly until stable.
    while '..' in s or ',,' in s or '$$' in s or '--' in s:
        s_new = re.sub(r'(.)\1', r'\1', s)
        if s_new == s:
            break
        s = s_new
    # Detect negative (may be '--' after doubling collapse or single '-')
    negative = s.startswith('-')
    s = s.lstrip('-').lstrip('$')
    # Parse Colombian/European formatted numbers
    if ',' in s and '.' in s:
        if s.find(',') > s.rfind('.'):
            # Colombian format: 1.234.567,89
            s = s.replace('.', '').replace(',', '.')
        else:
            # European format: 1,234,567.89
            s = s.replace(',', '')
    elif ',' in s:
        # Only commas present â€” distinguish decimal comma from thousands comma.
        # Rule: if ALL comma-separated groups after the first have exactly 3 digits,
        # the commas are thousands separators (e.g. "19,429" â†’ 19429,
        # "3,084,208" â†’ 3084208).  Otherwise treat the last comma as a decimal
        # separator (e.g. "19,42" â†’ 19.42, "1,5" â†’ 1.5).
        parts = s.split(',')
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            s = s.replace(',', '')
        else:
            s = s.replace(',', '.')
    elif '.' in s and all(len(part) == 3 for part in s.split('.')[1:]):
        s = s.replace('.', '')
    val = float(s)
    return -val if negative else val


def _is_doubled_text(s: str) -> bool:
    """Return True when *s* is a doubled-character PDF artifact (e.g. 'PPAAGGOO')."""
    non_space = s.replace(' ', '').replace('\n', '')
    if len(non_space) < 4:
        return False
    pairs = sum(1 for i in range(0, len(non_space) - 1, 2) if non_space[i] == non_space[i + 1])
    return pairs >= len(non_space) // 2 * 0.8


def parse_pdf(
    file_path: str,
    password: str | None = None,
    statement_type: str | None = None,
) -> tuple[list[dict], str, dict]:
    """Parse PDF and return (movements, bank_name, metadata).

        metadata keys:
      - min_payment:    float | None  (credit card minimum payment due)
      - total_payment:  float | None  (credit card total balance due)
      - saldo_anterior: float | None  (Davivienda previous balance)
      - nuevo_saldo:    float | None  (Davivienda new/closing balance)
      - saldo_bolsillo: float | None  (Davivienda pocket/savings balance)

        `statement_type` can be used as a parser hint when the upload flow already
        knows the statement kind. Supported values are:
            - "tarjeta_credito"
            - "cuenta_ahorro"

    Raises PDFPasswordRequiredError if the file is encrypted and no password
    (or a wrong password) is supplied.
    """
    movements = []
    bank_name = 'generic'
    metadata: dict = {'min_payment': None, 'total_payment': None}

    open_kwargs: dict = {}
    if password:
        open_kwargs['password'] = password

    try:
        pdf_ctx = pdfplumber.open(file_path, **open_kwargs)
    except Exception as exc:
        # pdfplumber wraps pdfminer exceptions in PdfminerException on some builds.
        # We also match the raw pdfminer exception names for environments where the
        # wrapper is not used (older pdfplumber versions).
        # Recognised exception class names:
        #   pdfminer.pdfdocument.PDFPasswordIncorrect
        #   pdfminer.pdfpage.PDFTextExtractionNotAllowed
        #   pdfplumber.utils.exceptions.PdfminerException  (Windows / newer pdfplumber)
        exc_name = type(exc).__name__
        if exc_name in ('PDFPasswordIncorrect', 'PDFTextExtractionNotAllowed',
                        'PdfminerException') or \
                'password' in str(exc).lower() or 'encrypt' in str(exc).lower():
            raise PDFPasswordRequiredError('PDF is password-protected') from exc
        raise

    with pdf_ctx as pdf:
        full_text = ''
        for page in pdf.pages:
            page_text = page.extract_text() or ''
            full_text += page_text + '\n'

        bank_name = detect_bank(full_text)
        period = re.search(r'INFORME\s*DEL\s*MES\s*[:\s]+([A-Za-z]+)\s*/\s*(\d{4})', full_text, re.I)
        period_months = ('enero','febrero','marzo','abril','mayo','junio','julio','agosto','septiembre','octubre','noviembre','diciembre')
        if period and period.group(1).lower() in period_months:
            metadata['period_month'] = period_months.index(period.group(1).lower()) + 1
            metadata['period_year'] = int(period.group(2))

        if bank_name == 'falabella':
            # Use the dedicated Falabella parser (text-based + table for split-line entries)
            movements = _parse_falabella(file_path, full_text, password=password)
            metadata = _extract_falabella_metadata(full_text)
        elif bank_name == 'bancolombia' and (
            statement_type == 'tarjeta_credito' or _is_bancolombia_credit_card(full_text)
        ):
            # Dedicated parser for Bancolombia credit-card statements.
            movements = _parse_bancolombia_credit(full_text)
            metadata = _extract_bancolombia_credit_metadata(full_text)
        elif bank_name == 'davivienda':
            # Prefer the document structure over the form selection when it is
            # explicit. A PDF that clearly says "CUENTA DE AHORROS" should not be
            # treated as a card statement just because the user selected the card
            # option, and vice versa.
            is_credit = _is_davivienda_credit_card(full_text)
            is_savings = _is_davivienda_savings_statement(full_text)
            if is_credit:
                movements = _parse_davivienda_credit(file_path, full_text, password=password)
                metadata = _extract_davivienda_credit_metadata(full_text)
            elif is_savings:
                movements, davivienda_meta = _parse_davivienda(file_path, full_text, password=password)
                metadata.update(davivienda_meta)
            elif statement_type == 'tarjeta_credito':
                movements = _parse_davivienda_credit(file_path, full_text, password=password)
                metadata = _extract_davivienda_credit_metadata(full_text)
            else:
                movements, davivienda_meta = _parse_davivienda(file_path, full_text, password=password)
                metadata.update(davivienda_meta)
        else:
            # Merge table and text results page by page, preserving multiplicity.
            from collections import Counter
            pattern = re.compile(r'(\d{2}/\d{2}(?:/\d{4})?)\s+(.+?)\s+(-?\d[\d.,]*[.,]\d{2})(?=\s|$)')
            for page in pdf.pages:
                table_rows = []
                for table in page.extract_tables():
                    for row in table:
                        parsed = _parse_table_row(row, bank_name) if row else None
                        if parsed:
                            table_rows.append(parsed)
                movements.extend(table_rows)
                remaining = Counter((m['date'], m['amount'], m['type']) for m in table_rows)
                for line in (page.extract_text() or '').splitlines():
                    match = pattern.search(line)
                    if not match:
                        continue
                    parsed = _parse_regex_match(match, bank_name)
                    if parsed:
                        key = (parsed['date'], parsed['amount'], parsed['type'])
                        if remaining[key]:
                            remaining[key] -= 1
                        else:
                            movements.append(parsed)

    if period and period.group(1).lower() in period_months:
        metadata['period_month'] = period_months.index(period.group(1).lower()) + 1
        metadata['period_year'] = int(period.group(2))
    # Identical purchases can be legitimate separate transactions.
    return movements, bank_name, metadata


# ---------------------------------------------------------------------------
# Bancolombia credit-card parser
# ---------------------------------------------------------------------------

def _extract_currency_values(raw_text: str) -> list[float]:
    """Extract and parse all currency-like values from a raw text fragment."""
    values: list[float] = []
    for amount_s in re.findall(r'\$+\s*(-?[\d][\d\.,]*)', raw_text):
        try:
            values.append(parse_amount(amount_s))
        except Exception:
            continue
    return values


def _extract_bancolombia_credit_metadata(text: str) -> dict:
    """Extract payment and limit metadata from Bancolombia credit-card text."""
    metadata: dict = {
        'min_payment': None,
        'total_payment': None,
        'fecha_limite_pago': None,
        'fecha_corte': None,
        'cupo_total': None,
        'cupo_disponible': None,
    }

    lines = [ln.strip() for ln in text.split('\n')]

    def _decode(s: str) -> str:
        out = s
        while True:
            nxt = re.sub(r'(.)\1', r'\1', out)
            if nxt == out:
                break
            out = nxt
        return out.lower()

    def _parse_es_date(fragment: str) -> Optional[str]:
        month_map = {
            'ene': 1, 'feb': 2, 'mar': 3, 'abr': 4, 'may': 5, 'jun': 6,
            'jul': 7, 'ago': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dic': 12,
        }
        d = _decode(fragment)
        d = re.sub(r'[^a-z0-9\s]', ' ', d)
        d = re.sub(r'\s+', ' ', d).strip()

        # month day year (e.g. "mar 16 2026")
        m = re.search(r'(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\s+(\d{1,2})\s+(\d{4})', d)
        if m:
            mon = month_map[m.group(1)]
            day = int(m.group(2))
            year = int(m.group(3))
            return f"{day:02d}/{mon:02d}/{year:04d}"

        # day month year (fallback)
        m = re.search(r'(\d{1,2})\s+(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\s+(\d{4})', d)
        if m:
            day = int(m.group(1))
            mon = month_map[m.group(2)]
            year = int(m.group(3))
            return f"{day:02d}/{mon:02d}/{year:04d}"

        return None

    def _next_amount_after(idx: int, max_lines: int = 6) -> Optional[float]:
        stop_tokens = ('pago total', 'pago mÃ­nimo', 'pago minimo', 'cupo total', 'disponible')
        for j in range(idx + 1, min(idx + 1 + max_lines, len(lines))):
            raw_j = lines[j]
            if not raw_j:
                continue
            dec_j = _decode(raw_j)
            if any(tok in dec_j for tok in stop_tokens):
                # Allow explicit labels to be processed by their own handlers.
                continue
            vals = [abs(v) for v in _extract_currency_values(raw_j) if v != 0]
            if vals:
                return vals[0]
        return None

    for i, raw_line in enumerate(lines):
        if not raw_line:
            continue
        decoded = _decode(raw_line)

        if 'deuda a la fecha de corte' in decoded and metadata['fecha_corte'] is None:
            # Period line usually appears immediately below, e.g. "31 ene - 28 feb 2026".
            for j in range(i + 1, min(i + 5, len(lines))):
                candidate = _decode(lines[j])
                m = re.search(
                    r'(\d{1,2})\s+(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\s*-\s*(\d{1,2})\s+(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\s+(\d{4})',
                    re.sub(r'[^a-z0-9\s-]', ' ', candidate)
                )
                if m:
                    day = int(m.group(3))
                    mon2 = m.group(4)
                    year = int(m.group(5))
                    mon_map = {
                        'ene': 1, 'feb': 2, 'mar': 3, 'abr': 4, 'may': 5, 'jun': 6,
                        'jul': 7, 'ago': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dic': 12,
                    }
                    metadata['fecha_corte'] = f"{day:02d}/{mon_map[mon2]:02d}/{year:04d}"
                    break

        if 'pago total' in decoded and metadata['total_payment'] is None:
            amount = _next_amount_after(i)
            if amount is not None:
                metadata['total_payment'] = amount
            continue

        if ('pago mÃ­nimo' in decoded or 'pago minimo' in decoded) and metadata['min_payment'] is None:
            amount = _next_amount_after(i)
            if amount is not None:
                metadata['min_payment'] = amount
            # Date limit is usually on the same nearby line as min payment amount.
            for j in range(i + 1, min(i + 7, len(lines))):
                fecha = _parse_es_date(lines[j])
                if fecha:
                    metadata['fecha_limite_pago'] = fecha
                    break
            continue

        if 'cupo total' in decoded and metadata['cupo_total'] is None:
            vals = [abs(v) for v in _extract_currency_values(raw_line) if v != 0]
            if vals:
                metadata['cupo_total'] = vals[0]
            continue

        if 'disponible' in decoded and metadata['cupo_disponible'] is None:
            vals = [abs(v) for v in _extract_currency_values(raw_line) if v != 0]
            if vals:
                metadata['cupo_disponible'] = vals[0]
            continue

    return metadata


def _parse_bancolombia_credit(text: str) -> list[dict]:
    """Parse movements from a Bancolombia credit-card statement text dump.

    Format is line/text based and each movement starts with:
      <autorizacion(6d)> <dd/mm/yyyy> <descripcion> $ <valor>
    """
    movements: list[dict] = []
    normalized = re.sub(r'\s+', ' ', text)

    tx_pattern = re.compile(
        r'(?P<auth>\d{6})\s+'
        r'(?P<date>\d{2}/\d{2}/\d{4})\s+'
        r'(?P<description>.*?)\s+\$+\s*'
        r'(?P<amount>-?[\d][\d\.,]*,\d{2})'
        r'(?P<tail>.*?)'
        r'(?=(?:\d{6}\s+\d{2}/\d{2}/\d{4}\s)|(?:DCF:)|$)'
    )

    for match in tx_pattern.finditer(normalized):
        date = match.group('date').strip()
        description = match.group('description').strip().rstrip('$').strip()
        amount_raw = match.group('amount').strip()
        tail = match.group('tail')

        if not description:
            continue

        try:
            amount = parse_amount(amount_raw)
        except Exception:
            continue

        mov_type = 'Ingreso' if amount < 0 else 'Egreso'
        desc_lower = description.lower()
        es_pago = ('abono' in desc_lower) or ('pago tarjeta' in desc_lower) or ('pago tc' in desc_lower)

        cuota_mes = 0.0
        valor_pendiente = 0.0
        num_cuotas_actual: Optional[int] = None
        num_cuotas_total: Optional[int] = None

        cuotas_m = re.search(r'(\d{1,2})\s*/\s*(\d{1,3})', tail)
        if cuotas_m:
            num_cuotas_actual = int(cuotas_m.group(1))
            num_cuotas_total = int(cuotas_m.group(2))

        tail_values = [abs(v) for v in _extract_currency_values(tail)]
        if tail_values:
            cuota_mes = tail_values[0]
            if len(tail_values) > 1:
                valor_pendiente = tail_values[-1]
        elif not es_pago:
            cuota_mes = abs(amount)

        aplica = es_pago or cuota_mes > 0
        diferido = (not aplica) and (cuota_mes == 0)

        movements.append({
            'date': date,
            'description': description,
            'amount': abs(amount),
            'type': mov_type,
            'cuota_mes': cuota_mes,
            'valor_pendiente': valor_pendiente,
            'num_cuotas_actual': num_cuotas_actual,
            'num_cuotas_total': num_cuotas_total,
            'aplica_este_extracto': aplica,
            'es_pago_tarjeta': es_pago,
            'es_diferido_anterior': diferido,
        })

    return movements


# ---------------------------------------------------------------------------
# Falabella metadata extraction (pago total / pago mÃ­nimo)
# ---------------------------------------------------------------------------

def _extract_falabella_metadata(text: str) -> dict:
    """Extract the total and minimum payment amounts, dates, and credit limits from a
    Falabella credit card statement.

    The PDF uses doubled characters for text (e.g. 'TTuu' = 'Tu') but normal
    single digits for numbers.  Each line is decoded individually so that
    keywords can be recognised while the numeric part is read from the original
    line (decoding would corrupt repeated digits like '33' â†’ '3').
    """
    metadata: dict = {
        'min_payment': None, 'total_payment': None,
        'fecha_corte': None, 'fecha_limite_pago': None,
        'cupo_total': None, 'cupo_disponible': None,
    }

    _ES_MONTHS_SHORT = {
        # Abbreviated (3-letter) forms
        'ene': 1, 'feb': 2, 'mar': 3, 'abr': 4, 'may': 5, 'jun': 6,
        'jul': 7, 'ago': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dic': 12,
        # Full names (in case the PDF text is not abbreviated)
        'enero': 1, 'febrero': 2, 'marzo': 3, 'abril': 4, 'mayo': 5,
        'junio': 6, 'julio': 7, 'agosto': 8, 'septiembre': 9,
        'octubre': 10, 'noviembre': 11, 'diciembre': 12,
    }

    def _parse_es_date(s: str) -> 'str | None':
        """Convert 'DD mmm YYYY' (in decoded string) to 'DD/MM/YYYY'.

        Normalises multiple/collapsed spaces first so that doubled characters
        in folded PDF text (e.g. '14  e n e  2026' â†’ '14 e n e 2026') are
        collapsed before the regex runs.  The regex is intentionally permissive
        with whitespace between tokens to handle residual spacing artefacts.
        """
        # Collapse any run of whitespace to a single space
        s = re.sub(r'\s+', ' ', s.strip())
        m = re.search(r'(\d{1,2})\s*([a-zÃ¡Ã©Ã­Ã³Ãº]{3,})\s*(\d{4})', s, re.IGNORECASE)
        if not m:
            return None
        day_s, month_s, year_s = m.group(1), m.group(2)[:3].lower(), m.group(3)
        month_num = _ES_MONTHS_SHORT.get(month_s)
        if not month_num:
            return None
        return f"{int(day_s):02d}/{month_num:02d}/{year_s}"

    def _parse_es_date_any(s: str) -> 'str | None':
        """Parse either 'DD mmm YYYY' or 'DD de <mes> de YYYY'."""
        s = re.sub(r'\s+', ' ', s.strip().lower())

        m = re.search(r'(\d{1,2})\s+de\s+([a-zÃ¡Ã©Ã­Ã³Ãº]{3,})\s+de\s+(\d{4})', s, re.IGNORECASE)
        if m:
            day_s, month_word, year_s = m.group(1), m.group(2).lower(), m.group(3)
            month_num = _ES_MONTHS_SHORT.get(month_word) or _ES_MONTHS_SHORT.get(month_word[:3])
            if month_num:
                return f"{int(day_s):02d}/{month_num:02d}/{year_s}"

        return _parse_es_date(s)

    for raw_line in text.split('\n'):
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        decoded = re.sub(r'(.)\1', r'\1', raw_line).lower()

        # â”€â”€ Amounts (lines that contain '$') â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        if '$' in raw_line:
            amt_m = re.search(r'\$\s*([\d.,]+)', raw_line)
            if amt_m:
                try:
                    amount = parse_amount(amt_m.group(1))
                except Exception:
                    amount = 0

                if amount > 0:
                    if 'pago total' in decoded and metadata['total_payment'] is None:
                        metadata['total_payment'] = amount
                    elif ('pago' in decoded
                          and ('minimo' in decoded or 'mÃ­nimo' in decoded)
                          and metadata['min_payment'] is None):
                        metadata['min_payment'] = amount
                    elif 'cupo total' in decoded and metadata['cupo_total'] is None:
                        metadata['cupo_total'] = amount
                    elif ('disponible' in decoded) and metadata['cupo_disponible'] is None:
                        metadata['cupo_disponible'] = amount

        # â”€â”€ Date fields â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
        if ('antes del' in decoded or 'paga antes' in decoded) and metadata['fecha_limite_pago'] is None:
            fecha = _parse_es_date(decoded)
            if fecha:
                metadata['fecha_limite_pago'] = fecha
        elif ('corte' in decoded) and metadata['fecha_corte'] is None:
            # Extract only the substring starting at 'corte' so that, when the
            # line also contains the period-start date (e.g. "15 ene 2026 al
            # 14 feb 2026 â€¦ corte: 14 feb 2026"), re.search does not pick up
            # the earlier (wrong) date.
            corte_idx = decoded.find('corte')
            fecha = _parse_es_date(decoded[corte_idx:])
            if fecha:
                metadata['fecha_corte'] = fecha

    # Fallback 1: many Falabella PDFs expose cutoff as "hasta el 14 feb 2026"
    if metadata['fecha_corte'] is None:
        m_cut = re.search(r'hasta\s+el\s+(\d{1,2}\s+[a-zÃ¡Ã©Ã­Ã³Ãº]{3,}\s+\d{4})', text.lower())
        if m_cut:
            metadata['fecha_corte'] = _parse_es_date_any(m_cut.group(1))

    # Fallback 2: payment deadline often appears on a line near "impuesto 4x1000"
    if metadata['fecha_limite_pago'] is None:
        m_due = re.search(
            r'4x1000[^\n\r]*?((\d{1,2}\s+de\s+[a-zÃ¡Ã©Ã­Ã³Ãº]{3,}\s+de\s+\d{4}))',
            text.lower(),
            re.IGNORECASE,
        )
        if m_due:
            metadata['fecha_limite_pago'] = _parse_es_date_any(m_due.group(1))

    # Fallback 3: if still missing, use the last long Spanish date found in the text
    # (typically due date is later than cutoff date in the statement body).
    if metadata['fecha_limite_pago'] is None:
        long_dates = re.findall(
            r'(\d{1,2}\s+de\s+[a-zÃ¡Ã©Ã­Ã³Ãº]{3,}\s+de\s+\d{4})',
            text.lower(),
            re.IGNORECASE,
        )
        if long_dates:
            parsed = [_parse_es_date_any(d) for d in long_dates]
            parsed = [d for d in parsed if d]
            if parsed:
                parsed.sort(key=lambda d: tuple(int(x) for x in (d.split('/')[2], d.split('/')[1], d.split('/')[0])))
                metadata['fecha_limite_pago'] = parsed[-1]

    return metadata


# ---------------------------------------------------------------------------
# Falabella / CMR credit-card parser
# ---------------------------------------------------------------------------

def _parse_falabella(file_path: str, full_text: str, password: str | None = None) -> list[dict]:
    """Parse a Banco Falabella CMR credit-card statement.

    Uses two complementary strategies and merges the results:
    1. Table extraction â€“ primary source; captures cuota_mes, valor_pendiente,
       num_cuotas, and all credit-card flags per entry.
    2. Line-by-line text regex â€“ fallback for entries not captured by tables
       (e.g. entries whose description spans multiple lines in the table).

    Table data takes priority when both sources capture the same entry
    (matched by date + rounded amount).
    """
    table_movs = _parse_falabella_tables(file_path, password=password)
    text_movs = _parse_falabella_text(full_text)

    from collections import Counter
    def identity(m):
        return (m['date'], round(m['amount'], 2), m.get('type'))
    remaining = Counter(identity(m) for m in table_movs)
    merged = list(table_movs)
    for m in text_movs:
        key = identity(m)
        if remaining[key]:
            remaining[key] -= 1
        else:
            merged.append(m)

    merged.sort(key=lambda m: m['date'])
    return merged


def _parse_falabella_text(text: str) -> list[dict]:
    """Extract movements from the raw text of a Falabella statement."""
    movements: list[dict] = []

    # Match: DD/MM/YYYY  DESCRIPTION  TT|A  <rest of line>
    TXN_LINE = re.compile(r'^(\d{2}/\d{2}/\d{4})\s+(.+?)\s+(?:TT|AT|A)\s+(.*)')
    # Standalone COP-amount line that precedes a USD transaction (e.g. '$157.189,22')
    STANDALONE_COP = re.compile(r'^\$([\d.]+,\d{2})$')
    # Amount at the start of the rest-of-line: optional '--', 1-2 '$', digits/dots/commas
    AMOUNT_PAT = re.compile(r'^(-{0,2}\${1,2}[\d.,]+)')

    pending_cop: Optional[str] = None

    for line in text.split('\n'):
        line = line.strip()
        if not line:
            pending_cop = None
            continue

        # Standalone COP amount that belongs to the *next* USD transaction
        m = STANDALONE_COP.match(line)
        if m:
            pending_cop = '$' + m.group(1)
            continue

        m = TXN_LINE.match(line)
        if not m:
            # Keep pending_cop across T.C. annotation lines and page footers
            if not any(line.startswith(p) for p in _FALABELLA_SKIP_PREFIXES):
                pending_cop = None
            continue

        date, description, rest = m.groups()
        description = description.strip()

        # Decode doubled descriptions (e.g. 'PPAAGGOO TTAARRJJEETTAA' â†’ 'PAGO TARJETA')
        if _is_doubled_text(description):
            description = re.sub(r'(.)\1', r'\1', description)

        rest = rest.strip()
        amount_str: Optional[str] = None

        if re.match(r'[\d]+[.,][\d]+\s+UUSSDD', rest):
            # USD transaction: the PDF doubles each character, so 'USD' appears as 'UUSSDD'.
            # The COP equivalent appears on a standalone line just before this entry.
            amount_str = pending_cop
            pending_cop = None
        else:
            m_amt = AMOUNT_PAT.match(rest)
            if m_amt:
                amount_str = m_amt.group(1)
            pending_cop = None

        if not amount_str:
            continue

        try:
            amount = parse_amount(amount_str)
        except Exception:
            continue

        if amount == 0:
            continue

        # Credit-card convention: positive = purchase (Egreso), negative = payment/credit (Ingreso)
        mov_type = 'Ingreso' if amount < 0 else 'Egreso'
        es_pago = 'pago tarjeta' in description.lower() or 'pago tc' in description.lower()

        # Attempt to recover installment fields from the tail text.
        # Typical Falabella line has: value movement, num cuotas, cuota mes, valor pendiente.
        raw_tail = rest
        if _is_doubled_text(raw_tail):
            raw_tail = re.sub(r'(.)\1', r'\1', raw_tail)

        num_cuotas_actual: Optional[int] = None
        num_cuotas_total: Optional[int] = None
        cuotas_m = re.search(r'(\d+)\s+de\s+(\d+)', raw_tail.lower())
        if cuotas_m:
            num_cuotas_actual = int(cuotas_m.group(1))
            num_cuotas_total = int(cuotas_m.group(2))

        cuota_mes = 0.0
        valor_pendiente = 0.0
        tail_values = [abs(v) for v in _extract_currency_values(raw_tail)]
        if len(tail_values) >= 2:
            # First value is usually movement amount; second is cuota del extracto.
            cuota_mes = tail_values[1]
            valor_pendiente = tail_values[-1] if len(tail_values) > 2 else 0.0

        # Explicit 1 de 1 should never be considered "PrÃ³ximo extracto".
        # If cuota was not extracted, assume full amount applies in this statement.
        if not es_pago and cuota_mes == 0 and num_cuotas_actual == 1 and num_cuotas_total == 1:
            cuota_mes = abs(amount)

        aplica = es_pago or cuota_mes > 0
        diferido = (not aplica) and (cuota_mes == 0) and (_FALABELLA_SEGURO_DESC not in description.lower())

        movements.append({
            'date': date,
            'description': description,
            'amount': abs(amount),
            'type': mov_type,
            'cuota_mes': cuota_mes,
            'valor_pendiente': valor_pendiente,
            'num_cuotas_actual': num_cuotas_actual,
            'num_cuotas_total': num_cuotas_total,
            'aplica_este_extracto': aplica,
            'es_pago_tarjeta': es_pago,
            'es_diferido_anterior': diferido,
        })

    return movements


def _parse_cuotas(s: str) -> tuple:
    """Parse '2 de 24' â†’ (2, 24). Returns (None, None) if not parseable."""
    m = re.search(r'(\d+)\s+de\s+(\d+)', s.lower())
    if m:
        return int(m.group(1)), int(m.group(2))
    m2 = re.match(r'^(\d+)$', s.strip())
    if m2:
        return int(m2.group(1)), None
    return None, None


def _parse_falabella_tables(file_path: str, password: str | None = None) -> list[dict]:
    """Extract movements from the pdfplumber tables of a Falabella statement.

    Table columns (Falabella credit card):
      0: Fecha  1: Detalle  2: Titular/Adicional  3: Valor movimiento
      4: Num cuotas  5: Tasa efectiva anual  6: Cuota a pagar este mes
      7: Valor pendiente

    Covers entries whose description is split across lines in the raw text
    (e.g. 'ABONO COMPRA MASTERCARD INTERN').
    """
    movements: list[dict] = []
    open_kwargs: dict = {}
    if password:
        open_kwargs['password'] = password

    with pdfplumber.open(file_path, **open_kwargs) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    cells = [str(c) if c is not None else '' for c in row]
                    if len(cells) < 3:
                        continue

                    date = cells[0].strip()
                    if not re.match(r'^\d{2}/\d{2}/\d{4}$', date):
                        continue

                    description = cells[1].strip() if len(cells) > 1 else ''
                    description = description.replace('\n', ' ').strip()
                    if _is_doubled_text(description):
                        description = re.sub(r'(.)\1', r'\1', description)
                    if not description:
                        continue

                    # Column 3: transaction amount (first line for USD/COP multi-line entries)
                    col3 = (cells[3].split('\n')[0].strip()) if len(cells) > 3 else ''
                    # Column 6: cuota a pagar â€” also used as amount fallback for payments
                    col6 = cells[6].strip() if len(cells) > 6 else ''
                    amount_str = col3 or col6

                    if not amount_str:
                        continue

                    try:
                        amount = parse_amount(amount_str)
                    except Exception:
                        continue

                    if amount == 0:
                        continue

                    # Extract cuota_mes (col 6) â€” separate from amount
                    cuota_mes = 0.0
                    if len(cells) > 6 and cells[6].strip():
                        try:
                            cuota_mes = abs(parse_amount(cells[6].strip()))
                        except Exception:
                            cuota_mes = 0.0

                    # Extract valor_pendiente (col 7)
                    valor_pendiente = 0.0
                    if len(cells) > 7 and cells[7].strip():
                        try:
                            valor_pendiente = abs(parse_amount(cells[7].strip()))
                        except Exception:
                            valor_pendiente = 0.0

                    # Extract num_cuotas (col 4) â€” format "X de Y"
                    num_cuotas_actual: Optional[int] = None
                    num_cuotas_total: Optional[int] = None
                    if len(cells) > 4 and cells[4].strip():
                        raw_cuotas = cells[4].strip()
                        if _is_doubled_text(raw_cuotas):
                            raw_cuotas = re.sub(r'(.)\1', r'\1', raw_cuotas)
                        num_cuotas_actual, num_cuotas_total = _parse_cuotas(raw_cuotas)

                    mov_type = 'Ingreso' if amount < 0 else 'Egreso'
                    es_pago = 'pago tarjeta' in description.lower() or 'pago tc' in description.lower()
                    aplica = cuota_mes > 0 or es_pago
                    diferido = (not aplica) and (cuota_mes == 0) and (
                        _FALABELLA_SEGURO_DESC not in description.lower()
                    )

                    movements.append({
                        'date': date,
                        'description': description,
                        'amount': abs(amount),
                        'type': mov_type,
                        'cuota_mes': cuota_mes,
                        'valor_pendiente': valor_pendiente,
                        'num_cuotas_actual': num_cuotas_actual,
                        'num_cuotas_total': num_cuotas_total,
                        'aplica_este_extracto': aplica,
                        'es_pago_tarjeta': es_pago,
                        'es_diferido_anterior': diferido,
                    })

    return movements


# ---------------------------------------------------------------------------
# Davivienda credit-card parser
# ---------------------------------------------------------------------------

def _extract_davivienda_credit_metadata(text: str) -> dict:
    """Extract payment metadata from a Davivienda credit-card statement."""
    metadata: dict = {
        'min_payment': None,
        'total_payment': None,
        'fecha_corte': None,
        'fecha_limite_pago': None,
        'cupo_total': None,
        'cupo_disponible': None,
    }

    lines = [ln.strip() for ln in text.split('\n')]

    def _amount_after(s: str, keyword: str) -> Optional[float]:
        """Return the first $ amount that appears AFTER `keyword` in string `s`."""
        idx = s.lower().find(keyword.lower())
        if idx == -1:
            return None
        m = re.search(r'[$]\s*([\d.,]+)', s[idx + len(keyword):])
        if m:
            try:
                return abs(parse_amount(m.group(1)))
            except Exception:
                pass
        return None

    def _next_amount_line(idx: int, max_ahead: int = 5) -> Optional[float]:
        for j in range(idx + 1, min(idx + 1 + max_ahead, len(lines))):
            m = re.search(r'[$]\s*([\d.,]+)', lines[j])
            if m:
                try:
                    v = abs(parse_amount(m.group(1)))
                    if v > 0:
                        return v
                except Exception:
                    pass
        return None

    for i, raw in enumerate(lines):
        if not raw:
            continue
        lower = raw.lower()

        # Billing period â†’ fecha_corte is the END date
        # Looks like: "08/Mar/2026 - 08/Abr/2026"
        if metadata['fecha_corte'] is None:
            period_m = re.search(
                r'(\d{2}/[A-Za-z]{3}/\d{4})\s*[-â€“]\s*(\d{2}/[A-Za-z]{3}/\d{4})',
                raw,
            )
            if period_m:
                fecha = _parse_davivienda_cc_date(period_m.group(2))
                if fecha:
                    metadata['fecha_corte'] = fecha

        # Payment deadline: "25/Abr/2026"
        if metadata['fecha_limite_pago'] is None and (
            'fecha lÃ­mite' in lower or 'fecha limite' in lower
        ):
            # Check this line and the next two for a date
            for j in range(i, min(i + 3, len(lines))):
                dm = re.search(r'(\d{2}/[A-Za-z]{3}/\d{4})', lines[j])
                if dm:
                    fecha = _parse_davivienda_cc_date(dm.group(1))
                    if fecha:
                        metadata['fecha_limite_pago'] = fecha
                        break

        # Amount fields â€” look after keyword on same line first, then next lines
        if 'pago total' in lower and metadata['total_payment'] is None:
            amt = _amount_after(raw, 'pago total') or _next_amount_line(i)
            if amt:
                metadata['total_payment'] = amt

        if ('pago mÃ­nimo' in lower or 'pago minimo' in lower) and metadata['min_payment'] is None:
            kw = 'pago mÃ­nimo' if 'pago mÃ­nimo' in lower else 'pago minimo'
            amt = _amount_after(raw, kw) or _next_amount_line(i)
            if amt:
                metadata['min_payment'] = amt

        if 'cupo total' in lower and metadata['cupo_total'] is None:
            amt = _amount_after(raw, 'cupo total') or _next_amount_line(i)
            if amt:
                metadata['cupo_total'] = amt

        if 'cupo disponible' in lower and 'avances' not in lower and metadata['cupo_disponible'] is None:
            amt = _amount_after(raw, 'cupo disponible') or _next_amount_line(i)
            if amt:
                metadata['cupo_disponible'] = amt

    return metadata


def _parse_davivienda_credit(file_path: str, full_text: str, password: str | None = None) -> list[dict]:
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
            for table in page.extract_tables():
                # Some Davivienda PDFs use merged cells: one row contains all
                # descriptions / cuotas / valores as newline-separated lists,
                # while each subsequent date row carries only the numeric cols.
                # We collect those lists here and inject them into date rows.
                pending_descriptions: list[str] = []
                pending_cuotas: list[str] = []
                pending_valor_pagar: list[str] = []

                for row in table:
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


# ---------------------------------------------------------------------------
# Davivienda savings/checking account parser
# ---------------------------------------------------------------------------

def _parse_davivienda(file_path: str, full_text: str, password: str | None = None) -> list[dict]:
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
        raise ValueError('No se pudo determinar el a?o del extracto Davivienda')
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
            for table in page.extract_tables():
                for row in table:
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
                    })

    return movements, davivienda_meta


# ---------------------------------------------------------------------------
# Generic parsers (non-Falabella banks)
# ---------------------------------------------------------------------------

def _parse_table_row(row: list, bank_name: str) -> Optional[dict]:
    """Try to parse a generic table row into a movement."""
    try:
        cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
        if len(cells) < 3:
            return None

        date_pattern = re.compile(r'\d{2}/\d{2}(/\d{4})?')
        date_cell = None
        date_idx = -1
        for i, cell in enumerate(cells[:3]):
            if date_pattern.match(cell):
                date_cell = cell
                date_idx = i
                break

        if date_cell is None:
            return None

        remaining = cells[date_idx + 1:]
        if not remaining:
            return None

        amount = None
        amount_idx = -1
        for i in range(len(remaining) - 1, -1, -1):
            try:
                amount = parse_amount(remaining[i])
                amount_idx = i
                break
            except (ValueError, AttributeError):
                continue

        if amount is None:
            return None

        description = ' '.join(remaining[:amount_idx]).strip()
        if not description:
            return None

        mov_type = 'Egreso' if amount < 0 else 'Ingreso'
        amount = abs(amount)

        return {
            'date': date_cell,
            'description': description,
            'amount': amount,
            'type': mov_type,
        }
    except Exception:
        return None


def _parse_regex_match(match: re.Match, bank_name: str) -> Optional[dict]:
    """Parse a regex match into a movement."""
    try:
        groups = match.groups()
        if bank_name == 'bancolombia' and len(groups) >= 4:
            date, description, amount_str, _ = groups[:4]
            amount = parse_amount(amount_str)
        elif len(groups) >= 3:
            date, description, amount_str = groups[:3]
            amount = parse_amount(amount_str)
        else:
            return None

        description = description.strip()
        if len(description) < 2:
            return None

        mov_type = 'Egreso' if amount < 0 else 'Ingreso'
        amount = abs(amount)

        return {
            'date': date,
            'description': description,
            'amount': amount,
            'type': mov_type,
        }
    except Exception:
        return None
