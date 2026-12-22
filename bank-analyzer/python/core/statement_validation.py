"""Checks for extracted statements before database insertion."""
from collections import Counter
from datetime import datetime
from decimal import Decimal


def validate_statement(movements: list[dict], metadata: dict) -> list[str]:
    warnings = []
    invalid = 0
    for movement in movements:
        try:
            datetime.strptime(movement['date'], '%d/%m/%Y')
        except (ValueError, KeyError):
            invalid += 1
    if invalid:
        warnings.append(f'{invalid} movimientos tienen fechas incompletas o inv?lidas.')
    keys = Counter((m.get('date'), m.get('description'), m.get('amount'), m.get('type'))
                   for m in movements)
    if any(n > 1 for n in keys.values()):
        warnings.append('Hay movimientos id?nticos. Verifica si son transacciones distintas.')
    opening, closing = metadata.get('saldo_anterior'), metadata.get('nuevo_saldo')
    if opening is not None and closing is not None:
        net = sum((Decimal(str(m['amount'])) * (1 if m['type'] == 'Ingreso' else -1)
                   for m in movements), Decimal(0))
        difference = Decimal(str(closing)) - Decimal(str(opening))
        if abs(net - difference) > Decimal('0.02'):
            warnings.append('La suma de movimientos no coincide con la variaci?n del saldo.')
    return warnings
