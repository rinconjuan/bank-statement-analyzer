"""Monthly unified financial summary endpoint.

Crosses data from Davivienda savings account and Falabella credit card
for the same calendar month and returns a single consolidated view.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from models.database import get_db, Month, Movement
from models.schemas import (
    MonthlySummary, SalaryInfo, CreditCardSummaryInfo,
    SavingsAccountInfo, BalanceSummary, ExpenseBreakdownItem,
)
from core.constants import (
    FIXED_CHARGE_KEYWORDS, FALABELLA_PAYMENT_KEYWORDS,
    SALARY_KEYWORDS, SALARY_MIN_AMOUNT, INTERNAL_MOVEMENT_KEYWORDS,
)
from core.financial_movements import card_payment as is_card_payment

router = APIRouter()

_MONTH_NAMES_ES = [
    'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
    'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
]

# Keywords identifying internal bolsillo/pocket movements that should NOT count
# as real expenses or income in the monthly balance.
# Imported from core/constants.py — single source of truth shared across the backend.
_INTERNAL_MOVEMENT_KEYWORDS = INTERNAL_MOVEMENT_KEYWORDS

# Expense classification groups for the QUÉ SALIÓ breakdown.
# Order matters: first match wins. 'otras_compras' is the fallback.
#
# FIX: 'LLAVE OTRA ENTIDAD' was too short and matched both:
#   - "Transferencia A Llave Otra Entidad Redeban BreB"  (real transfer)
#   - "Compra A Comercio Llave Otra Entidad Redeban BreB" (card purchase at POS)
# Using the full phrase 'TRANSFERENCIA A LLAVE OTRA ENTIDAD' prevents the false match.
_EXPENSE_GROUPS: list[dict] = [
    {
        'key': 'falabella',
        'label': 'Pago Falabella',
        'icon': '💳',
        'keywords': ('FALABELLA', 'CMR', 'BANCO FALABELLA'),
    },
    {
        'key': 'impuestos',
        'label': 'Impuestos / PSE',
        'icon': '🏛️',
        'keywords': ('SECRETARIA', 'HACIENDA', 'PSE', 'DIAN'),
    },
    {
        'key': 'transferencias',
        'label': 'Transferencias',
        'icon': '🔀',
        # IMPORTANT: use full phrase so "Compra A Comercio Llave Otra Entidad" is NOT matched here.
        # That description shares "Llave Otra Entidad" but is a POS purchase, not a transfer.
        'keywords': ('TRANSFERENCIA A LLAVE OTRA ENTIDAD', 'DAVIPLATA', 'TRANSFERENCIA ENVIADA'),
    },
    {
        'key': 'bancarios',
        'label': 'Gastos bancarios',
        'icon': '🏦',
        'keywords': ('COBRO', 'IVA POR', 'COMISION', 'OPCION CUENTA DIGITAL', 'CUOTA DIGITAL'),
    },
    {
        'key': 'retiros',
        'label': 'Retiros cajero',
        'icon': '🏧',
        'keywords': ('RETIRO', 'CAJERO'),
    },
]


def _is_internal_movement(description: str) -> bool:
    """Return True if this movement is an internal bolsillo/pocket transfer."""
    desc_lower = description.lower()
    return any(kw in desc_lower for kw in _INTERNAL_MOVEMENT_KEYWORDS)


def _is_fixed_charge(description: str) -> bool:
    desc_upper = description.upper()
    return any(kw in desc_upper for kw in FIXED_CHARGE_KEYWORDS)


def _date_sort_key(date_str: str) -> tuple:
    parts = date_str.split('/')
    if len(parts) == 3:
        try:
            return (int(parts[2]), int(parts[1]), int(parts[0]))
        except ValueError:
            pass
    return (0, 0, 0)


def _detect_salary(movements: list) -> tuple[float, str, str] | None:
    """Return (amount, description, date) of the best salary candidate."""
    best = None
    for mv in movements:
        if mv.type != 'Ingreso':
            continue
        desc_upper = mv.description.upper()
        is_salary = any(kw in desc_upper for kw in SALARY_KEYWORDS)
        if is_salary and mv.amount >= SALARY_MIN_AMOUNT:
            if best is None or mv.amount > best[0]:
                best = (mv.amount, mv.description, mv.date)
    return best


def _classify_expense(description: str) -> str:
    """Return the expense group key for a given movement description."""
    desc_upper = description.upper()
    for group in _EXPENSE_GROUPS:
        if any(kw in desc_upper for kw in group['keywords']):
            return group['key']
    return 'otras_compras'


def _next_month(year: int, month: int) -> tuple[int, int]:
    """Return (year, month) for the month following the given one."""
    if month == 12:
        return year + 1, 1
    return year, month + 1


def _prev_month(year: int, month: int) -> tuple[int, int]:
    """Return (year, month) for the month preceding the given one."""
    if month == 1:
        return year - 1, 12
    return year, month - 1


def _find_confirmed_falabella_payment(
    year: int, month: int, expected_amount: float, db: Session,
) -> tuple[float, str | None]:
    """
    Look in next month's Davivienda for a Falabella payment that confirms the
    current month's credit card balance was paid.

    Returns (amount, date) or (0.0, None) if not found.
    """
    next_year, next_month_num = _next_month(year, month)
    next_savings = db.query(Month).filter(
        Month.year == next_year,
        Month.month == next_month_num,
        Month.statement_type == 'cuenta_ahorro',
    ).first()
    if not next_savings:
        return 0.0, None

    mv_next = db.query(Movement).filter(Movement.month_id == next_savings.id).all()
    candidates = [
        mv for mv in mv_next
        if mv.type == 'Egreso'
        and any(kw in mv.description.upper() for kw in FALABELLA_PAYMENT_KEYWORDS)
    ]
    if not candidates:
        return 0.0, None

    # Accept any candidate if expected_amount is unknown, otherwise match within $10k
    for mv in sorted(candidates, key=lambda m: _date_sort_key(m.date)):
        if expected_amount <= 0 or abs(mv.amount - expected_amount) < 10_000:
            return mv.amount, mv.date

    # An unmatched payment cannot confirm this statement was paid.
    return 0.0, None


def _determine_month_status(
    year: int, month: int,
    has_savings: bool, has_credit: bool,
    db: Session,
) -> str:
    """Return PARCIAL, ACTIVO, or CERRADO for the given month.

    Rules:
    - No savings → always PARCIAL (savings is the source of truth)
    - Has savings, no credit card uploaded for this month:
        - If the user has NEVER uploaded any credit card → CERRADO (debit-only user)
        - If the user HAS credit cards in other months → PARCIAL (missing this month's card)
    - Has both → ACTIVO unless next month's savings is already uploaded → CERRADO
    """
    if not has_savings:
        return 'PARCIAL'

    if not has_credit:
        # Check if this user has ever uploaded any credit card statement
        any_credit = db.query(Month).filter(
            Month.statement_type == 'tarjeta_credito'
        ).first()

        if any_credit is None:
            # Pure debit user — savings alone is enough to close the month
            return 'CERRADO'
        else:
            # User has credit cards in other months but not this one → incomplete
            return 'PARCIAL'

    # Has both savings and credit — original logic
    next_year, next_month_num = _next_month(year, month)
    next_savings = db.query(Month).filter(
        Month.year == next_year,
        Month.month == next_month_num,
        Month.statement_type == 'cuenta_ahorro',
    ).first()
    if next_savings:
        return 'CERRADO'
    return 'ACTIVO'


def _get_prev_month_data(year: int, month: int, db: Session) -> dict:
    """Return prev_total_expenses and prev_nuevo_saldo from the previous calendar month.

    Used by the frontend to render semaphore indicators (spending up/down, balance improved).
    Returns empty values (None) if no data exists for the prior month.
    """
    prev_year, prev_month_num = _prev_month(year, month)
    prev_savings = db.query(Month).filter(
        Month.year == prev_year,
        Month.month == prev_month_num,
        Month.statement_type == 'cuenta_ahorro',
    ).all()

    if not prev_savings:
        return {'prev_total_expenses': None, 'prev_nuevo_saldo': None}

    mv_prev = db.query(Movement).filter(Movement.month_id.in_([m.id for m in prev_savings])).all()
    prev_real_expenses = sum(
        mv.amount for mv in mv_prev
        if mv.type == 'Egreso' and not _is_internal_movement(mv.description)
    )

    return {
        'prev_total_expenses': prev_real_expenses,
        'prev_nuevo_saldo': (sum(m.nuevo_saldo for m in prev_savings)
                             if all(m.nuevo_saldo is not None for m in prev_savings) else None),
    }


@router.get('/monthly', response_model=MonthlySummary)
def get_monthly_summary(
    year: int = Query(..., description='Year'),
    month: int = Query(..., description='Month (1-12)'),
    db: Session = Depends(get_db),
):
    """Return a unified monthly summary crossing savings and credit card data."""
    months = db.query(Month).filter(Month.year == year, Month.month == month).all()
    if not months:
        raise HTTPException(404, f'No statements found for {year}/{month:02d}')

    savings_months = [m for m in months if m.statement_type == 'cuenta_ahorro']
    credit_months = [m for m in months if m.statement_type == 'tarjeta_credito']
    savings_month = next(iter(savings_months), None)
    credit_month = next(iter(credit_months), None)
    def combined_balance(field):
        values = [getattr(m, field) for m in savings_months]
        return sum(values) if values and all(v is not None for v in values) else None

    month_label = _MONTH_NAMES_ES[month - 1] + f' {year}'

    # ── Savings account analysis ──────────────────────────────────────────
    salary_info: SalaryInfo | None = None
    savings_info: SavingsAccountInfo | None = None
    total_income = 0.0
    other_income = 0.0
    falabella_payment_amount = 0.0
    expense_breakdown: list[ExpenseBreakdownItem] = []

    if savings_month:
        mv_savings = db.query(Movement).filter(Movement.month_id.in_([m.id for m in savings_months])).all()
        mv_savings_sorted = sorted(mv_savings, key=lambda m: _date_sort_key(m.date))

        # Detect salary
        salary_candidate = _detect_salary(mv_savings_sorted)
        if salary_candidate:
            salary_info = SalaryInfo(
                amount=salary_candidate[0],
                description=salary_candidate[1],
                date=salary_candidate[2],
                confirmed=False,
            )

        # Income totals — exclude internal bolsillo/rendimiento movements
        real_income_mvs = [
            mv for mv in mv_savings_sorted
            if mv.type == 'Ingreso' and not _is_internal_movement(mv.description)
        ]
        total_income = sum(mv.amount for mv in real_income_mvs)
        salary_amount = salary_info.amount if salary_info else 0.0
        other_income = total_income - salary_amount

        # Detect Falabella payment(s) in savings
        falabella_payments = [
            mv for mv in mv_savings_sorted
            if mv.type == 'Egreso' and any(kw in mv.description.upper() for kw in FALABELLA_PAYMENT_KEYWORDS)
        ]
        falabella_payment_amount = sum(mv.amount for mv in falabella_payments)

        # Amount moved to bolsillo pocket this month (from egreso movements that are internal)
        ahorro_mes = sum(
            mv.amount for mv in mv_savings_sorted
            if mv.type == 'Egreso'
            and _is_internal_movement(mv.description)
            and mv not in falabella_payments
            and 'rendimientos' not in mv.description.lower()
        )

        # Other real expenses = all debits except Falabella payments and internal transfers
        other_expenses_savings = sum(
            mv.amount for mv in mv_savings_sorted
            if mv.type == 'Egreso'
            and mv not in falabella_payments
            and not _is_internal_movement(mv.description)
        )

        # ── Expense breakdown (QUÉ SALIÓ) ─────────────────────────────────
        # Accumulate amounts per group for all real egress movements
        group_totals: dict[str, dict] = {}
        for mv in mv_savings_sorted:
            if mv.type != 'Egreso' or _is_internal_movement(mv.description):
                continue
            key = 'falabella' if is_card_payment(mv.description) else _classify_expense(mv.description)
            if key not in group_totals:
                group_totals[key] = {'amount': 0.0, 'count': 0}
            group_totals[key]['amount'] += mv.amount
            group_totals[key]['count'] += 1

        # Build ordered list: defined groups first, then otras_compras
        group_meta = {g['key']: g for g in _EXPENSE_GROUPS}
        group_meta['otras_compras'] = {
            'key': 'otras_compras', 'label': 'Otras compras', 'icon': '🛒',
        }
        # Use the credit card's actual bank name for the payment label when available
        credit_bank_label = (
            f'Pago {credit_month.bank_name.title()}'
            if credit_month and credit_month.bank_name
            else 'Pago Falabella'
        )
        for g_key in [g['key'] for g in _EXPENSE_GROUPS] + ['otras_compras']:
            totals = group_totals.get(g_key)
            if not totals or totals['amount'] <= 0:
                continue
            meta = group_meta[g_key]
            tooltip: str | None = None
            if g_key == 'falabella':
                prev_year, prev_month_num = _prev_month(year, month)
                prev_month_label = _MONTH_NAMES_ES[prev_month_num - 1]
                tooltip = f'Cubre consumos del extracto {prev_month_label}'
            expense_breakdown.append(ExpenseBreakdownItem(
                label=credit_bank_label if g_key == 'falabella' else meta['label'],
                icon=meta['icon'],
                amount=totals['amount'],
                tooltip=tooltip,
                count=totals['count'],
            ))

        opening_balance = combined_balance('saldo_anterior')
        closing_balance = combined_balance('nuevo_saldo')

        savings_info = SavingsAccountInfo(
            opening_balance=opening_balance if opening_balance is not None else 0.0,
            closing_balance=closing_balance if closing_balance is not None else 0.0,
            other_expenses=other_expenses_savings,
            saldo_anterior=opening_balance or 0.0,
            nuevo_saldo=closing_balance or 0.0,
            saldo_bolsillo=combined_balance('saldo_bolsillo') or 0.0,
            ahorro_mes=ahorro_mes,
        )

    # ── Credit card analysis ─────────────────────────────────────────────
    credit_info: CreditCardSummaryInfo | None = None

    if credit_month:
        mv_credit = db.query(Movement).filter(Movement.month_id.in_([m.id for m in credit_months])).all()

        # Collect all payment movements
        pagos = sorted(
            [mv for mv in mv_credit if mv.es_pago_tarjeta],
            key=lambda m: _date_sort_key(m.date),
        )
        total_pagado = sum(mv.amount for mv in pagos)
        payment_date = pagos[0].date if pagos else None
        payment_date_end = pagos[-1].date if len(pagos) > 1 else None
        payment_count = len(pagos)

        # Consumos nuevos: same rule as credit-summary endpoint
        consumos_nuevos = 0.0
        for mv in mv_credit:
            if mv.es_pago_tarjeta or mv.type != 'Egreso':
                continue
            cuota = mv.cuota_mes or 0.0
            if _is_fixed_charge(mv.description):
                consumos_nuevos += mv.amount
            elif cuota > 0:
                consumos_nuevos += cuota

        # Check if savings payment matches credit card payment
        payment_confirmed = False
        if falabella_payment_amount > 0 and total_pagado > 0:
            diff = abs(falabella_payment_amount - total_pagado)
            payment_confirmed = diff < 1.0  # allow 1 COP rounding difference

        credit_info = CreditCardSummaryInfo(
            payment_made=total_pagado,
            payment_date=payment_date,
            payment_date_end=payment_date_end,
            payment_count=payment_count,
            consumos_periodo=consumos_nuevos,
            next_payment_total=sum(m.total_payment or 0.0 for m in credit_months) if all(m.total_payment is not None for m in credit_months) else 0.0,
            next_payment_min=sum(m.min_payment or 0.0 for m in credit_months) if all(m.min_payment is not None for m in credit_months) else 0.0,
            next_payment_date=credit_month.fecha_limite_pago,
            payment_confirmed=payment_confirmed,
        )

    # ── Patrimonio (Fix 8) ────────────────────────────────────────────────
    patrimonio_davivienda = 0.0
    if savings_month:
        # saldo_bolsillo is already included within nuevo_saldo — they are the
        # same money viewed from two angles (total balance vs pocket sub-balance).
        # Patrimonio Davivienda is simply the total account balance.
        patrimonio_davivienda = combined_balance('nuevo_saldo') or 0.0

    # Credit limits and billed payments do not establish the outstanding debt.
    # A missing credit statement may also leave the balance unknown.
    has_recorded_credit = db.query(Month.id).filter(Month.statement_type == 'tarjeta_credito').first() is not None
    patrimonio_neto = None if has_recorded_credit else patrimonio_davivienda

    # ── Month status ──────────────────────────────────────────────────────
    month_status = _determine_month_status(
        year, month,
        has_savings=savings_month is not None,
        has_credit=credit_month is not None,
        db=db,
    )

    # ── Next Falabella payment confirmation (for ACTIVO/CERRADO) ─────────
    next_payment_confirmed = False
    next_payment_confirmation_date: str | None = None
    next_payment_confirmation_amount = 0.0

    if credit_info and len(credit_months) == 1 and len(savings_months) <= 1 and credit_info.next_payment_total > 0 and month_status == 'CERRADO':
        conf_amount, conf_date = _find_confirmed_falabella_payment(
            year, month, credit_info.next_payment_total, db,
        )
        if conf_date:
            next_payment_confirmed = True
            next_payment_confirmation_date = conf_date
            next_payment_confirmation_amount = conf_amount

    # ── Balance ───────────────────────────────────────────────────────────
    balance_info: BalanceSummary | None = None
    ahorro_real: float | None = None

    if savings_info or credit_info:
        # Savings debits are the cash outflow for this calendar month.
        # Payments printed on a credit statement may predate this month.
        card_payment = falabella_payment_amount
        other_exp = savings_info.other_expenses if savings_info else 0.0
        diff = total_income - card_payment - other_exp
        bal_change = savings_info.closing_balance - savings_info.opening_balance if savings_info else 0.0
        matches = (
            savings_month is not None
            and opening_balance is not None
            and closing_balance is not None
            and abs(diff - bal_change) <= 0.02
        )

        balance_info = BalanceSummary(
            income=total_income,
            card_payment=card_payment,
            other_expenses=other_exp,
            difference=diff,
            matches_statement=matches,
            balance_change=bal_change,
            reconciliation_difference=(
                round(diff - bal_change, 2)
                if savings_month and opening_balance is not None
                and closing_balance is not None else None
            ),
        )

        # Ahorro real = diferencia - confirmed next Falabella payment (CERRADO only)
        if month_status == 'CERRADO' and next_payment_confirmed:
            ahorro_real = diff - next_payment_confirmation_amount

    return MonthlySummary(
        year=year,
        month=month,
        month_label=month_label,
        month_status=month_status,
        salary=salary_info,
        other_income=other_income,
        total_income=total_income,
        credit_card=credit_info,
        savings_account=savings_info,
        balance=balance_info,
        has_savings=savings_month is not None,
        has_credit=credit_month is not None,
        patrimonio_davivienda=patrimonio_davivienda,
        patrimonio_neto=patrimonio_neto,
        expense_breakdown=expense_breakdown,
        next_payment_confirmed=next_payment_confirmed,
        next_payment_confirmation_date=next_payment_confirmation_date,
        next_payment_confirmation_amount=next_payment_confirmation_amount,
        ahorro_real=ahorro_real,
        savings_bank_name=savings_month.bank_name if savings_month else None,
        credit_bank_name=credit_month.bank_name if credit_month else None,
        # CC↔Savings cross-check
        cc_payment_from_savings=falabella_payment_amount,
        cc_payment_cross_confirmed=(
            credit_info.payment_confirmed if credit_info else False
        ),
        cc_payment_cross_diff=(
            round(falabella_payment_amount - credit_info.payment_made, 2)
            if credit_info and credit_info.payment_made > 0
            else 0.0
        ),
        # Previous-month data for semaphore indicators
        **_get_prev_month_data(year, month, db),
        multiple_statements=(
            sum(m.statement_type == 'cuenta_ahorro' for m in months) > 1
            or sum(m.statement_type == 'tarjeta_credito' for m in months) > 1
        ),
    )


@router.get('/available-months', response_model=list[dict])
def get_available_months(db: Session = Depends(get_db)):
    """Return list of (year, month) pairs that have at least one statement."""
    rows = db.query(Month.year, Month.month).distinct().order_by(
        Month.year.desc(), Month.month.desc()
    ).all()
    return [
        {
            'year': r.year,
            'month': r.month,
            'label': _MONTH_NAMES_ES[r.month - 1] + f' {r.year}',
        }
        for r in rows
    ]
