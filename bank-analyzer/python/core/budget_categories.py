import re
import unicodedata


def is_budget_category(name: str) -> bool:
    normalized = ''.join(c for c in unicodedata.normalize('NFKD', name.lower()) if not unicodedata.combining(c))
    words = set(re.findall(r'[a-z]+', normalized))
    if words & {'salario', 'sueldo', 'nomina', 'ingreso', 'ingresos'}:
        return False
    if 'tarjeta' in words and words & {'pago', 'abono', 'pagos', 'abonos'}:
        return False
    return True
