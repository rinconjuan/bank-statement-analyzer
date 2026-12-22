import unittest
from core.davivienda_credit import reconcile_descriptions


class DescriptionTests(unittest.TestCase):
    def test_unique_date_amount_repairs_merged_cell(self):
        rows = [dict(date='29/11/2026', amount=53900, type='Egreso', description='MERGED NEXT ROW')]
        text = [dict(date='29/11/2026', amount=53900, type='Egreso', description='INVERSIONES MG LOGISTICS SAS')]
        self.assertEqual(reconcile_descriptions(rows, text)[0]['description'], text[0]['description'])

    def test_ambiguous_matches_are_preserved(self):
        rows = [dict(date='01/01/2026', amount=10, type='Egreso', description='Original')]
        text = [dict(rows[0], description='A'), dict(rows[0], description='B')]
        self.assertEqual(reconcile_descriptions(rows, text)[0]['description'], 'Original')
