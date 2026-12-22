import unittest
from core.pdf_parser import detect_bank, parse_amount
from core.statement_validation import validate_statement


class ParsingRegressionTests(unittest.TestCase):
    def test_bank_name_beats_product_label(self):
        self.assertEqual(detect_bank('Banco BBVA\nCuenta de ahorros'), 'bbva')

    def test_thousands_and_decimal_separators(self):
        for raw, expected in [('1.234', 1234), ('1.234.567', 1234567),
                              ('1.234,56', 1234.56), ('1,234.56', 1234.56)]:
            self.assertEqual(parse_amount(raw), expected)

    def test_reconciliation_and_duplicates(self):
        movement = {'date': '01/02/2025', 'description': 'Compra', 'amount': 10, 'type': 'Egreso'}
        self.assertEqual(validate_statement([movement], {'saldo_anterior': 100, 'nuevo_saldo': 90}), [])
        self.assertEqual(len(validate_statement([movement, movement], {'saldo_anterior': 100, 'nuevo_saldo': 90})), 2)

    def test_invalid_date(self):
        self.assertTrue(validate_statement([{'date': '31/02/2025', 'description': 'X',
                                             'amount': 1, 'type': 'Egreso'}], {}))


class CompactHeaderTests(unittest.TestCase):
    def test_davivienda_card_compact_labels(self):
        from core.pdf_parser import _is_davivienda_credit_card
        header = 'Davivienda\nCupoDisponible PagoMinimo CupoTotal'
        self.assertEqual(detect_bank(header), 'davivienda')
        self.assertTrue(_is_davivienda_credit_card(header))

    def test_accented_labels(self):
        from core.pdf_parser import _is_davivienda_credit_card
        self.assertTrue(_is_davivienda_credit_card('Cupo disponible Pago m\u00ednimo'))


class DuplicateIndexTests(unittest.TestCase):
    def test_marks_all_occurrences(self):
        from core.statement_validation import duplicate_indices
        row = dict(date='01/01/2026', description='Compra', amount=10, type='Egreso')
        self.assertEqual(duplicate_indices([row, dict(row), dict(row, amount=20)]), {0, 1})
