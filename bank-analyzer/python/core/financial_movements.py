"""Shared rules for purchase-date spending and cash-flow reconciliation."""
from collections import defaultdict
from datetime import datetime

from core.constants import CC_PAYMENT_KEYWORDS, INTERNAL_MOVEMENT_KEYWORDS


def internal(description: str) -> bool:
    return any(word in (description or '').lower() for word in INTERNAL_MOVEMENT_KEYWORDS)


def card_payment(description: str) -> bool:
    return any(word in (description or '').upper() for word in CC_PAYMENT_KEYWORDS)


def purchase_month(movement) -> str | None:
    try:
        return datetime.strptime(movement.date, '%d/%m/%Y').strftime('%Y-%m')
    except (ValueError, TypeError):
        return None


def spending_purchases(rows):
    """Yield (movement, statement) once per purchase across installment statements.

    Preserve repeated transactions within a statement. Exclude card repayments
    and internal transfers from spending to avoid counting purchases twice.
    """
    groups = defaultdict(list)
    for movement, statement in sorted(rows, key=lambda pair: (pair[1].year, pair[1].month, pair[0].id)):
        if movement.type != 'Egreso' or movement.es_pago_tarjeta or internal(movement.description):
            continue
        if statement.statement_type == 'cuenta_ahorro' and card_payment(movement.description):
            continue
        if not purchase_month(movement):
            continue
        if statement.statement_type != 'tarjeta_credito' or (movement.num_cuotas_total or 0) <= 1:
            yield movement, statement
            continue
        key = (movement.date, ' '.join(movement.description.lower().split()),
               movement.amount, movement.num_cuotas_total)
        candidates = groups[key]
        group = next((g for g in candidates if statement.id not in g[2]
                      and (not movement.bank_reference or not g[0].bank_reference
                           or movement.bank_reference == g[0].bank_reference)), None)
        score = lambda m: (bool(m.cuota_mes and m.cuota_mes > 0), not m.es_diferido_anterior)
        if group is None:
            candidates.append([movement, statement, {statement.id}])
        else:
            group[2].add(statement.id)
            if score(movement) > score(group[0]):
                group[0], group[1] = movement, statement
    for candidates in groups.values():
        for movement, statement, _ in candidates:
            yield movement, statement
