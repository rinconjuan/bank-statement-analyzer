"""Geometry helpers for text-based Davivienda PDFs."""
import re
import unicodedata


def cell_text(page, bbox):
    """Rebuild spaces from glyph distances inside a single table cell."""
    if not bbox:
        return ''
    chars = page.crop(bbox).chars
    if not chars:
        return ''
    lines = []
    for char in sorted(chars, key=lambda c: (round(c['top'] / 3), c['x0'])):
        if not lines or abs(char['top'] - lines[-1][0]['top']) > 3:
            lines.append([char])
        else:
            lines[-1].append(char)
    output = []
    for line in lines:
        result = ''
        previous = None
        for char in sorted(line, key=lambda c: c['x0']):
            value = char['text']
            if previous and result and not result[-1].isspace() and not value[:1].isspace():
                gap = char['x0'] - previous['x1']
                if gap > max(1.0, min(char['size'], previous['size']) * 0.15):
                    result += ' '
            result += value
            previous = char
        output.append(result.strip())
    return ' '.join(part for part in output if part)


def _normal(value):
    return unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode().lower()


def credit_limits(pages):
    """Read values directly below their labels, in the same column."""
    found = {'cupo_total': None, 'cupo_disponible': None}
    for page in pages:
        words = page.extract_words(x_tolerance=2, y_tolerance=3)
        for i, word in enumerate(words[:-1]):
            if _normal(word['text']) != 'cupo':
                continue
            following = words[i + 1]
            if abs(following['top'] - word['top']) > 4 or following['x0'] - word['x1'] > 12:
                continue
            label = _normal(following['text'])
            key = {'total': 'cupo_total', 'disponible': 'cupo_disponible'}.get(label)
            if not key or found[key] is not None:
                continue
            if i + 2 < len(words):
                extra = words[i + 2]
                if abs(extra['top'] - word['top']) <= 4 and extra['x0'] - following['x1'] < 12 and _normal(extra['text']) == 'para':
                    continue
            candidates = []
            for candidate in words:
                dy = candidate['top'] - word['top']
                if not (3 < dy <= 22 and abs(candidate['x0'] - word['x0']) <= 9):
                    continue
                match = re.fullmatch(r'\$([\d.,]+)', candidate['text'])
                if match:
                    candidates.append((dy, match.group(1)))
            if candidates:
                from core.pdf_parser import parse_amount
                try:
                    found[key] = parse_amount(min(candidates)[1])
                except ValueError:
                    pass
    return found


def credit_descriptions(pages):
    """Read purchase descriptions between the date and transaction amount."""
    from core.pdf_parser import parse_amount, _parse_davivienda_cc_date
    result = []
    for page in pages:
        words = page.extract_words(x_tolerance=2, y_tolerance=3)
        for date in words:
            if not re.fullmatch(r'\d{2}[A-Za-z]{3}\d{4}', date['text']):
                continue
            parsed = _parse_davivienda_cc_date(date['text'])
            if not parsed:
                continue
            same_line = [w for w in words if abs(w['top'] - date['top']) <= 2
                         and w['x0'] > date['x1']]
            amounts = [w for w in same_line if re.fullmatch(r'\$[\d.,]+', w['text'])]
            if not amounts:
                continue
            amount = min(amounts, key=lambda w: w['x0'])
            # Purchase values occupy the column immediately before installments.
            if not 235 / 612 <= amount['x0'] / page.width <= 295 / 612 or amount['x0'] <= date['x1'] + 2:
                continue
            bbox = (date['x1'] + 1, date['top'] - 0.5,
                    amount['x0'] - 1, date['bottom'] + 0.5)
            description = cell_text(page, bbox)
            if description:
                result.append({'date': parsed, 'amount': parse_amount(amount['text']),
                               'type': 'Egreso', 'description': description})
    return result


def credit_payment_amounts(pages):
    """Read the minimum and billed payment below their own column labels."""
    found = {'min_payment': None, 'total_payment': None}
    from core.pdf_parser import parse_amount
    for page in pages:
        words = page.extract_words(x_tolerance=2, y_tolerance=3)
        for i, word in enumerate(words[:-1]):
            if _normal(word['text']) != 'pago':
                continue
            label = words[i + 1]
            if abs(label['top'] - word['top']) > 3 or not 0 <= label['x0'] - word['x1'] <= 12:
                continue
            key = {'minimo': 'min_payment', 'total': 'total_payment'}.get(_normal(label['text']))
            if not key or found[key] is not None:
                continue
            for candidate in words:
                dy = candidate['top'] - word['top']
                if not (3 < dy <= 22 and abs(candidate['x0'] - word['x0']) <= 9):
                    continue
                match = re.fullmatch(r'\$([\d.,]+)', candidate['text'])
                if match:
                    found[key] = parse_amount(match.group(1))
                    break
    return found
