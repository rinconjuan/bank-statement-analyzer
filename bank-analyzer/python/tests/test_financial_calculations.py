import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from api.routes.summary import get_monthly_summary
from api.routes.movements import get_trends, category_trend_detail
from core.statement_validation import duplicate_indices, validate_statement
from models.database import Base, Category, Month, Movement


class FinancialCalculationsTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_cash_flow_uses_savings_payment_and_reconciles(self):
        savings = Month(year=2026, month=11, file_name='ah.pdf', statement_type='cuenta_ahorro',
                        saldo_anterior=11288822.11, nuevo_saldo=15459574.81)
        credit = Month(year=2026, month=11, file_name='tc.pdf', statement_type='tarjeta_credito')
        self.db.add_all([savings, credit])
        self.db.flush()
        self.db.add_all([
            Movement(month_id=savings.id, date='01/11/2026', description='Ingreso', amount=9405470.70, type='Ingreso'),
            Movement(month_id=savings.id, date='25/11/2026', description='Pago Tarj. Credito', amount=3758720, type='Egreso'),
            Movement(month_id=savings.id, date='26/11/2026', description='Compras', amount=1475998, type='Egreso'),
            Movement(month_id=credit.id, date='23/10/2026', description='PAGO TARJETA', amount=3534774,
                     type='Ingreso', es_pago_tarjeta=1),
        ])
        self.db.flush()
        result = get_monthly_summary(2026, 11, self.db)
        self.assertAlmostEqual(result.balance.difference, 4170752.70)
        self.assertEqual(result.balance.card_payment, 3758720)
        self.assertTrue(result.balance.matches_statement)
        self.assertEqual(result.balance.reconciliation_difference, 0)

    def test_trends_use_purchase_date_and_preserve_same_statement_repeats(self):
        cat = Category(name='Transporte')
        a = Month(year=2026, month=11, file_name='a', statement_type='tarjeta_credito')
        b = Month(year=2026, month=12, file_name='b', statement_type='tarjeta_credito')
        self.db.add_all([cat, a, b])
        self.db.flush()
        for month, quota in [(a, 10), (a, 10), (b, 10)]:
            self.db.add(Movement(month_id=month.id, category_id=cat.id, date='15/11/2026',
                                 description='Compra', amount=100, type='Egreso',
                                 num_cuotas_total=3, cuota_mes=quota))
        self.db.flush()
        report = get_trends(self.db)
        self.assertEqual(report.category_trends[0].points[0].total, 200)
        self.assertEqual(len(category_trend_detail(cat.id, self.db)), 2)

    def test_distinct_references_are_visible_for_review(self):
        rows = [dict(date='10/08/2026', description='Compra', amount=75900, type='Egreso', bank_reference=ref)
                for ref in ('0649', '3967')]
        self.assertEqual(duplicate_indices(rows), {0, 1})
        self.assertTrue(any('referencias' in warning for warning in validate_statement(rows, {})))

    def test_missing_balance_is_not_reconciled(self):
        self.db.add(Month(year=2026, month=8, file_name='a', statement_type='cuenta_ahorro'))
        self.db.flush()
        self.assertIsNone(get_monthly_summary(2026, 8, self.db).balance.reconciliation_difference)
        self.assertFalse(get_monthly_summary(2026, 8, self.db).balance.matches_statement)

    def test_different_references_do_not_merge_across_statements(self):
        cat = Category(name='Compras')
        a = Month(year=2026, month=10, file_name='a', statement_type='tarjeta_credito')
        b = Month(year=2026, month=11, file_name='b', statement_type='tarjeta_credito')
        self.db.add_all([cat, a, b])
        self.db.flush()
        for month, ref in [(a, '001'), (b, '002')]:
            self.db.add(Movement(month_id=month.id, category_id=cat.id, date='15/10/2026',
                                 description='Compra', amount=100, type='Egreso',
                                 num_cuotas_total=3, cuota_mes=10, bank_reference=ref))
        self.db.flush()
        self.assertEqual(len(category_trend_detail(cat.id, self.db)), 2)
