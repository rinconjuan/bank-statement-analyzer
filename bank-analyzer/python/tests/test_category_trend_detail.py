import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from api.routes.movements import category_trend_detail
from models.database import Base, Category, Month, Movement


class CategoryTrendDetailTests(unittest.TestCase):
    def test_returns_only_selected_expenses_by_statement_month(self):
        engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            category = Category(name='Compras', keywords='[]')
            month = Month(year=2026, month=11, file_name='test.pdf', statement_type='tarjeta_credito')
            db.add_all([category, month])
            db.flush()
            db.add_all([
                Movement(month_id=month.id, category_id=category.id, date='31/10/2026',
                         description='Compra', amount=100, cuota_mes=25, type='Egreso'),
                Movement(month_id=month.id, category_id=category.id, date='01/11/2026',
                         description='Ingreso', amount=50, type='Ingreso'),
                Movement(month_id=month.id, date='02/11/2026', description='Otro', amount=20, type='Egreso'),
            ])
            db.commit()
            rows = category_trend_detail(category.id, db)
            self.assertEqual(len(rows), 1)
            self.assertEqual((rows[0]['month'], rows[0]['amount'], rows[0]['cuota_mes']), ('2026-11', 100, 25))
            self.assertEqual(category_trend_detail(None, db)[0]['description'], 'Otro')
        engine.dispose()
