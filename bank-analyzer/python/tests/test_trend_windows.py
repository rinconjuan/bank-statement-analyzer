import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from models.database import Base, Category, Month, Movement
from api.routes.movements import get_trends


class TrendWindowTests(unittest.TestCase):
    def test_four_complete_months_and_explicit_partial(self):
        engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            category = Category(name='Transporte')
            new = Category(name='Cine')
            db.add_all([category, new])
            db.flush()
            for month in range(1, 6):
                savings = Month(year=2026, month=month, file_name='ah', statement_type='cuenta_ahorro')
                db.add(savings)
                db.flush()
                if month < 5:
                    db.add(Month(year=2026, month=month, file_name='tc', statement_type='tarjeta_credito'))
                db.add(Movement(month_id=savings.id, category_id=category.id, date=f'01/{month:02d}/2026',
                                description='Viaje', amount=month * 100, type='Egreso'))
                if month == 4:
                    db.add(Movement(month_id=savings.id, category_id=new.id, date='02/04/2026',
                                    description='Cine', amount=50, type='Egreso'))
            db.flush()
            report = get_trends(db)
            self.assertEqual(report.comparison_months, ['2026-01', '2026-02', '2026-03', '2026-04'])
            self.assertIn('2026-05', report.partial_months)
            transport = next(c for c in report.category_trends if c.category_name == 'Transporte')
            self.assertEqual((transport.trend, transport.change_amount, transport.change_pct), ('up', 300, 300))
            self.assertEqual(next(c for c in report.category_trends if c.category_name == 'Cine').trend, 'new')
            self.assertEqual(get_trends(db, '2026-05').comparison_months[-1], '2026-05')
        engine.dispose()
