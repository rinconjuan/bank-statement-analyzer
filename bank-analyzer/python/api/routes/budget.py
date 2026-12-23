import re
from math import isfinite
from pydantic import BaseModel, Field, field_validator
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from models.database import get_db, MonthlyBudget, BudgetLimit, Category, Month, Movement
from core.financial_movements import purchase_month, spending_purchases
from core.budget_categories import is_budget_category

router = APIRouter()


class BudgetInput(BaseModel):
    salary: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    card_limit: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    limits: dict[int, float] = Field(default_factory=dict)

    @field_validator('limits')
    @classmethod
    def validate_limits(cls, limits):
        if any(not isfinite(v) or v < 0 for v in limits.values()):
            raise ValueError('Los límites deben ser números positivos o cero')
        return limits


def check_period(period: str):
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', period):
        raise HTTPException(422, 'Periodo inválido')


@router.get('/{period}')
def get_budget(period: str, db: Session = Depends(get_db)):
    check_period(period)
    budget = db.get(MonthlyBudget, period)
    limits = db.query(BudgetLimit).filter(BudgetLimit.period == period).all()
    spent = {}
    rows = db.query(Movement, Month).join(Month, Movement.month_id == Month.id).all()
    for movement, _ in spending_purchases(rows):
        if purchase_month(movement) == period:
            key = movement.category_id if movement.category_id is not None else -1
            spent[key] = round(spent.get(key, 0) + movement.amount, 2)
    eligible = {c.id for c in db.query(Category).all() if is_budget_category(c.name)}
    return {'period': period, 'salary': budget.salary if budget else None,
            'card_limit': budget.card_limit if budget else None,
            'limits': {row.category_id: row.amount for row in limits if row.category_id in eligible}, 'spent': spent}


@router.put('/{period}')
def save_budget(period: str, data: BudgetInput, db: Session = Depends(get_db)):
    check_period(period)
    ids = {row.id for row in db.query(Category).filter(Category.id.in_(list(data.limits))).all()
           if is_budget_category(row.name)}
    if ids != set(data.limits):
        raise HTTPException(422, 'Hay categorías inexistentes o que no admiten presupuesto')
    allocated = round(sum(data.limits.values()), 2)
    if allocated > 0 and data.card_limit is None:
        raise HTTPException(422, 'Define el límite de tarjeta antes de asignar categorías')
    if data.card_limit is not None and allocated > data.card_limit:
        raise HTTPException(422, 'La suma de categorías supera el límite de tarjeta')
    budget = db.get(MonthlyBudget, period)
    if budget is None:
        budget = MonthlyBudget(period=period)
        db.add(budget)
    budget.salary = data.salary
    budget.card_limit = data.card_limit
    db.query(BudgetLimit).filter(BudgetLimit.period == period).delete(synchronize_session=False)
    db.add_all([BudgetLimit(period=period, category_id=k, amount=v) for k, v in data.limits.items()])
    db.commit()
    return get_budget(period, db)
