import json
import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from models.database import Base, Category, Month, Movement, UserCategoryRule
from core.categorizer import category_reclassification_preview
from api.routes.categories import reclassify_category


class ReclassificationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.old = Category(name='Otros', keywords='[]')
        self.new = Category(name='Salud', keywords=json.dumps(['farmacia']))
        self.db.add_all([self.old, self.new])
        self.db.flush()
        month = Month(year=2026, month=1, file_name='test.pdf')
        self.db.add(month)
        self.db.flush()
        self.db.add_all([
            Movement(month_id=month.id, date='01/01/2026', description='Farmacia Central', amount=10, type='Egreso', category_id=self.old.id),
            Movement(month_id=month.id, date='02/01/2026', description='Farmacia Norte', amount=20, type='Egreso', category_id=self.old.id),
            UserCategoryRule(description_fragment='Farmacia Norte', category_id=self.old.id),
        ])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_preview_and_apply_preserve_manual_assignments(self):
        rows = category_reclassification_preview(self.db, self.new.id)
        self.assertEqual(len(rows), 2)
        self.assertEqual(sum(r['eligible'] for r in rows), 1)
        result = reclassify_category(self.new.id, apply=True, include_manual=False, db=self.db)
        self.assertEqual(result['applied'], 1)
        self.assertEqual(self.db.query(Movement).filter_by(category_id=self.old.id).count(), 1)

    def test_explicit_manual_override_updates_saved_rule(self):
        result = reclassify_category(self.new.id, apply=True, include_manual=True, db=self.db)
        self.assertEqual(result['applied'], 2)
        self.assertEqual(self.db.query(UserCategoryRule).one().category_id, self.new.id)
