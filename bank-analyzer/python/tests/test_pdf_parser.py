import unittest
from unittest.mock import patch

from core import pdf_parser


class _FakePage:
    def extract_words(self, **kwargs):
        return []

    def __init__(self, text: str):
        self._text = text

    def extract_text(self):
        return self._text

    def extract_tables(self):
        return []


class _FakePDF:
    def __init__(self, text: str):
        self.pages = [_FakePage(text)]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


class TestPDFParser(unittest.TestCase):
    @patch('core.pdf_parser._parse_davivienda')
    @patch('core.pdf_parser._extract_davivienda_credit_metadata')
    @patch('core.pdf_parser._parse_davivienda_credit')
    @patch('core.pdf_parser.pdfplumber.open')
    def test_davivienda_uses_credit_parser_when_statement_type_is_credit(
        self,
        mock_open,
        mock_parse_credit,
        mock_extract_credit_meta,
        mock_parse_savings,
    ):
        mock_open.return_value = _FakePDF('BANCO DAVIVIENDA\nextracto de tarjeta')
        mock_parse_credit.return_value = [{'date': '01/01/2026', 'description': 'X', 'amount': 1.0, 'type': 'Egreso'}]
        mock_extract_credit_meta.return_value = {'min_payment': 10.0, 'total_payment': 100.0}
        mock_parse_savings.return_value = ([], {'saldo_anterior': 0.0})

        movements, bank, metadata = pdf_parser.parse_pdf(
            'dummy.pdf',
            statement_type='tarjeta_credito',
        )

        self.assertEqual(bank, 'davivienda')
        self.assertEqual(len(movements), 1)
        self.assertEqual(metadata.get('min_payment'), 10.0)
        mock_parse_credit.assert_called_once()
        mock_parse_savings.assert_not_called()

    @patch('core.pdf_parser._parse_davivienda')
    @patch('core.pdf_parser._extract_davivienda_credit_metadata')
    @patch('core.pdf_parser._parse_davivienda_credit')
    @patch('core.pdf_parser.pdfplumber.open')
    def test_davivienda_prefers_credit_parser_when_content_is_a_credit_statement(
        self,
        mock_open,
        mock_parse_credit,
        mock_extract_credit_meta,
        mock_parse_savings,
    ):
        # The PDF clearly represents a credit-card extract. The content should
        # take precedence over a mistaken savings selection, otherwise the
        # statement is silently discarded as having 0 movements.
        mock_open.return_value = _FakePDF('BANCO DAVIVIENDA\nCupo disponible\nPago minimo')
        mock_parse_credit.return_value = [{'date': '01/01/2026', 'description': 'Compra', 'amount': 3.0, 'type': 'Egreso'}]
        mock_extract_credit_meta.return_value = {'min_payment': 10.0}
        mock_parse_savings.return_value = ([], {'saldo_anterior': 0.0})

        movements, bank, metadata = pdf_parser.parse_pdf(
            'dummy.pdf',
            statement_type='cuenta_ahorro',
        )

        self.assertEqual(bank, 'davivienda')
        self.assertEqual(len(movements), 1)
        self.assertEqual(metadata.get('min_payment'), 10.0)
        mock_parse_credit.assert_called_once()
        mock_parse_savings.assert_not_called()

    @patch('core.pdf_parser._parse_davivienda')
    @patch('core.pdf_parser._extract_davivienda_credit_metadata')
    @patch('core.pdf_parser._parse_davivienda_credit')
    @patch('core.pdf_parser.pdfplumber.open')
    def test_davivienda_auto_detect_still_works_without_statement_type(
        self,
        mock_open,
        mock_parse_credit,
        mock_extract_credit_meta,
        mock_parse_savings,
    ):
        mock_open.return_value = _FakePDF('BANCO DAVIVIENDA\nCupo disponible\nPago minimo')
        mock_parse_credit.return_value = [{'date': '01/01/2026', 'description': 'Compra', 'amount': 3.0, 'type': 'Egreso'}]
        mock_extract_credit_meta.return_value = {'total_payment': 200.0}
        mock_parse_savings.return_value = ([], {'saldo_anterior': 0.0})

        movements, bank, metadata = pdf_parser.parse_pdf('dummy.pdf')

        self.assertEqual(bank, 'davivienda')
        self.assertEqual(len(movements), 1)
        self.assertEqual(metadata.get('total_payment'), 200.0)
        mock_parse_credit.assert_called_once()
        mock_parse_savings.assert_not_called()

    def test_detect_bank_prefers_davivienda_when_bancolombia_appears_in_merchant_names(self):
        text = '''
        H.01 CUENTA DE AHORROS
        INFORME DEL MES:JUNIO/2026
        BancoDavivienda S.A.
        CompraBANCOLOMBIA Compras y Pagos PSE
        PagoTarj.CreditoN4471 AppDavivienda
        '''

        self.assertEqual(pdf_parser.detect_bank(text), 'davivienda')


if __name__ == '__main__':
    unittest.main()
