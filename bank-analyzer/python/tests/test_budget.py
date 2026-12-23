import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from pydantic import ValidationError

from api.routes.budget import BudgetInput, get_budget, save_budget
from models.database import Base, Category, Month, Movement


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.category = Category(name='Transporte')
        self.db.add(self.category)
        self.db.flush()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_periods_limits_and_spending(self):
        month = Month(year=2026, month=12, file_name='tc', statement_type='tarjeta_credito')
        self.db.add(month)
        self.db.flush()
        self.db.add(Movement(month_id=month.id, category_id=self.category.id, date='15/11/2026',
                             description='Uber', amount=100, type='Egreso', cuota_mes=50))
        self.db.flush()
        b = save_budget('2026-11', BudgetInput(salary=1000, card_limit=100, limits={self.category.id: 80}), self.db)
        self.assertEqual(b['spent'][self.category.id], 100)
        self.assertEqual(b['limits'][self.category.id], 80)
        self.assertEqual(b['card_limit'], 100)
        self.assertIsNone(get_budget('2026-12', self.db)['salary'])
        self.assertEqual(get_budget('2026-12', self.db)['spent'], {})
        save_budget('2026-11', BudgetInput(salary=1200, limits={}), self.db)
        self.assertEqual(get_budget('2026-11', self.db)['limits'], {})

    def test_rejects_invalid_values_and_unknown_categories(self):
        with self.assertRaises(ValidationError):
            BudgetInput(limits={self.category.id: -1})
        with self.assertRaises(ValidationError):
            BudgetInput(salary=float('nan'))
        with self.assertRaises(HTTPException):
            save_budget('2026-13', BudgetInput(), self.db)
        with self.assertRaises(HTTPException):
            save_budget('2026-11', BudgetInput(limits={999: 10}), self.db)
        with self.assertRaises(HTTPException):
            save_budget('2026-11', BudgetInput(card_limit=50, limits={self.category.id: 80}), self.db)
        salary = Category(name='Salario')
        payment = Category(name='Pago/Abono Tarjeta')
        self.db.add_all([salary, payment])
        self.db.flush()
        for category in [salary, payment]:
            with self.assertRaises(HTTPException):
                save_budget('2026-11', BudgetInput(card_limit=100, limits={category.id: 10}), self.db)
