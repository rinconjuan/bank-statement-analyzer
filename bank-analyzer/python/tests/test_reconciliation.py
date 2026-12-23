import unittest
from types import SimpleNamespace

from core.reconciliation import reconcile_statement


class ReconciliationTests(unittest.TestCase):
    def statement(self, **kwargs):
        return SimpleNamespace(**dict(id=1, year=2026, month=8, bank_name='davivienda',
                                      file_name='test.pdf', statement_type='cuenta_ahorro',
                                      saldo_anterior=100000, nuevo_saldo=24100, total_payment=None) | kwargs)

    def movement(self, id, ref=None):
        return SimpleNamespace(id=id, date='10/08/2026', description='Compra',
                               amount=75900, type='Egreso', bank_reference=ref)

    def test_difference_and_repeated_distinct_references(self):
        a = self.movement(1, '0649')
        b = self.movement(2, '3967')
        result = reconcile_statement(self.statement(), [a])
        self.assertEqual(result['status'], 'verified')
        result = reconcile_statement(self.statement(nuevo_saldo=-51800), [a, b])
        self.assertEqual(result['status'], 'verified')
        self.assertEqual(len(result['candidates']), 2)
        result = reconcile_statement(self.statement(nuevo_saldo=-51800), [a, self.movement(2)])
        self.assertEqual(result['status'], 'review')
        result = reconcile_statement(self.statement(nuevo_saldo=-51800), [a])
        self.assertEqual(result['difference'], 75900)
        self.assertEqual(result['status'], 'difference')

    def test_credit_and_missing_balances_are_not_verified(self):
        result = reconcile_statement(self.statement(statement_type='tarjeta_credito', total_payment=100), [])
        self.assertEqual(result['status'], 'review')
        self.assertIsNone(result['difference'])
        result = reconcile_statement(self.statement(saldo_anterior=None), [self.movement(1)])
        self.assertEqual(result['status'], 'review')
