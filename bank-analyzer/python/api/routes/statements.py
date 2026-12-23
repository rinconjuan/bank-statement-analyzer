from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session
from collections import defaultdict
import tempfile
import json
import os
from datetime import datetime

from models.database import get_db, Month, Movement
from models.schemas import (
    UploadResponse, MonthWithStats, Movement as MovementSchema, CreditSummary, CreditSummaryMonth,
)
from core.pdf_parser import parse_pdf, PDFPasswordRequiredError
from core.statement_validation import validate_statement, duplicate_indices
from core.reconciliation import reconcile_statement
from core.categorizer import auto_categorize_movements
from core.constants import FIXED_CHARGE_KEYWORDS, INTERNAL_MOVEMENT_KEYWORDS

router = APIRouter()

_MONTH_NAMES_ES = [
    'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
    'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
]


def _ym_to_label(ym: str) -> str:
    try:
        year, month = ym.split('-')
        return f'{_MONTH_NAMES_ES[int(month) - 1]} {year}'
    except Exception:
        return ym


def _date_to_ym(date_str: str) -> str:
    parts = date_str.split('/')
    if len(parts) == 3:
        return f'{parts[2]}-{parts[1]}'
    return date_str


@router.post('/upload', response_model=UploadResponse)
async def upload_statement(
    file: UploadFile = File(...),
    statement_type: str = Form('cuenta_ahorro'),
    bank: str = Form(''),
    password: str = Form(''),
    confirm_warnings: bool = Form(False),
    review_edits: str = Form('[]'),
    db: Session = Depends(get_db),
):
    if not file.filename or not file.filename.lower().endswith('.pdf'):
        raise HTTPException(400, 'Only PDF files are accepted')

    valid_types = {'cuenta_ahorro', 'tarjeta_credito'}
    if statement_type not in valid_types:
        statement_type = 'cuenta_ahorro'

    if bank not in ('', 'davivienda', 'bancolombia', 'falabella', 'bbva', 'nequi'):
        raise HTTPException(400, 'Banco no disponible')

    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        pdf_password = password.strip() or None
        movements_data, bank_name, pdf_meta = parse_pdf(
            tmp_path,
            password=pdf_password,
            statement_type=statement_type,
            bank_hint=bank or None,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except PDFPasswordRequiredError:
        raise HTTPException(422, detail='PDF_PASSWORD_REQUIRED')
    finally:
        os.unlink(tmp_path)

    if not movements_data:
        raise HTTPException(422, 'No movements found in PDF')

    duplicates = duplicate_indices(movements_data)
    if confirm_warnings:
        try:
            edits = json.loads(review_edits)
            if not isinstance(edits, list):
                raise ValueError()
            changes = {}
            for edit in edits:
                i = edit['index']
                if type(i) is not int or i not in duplicates or i in changes:
                    raise ValueError()
                if edit.get('remove'):
                    changes[i] = None
                    continue
                date = str(edit['date'])
                datetime.strptime(date, '%d/%m/%Y')
                description = str(edit['description']).strip()
                amount = float(edit['amount'])
                kind = edit['type']
                import math
                if not description or not math.isfinite(amount) or amount <= 0 or kind not in ('Ingreso', 'Egreso'):
                    raise ValueError()
                changes[i] = dict(movements_data[i], date=date, description=description, amount=amount, type=kind)
            movements_data = [changes.get(i, m) for i, m in enumerate(movements_data) if changes.get(i, m) is not None]
            if not movements_data:
                raise ValueError()
        except (ValueError, TypeError, KeyError, OverflowError):
            raise HTTPException(422, 'Cambios de revisión inválidos')
    warnings = validate_statement(movements_data, pdf_meta)
    if warnings and not confirm_warnings:
        rows = [dict(index=i, date=movements_data[i]['date'], description=movements_data[i]['description'],
                     amount=movements_data[i]['amount'], type=movements_data[i]['type'],
                     bank_reference=movements_data[i].get('bank_reference')) for i in sorted(duplicates)]
        raise HTTPException(409, detail={'code': 'PDF_REVIEW_REQUIRED', 'warnings': warnings, 'duplicates': rows})

    # Determine year/month:
    # For Falabella credit cards use fecha_corte (most accurate).
    # Fall back to the first movement date otherwise.
    fecha_corte = pdf_meta.get('fecha_corte')
    if fecha_corte:
        parts = fecha_corte.split('/')
        if len(parts) == 3:
            day, month_num, year = int(parts[0]), int(parts[1]), int(parts[2])
        else:
            fecha_corte = None

    if not fecha_corte and pdf_meta.get('period_year') and pdf_meta.get('period_month'):
        year, month_num = pdf_meta['period_year'], pdf_meta['period_month']
    elif not fecha_corte:
        first_date = next((m['date'] for m in movements_data if m.get('date')), None)
        if first_date is None:
            raise HTTPException(422, 'Could not determine statement date from PDF')
        parts = first_date.split('/')
        if len(parts) == 3:
            day, month_num, year = int(parts[0]), int(parts[1]), int(parts[2])
        elif len(parts) == 2:
            raise HTTPException(422, 'No se pudo determinar el año del extracto')
        else:
            now = datetime.now()
            month_num, year = now.month, now.year

    # Calculate consumos_periodo using the same rule as the credit-summary endpoint:
    #   SUM(cuota_mes where cuota_mes > 0) + SUM(amount for fixed-charge lines)
    consumos_periodo = 0.0
    for m in movements_data:
        if m.get('es_pago_tarjeta'):
            continue
        if m.get('type') != 'Egreso':
            continue
        cuota = m.get('cuota_mes') or 0.0
        desc_upper = (m.get('description') or '').upper()
        is_fixed = any(kw in desc_upper for kw in FIXED_CHARGE_KEYWORDS)
        if is_fixed:
            consumos_periodo += m.get('amount', 0.0)
        elif cuota > 0:
            consumos_periodo += cuota

    db_month = Month(
        year=year,
        month=month_num,
        bank_name=bank_name,
        file_name=file.filename or 'statement.pdf',
        statement_type=statement_type,
        min_payment=pdf_meta.get('min_payment'),
        total_payment=pdf_meta.get('total_payment'),
        fecha_corte=pdf_meta.get('fecha_corte'),
        fecha_limite_pago=pdf_meta.get('fecha_limite_pago'),
        cupo_total=pdf_meta.get('cupo_total'),
        cupo_disponible=pdf_meta.get('cupo_disponible'),
        cupo_disponible_verificado=int(pdf_meta.get('cupo_disponible') is not None),
        consumos_periodo=consumos_periodo,
        saldo_anterior=pdf_meta.get('saldo_anterior'),
        nuevo_saldo=pdf_meta.get('nuevo_saldo'),
        saldo_bolsillo=pdf_meta.get('saldo_bolsillo'),
    )
    db.add(db_month)
    db.flush()

    for m_data in movements_data:
        mv = Movement(
            month_id=db_month.id,
            date=m_data['date'],
            description=m_data['description'],
            amount=m_data['amount'],
            bank_reference=m_data.get('bank_reference'),
            type=m_data['type'],
            cuota_mes=m_data.get('cuota_mes', 0.0),
            valor_pendiente=m_data.get('valor_pendiente', 0.0),
            num_cuotas_actual=m_data.get('num_cuotas_actual'),
            num_cuotas_total=m_data.get('num_cuotas_total'),
            aplica_este_extracto=1 if m_data.get('aplica_este_extracto', True) else 0,
            es_pago_tarjeta=1 if m_data.get('es_pago_tarjeta', False) else 0,
            es_diferido_anterior=1 if m_data.get('es_diferido_anterior', False) else 0,
        )
        db.add(mv)

    db.commit()
    db.refresh(db_month)

    auto_categorize_movements(db, db_month.id, db_month.statement_type)

    preview_mvs = db.query(Movement).filter(Movement.month_id == db_month.id).limit(10).all()

    return UploadResponse(
        month_id=db_month.id,
        year=db_month.year,
        month=db_month.month,
        movements_count=len(movements_data),
        preview=[MovementSchema.model_validate(m) for m in preview_mvs]
    )


@router.get('/reconciliation')
def get_reconciliation(db: Session = Depends(get_db)):
    """Inspect stored statements without changing any movements."""
    months = db.query(Month).order_by(Month.year.desc(), Month.month.desc(), Month.id.desc()).all()
    return [
        reconcile_statement(month, db.query(Movement).filter(Movement.month_id == month.id).all())
        for month in months
    ]


@router.get('/months', response_model=list[MonthWithStats])
def get_months(db: Session = Depends(get_db)):
    months = db.query(Month).order_by(Month.year.desc(), Month.month.desc()).all()
    result = []
    for m in months:
        movements = db.query(Movement).filter(Movement.month_id == m.id).all()
        # Exclude internal bolsillo/pocket movements from totals for savings accounts.
        # Including them would double-count the same money (Bolsillo is part of the same
        # account balance, not a separate source of income or expense).
        if m.statement_type != 'tarjeta_credito':
            movements = [
                mv for mv in movements
                if not any(kw in mv.description.lower() for kw in INTERNAL_MOVEMENT_KEYWORDS)
            ]
        total_income = sum(mv.amount for mv in movements if mv.type == 'Ingreso')
        total_expenses = sum(mv.amount for mv in movements if mv.type == 'Egreso')
        result.append(MonthWithStats(
            id=m.id,
            year=m.year,
            month=m.month,
            bank_name=m.bank_name,
            file_name=m.file_name,
            statement_type=m.statement_type or 'cuenta_ahorro',
            uploaded_at=m.uploaded_at,
            total_income=total_income,
            total_expenses=total_expenses,
            movements_count=len(movements),
            min_payment=m.min_payment,
            total_payment=m.total_payment,
            fecha_corte=m.fecha_corte,
            fecha_limite_pago=m.fecha_limite_pago,
            cupo_total=m.cupo_total,
            cupo_disponible=m.cupo_disponible,
            consumos_periodo=m.consumos_periodo or 0.0,
            saldo_anterior=m.saldo_anterior,
            nuevo_saldo=m.nuevo_saldo,
            saldo_bolsillo=m.saldo_bolsillo,
        ))
    return result


def _is_fixed_charge(description: str) -> bool:
    """Return True for bank-fee lines that always apply to the current statement
    even though they carry cuota_mes == 0 in the table."""
    desc_upper = description.upper()
    return any(kw in desc_upper for kw in FIXED_CHARGE_KEYWORDS)


def _date_sort_key(date_str: str) -> tuple:
    """Return (year, month, day) tuple for DD/MM/YYYY so dates can be sorted."""
    parts = date_str.split('/')
    if len(parts) == 3:
        try:
            return (int(parts[2]), int(parts[1]), int(parts[0]))
        except ValueError:
            pass
    return (0, 0, 0)


@router.get('/months/{month_id}/credit-summary', response_model=CreditSummary)
def get_credit_summary(month_id: int, db: Session = Depends(get_db)):
    """Return a detailed credit card summary for a given statement month.

    Implements the following rules extracted from real Falabella statements:

    Rule 1 â€“ aplica_este_extracto:
        cuota_mes > 0  â†’  applies to this statement
        COBRO SEGURO VIDA DEUDOR / COBRO CUOTA MANEJO â†’ always apply (no cuota_mes in table)
        Everything else with cuota_mes == 0 â†’ deferred from a previous period

    Rule 2 â€“ Consumos por mes:
        Group by the movement's calendar month.
        total_consumos = SUM(amount) excluding payments
        total_cuota    = SUM(cuota_mes)
        aplica_extracto = total_cuota > 0 OR any fixed charge in that month

    Rule 3 â€“ Totals:
        total_consumos_nuevos = SUM(cuota_mes where cuota_mes > 0)
                               + SUM(amount for fixed-charge lines)
        total_diferidos       = SUM(amount where cuota_mes == 0 AND NOT payment AND NOT fixed_charge)

    Rule 4 â€“ Multiple payments:
        All es_pago_tarjeta movements are collected; pago_realizado holds the
        aggregate (total amount + first/last date); pagos_realizados lists each.
    """
    month = db.query(Month).filter(Month.id == month_id).first()
    if not month:
        raise HTTPException(404, 'Month not found')

    movements = db.query(Movement).filter(Movement.month_id == month_id).all()

    # â”€â”€ Collect all payment movements (Rule 4) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    pagos = []
    for mv in movements:
        if mv.es_pago_tarjeta:
            pagos.append({'amount': mv.amount, 'date': mv.date})

    pagos.sort(key=lambda p: _date_sort_key(p['date']))

    pago_realizado = None
    if pagos:
        total_pagado = sum(p['amount'] for p in pagos)
        if len(pagos) == 1:
            pago_realizado = {'amount': total_pagado, 'date': pagos[0]['date'], 'count': 1}
        else:
            pago_realizado = {
                'amount': total_pagado,
                'date': pagos[0]['date'],
                'date_end': pagos[-1]['date'],
                'count': len(pagos),
            }

    # â”€â”€ Monthly grouping (Rules 1, 2, 3) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    monthly: dict = defaultdict(lambda: {
        'total_consumos': 0.0,
        'total_cuota': 0.0,
        'has_fixed_charge': False,
        'count': 0,
    })
    statement_ym = f'{month.year:04d}-{month.month:02d}'
    total_consumos_nuevos = 0.0
    total_diferidos = 0.0

    for mv in movements:
        if mv.es_pago_tarjeta:
            continue
        if mv.type != 'Egreso':
            continue

        is_fixed = _is_fixed_charge(mv.description)
        cuota = mv.cuota_mes or 0.0

        ym = _date_to_ym(mv.date)
        is_prior_calendar_month = ym < statement_ym
        monthly[ym]['total_consumos'] += mv.amount
        monthly[ym]['total_cuota'] += cuota
        monthly[ym]['count'] += 1

        if is_fixed:
            monthly[ym]['has_fixed_charge'] = True
            total_consumos_nuevos += mv.amount    # fixed charge â†’ full amount applies
        elif cuota > 0:
            total_consumos_nuevos += cuota         # normal instalment/purchase
        elif is_prior_calendar_month:
            total_diferidos += mv.amount           # deferred from prior period

    consumos_por_mes = [
        CreditSummaryMonth(
            mes=_ym_to_label(ym),
            total_consumos=data['total_consumos'],
            total_cuota=data['total_cuota'],
            aplica_extracto=data['total_cuota'] > 0 or data['has_fixed_charge'],
            movimientos_count=data['count'],
        )
        for ym, data in sorted(monthly.items())
    ]

    return CreditSummary(
        pago_realizado=pago_realizado,
        pagos_realizados=pagos,
        pago_minimo=month.min_payment or 0.0,
        pago_total=month.total_payment or 0.0,
        fecha_limite=month.fecha_limite_pago,
        cupo_total=month.cupo_total,
        cupo_disponible=month.cupo_disponible,
        consumos_por_mes=consumos_por_mes,
        total_consumos_nuevos=total_consumos_nuevos,
        total_diferidos=total_diferidos,
    )


@router.delete('/months/{month_id}')
def delete_month(month_id: int, db: Session = Depends(get_db)):
    month = db.query(Month).filter(Month.id == month_id).first()
    if not month:
        raise HTTPException(404, 'Month not found')
    db.delete(month)
    db.commit()
    return {'ok': True}
