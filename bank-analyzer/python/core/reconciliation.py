"""Read-only statement reconciliation using the balances recorded by the bank."""
from collections import defaultdict, Counter
from decimal import Decimal


def reconcile_statement(statement, movements):
    def money(value):
        return Decimal(str(value or 0))

    income = sum((money(m.amount) for m in movements if m.type == 'Ingreso'), Decimal(0))
    expenses = sum((money(m.amount) for m in movements if m.type == 'Egreso'), Decimal(0))
    groups = defaultdict(list)
    for m in movements:
        key = (m.date, ' '.join(m.description.lower().split()), money(m.amount), m.type)
        groups[key].append(m)
    candidates = []
    for group in groups.values():
        refs = Counter(m.bank_reference for m in group if m.bank_reference)
        if len(group) > 1:
            for m in group:
                candidates.append({
                    'id': m.id, 'date': m.date, 'description': m.description,
                    'amount': m.amount, 'bank_reference': m.bank_reference,
                    'distinct_reference': bool(m.bank_reference and refs[m.bank_reference] == 1),
                })

    opening = statement.saldo_anterior
    closing = statement.nuevo_saldo
    difference = None
    if statement.statement_type == 'cuenta_ahorro' and opening is not None and closing is not None:
        difference = money(opening) + income - expenses - money(closing)
    unresolved = any(not row['distinct_reference'] for row in candidates)
    if difference is not None and abs(difference) > Decimal('0.02'):
        status = 'difference'
    elif difference is None or unresolved or not movements:
        status = 'review'
    else:
        status = 'verified'
    return {
        'id': statement.id, 'year': statement.year, 'month': statement.month,
        'bank_name': statement.bank_name, 'file_name': statement.file_name,
        'statement_type': statement.statement_type, 'status': status,
        'opening': opening, 'closing': closing, 'income': float(income),
        'expenses': float(expenses), 'difference': float(difference) if difference is not None else None,
        'movement_count': len(movements), 'candidates': candidates,
        'total_payment': statement.total_payment if statement.statement_type == 'tarjeta_credito' else None,
    }
