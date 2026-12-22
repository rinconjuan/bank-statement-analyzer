import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from api.routes.movements import update_movement
from core.categorizer import categorize_movement
from models.database import Base, Category, Month, Movement, UserCategoryRule
from models.schemas import MovementUpdate


class MovementMatchingTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.old = Category(name='Otros', keywords='[]')
        self.new = Category(name='Salud', keywords='[]')
        self.db.add_all([self.old, self.new])
        self.db.flush()
        self.db.add_all([Month(year=2026, month=1, file_name='a.pdf'),
                         Month(year=2026, month=2, file_name='b.pdf')])
        self.db.flush()
        months = self.db.query(Month).order_by(Month.id).all()
        self.db.add_all([
            Movement(month_id=months[0].id, date='01/01/2026', description='Farmacia Central', amount=10, type='Egreso', category_id=self.old.id),
            Movement(month_id=months[1].id, date='01/02/2026', description='  FARMACIA  CENTRAL ', amount=20, type='Egreso', category_id=self.old.id),
            Movement(month_id=months[1].id, date='02/02/2026', description='Farmacia Central Norte', amount=30, type='Egreso', category_id=self.old.id),
        ])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_apply_matching_across_months_only_exact_normalized_names(self):
        rows = self.db.query(Movement).order_by(Movement.id).all()
        update_movement(rows[0].id, MovementUpdate(category_id=self.new.id, apply_to_matching=True), self.db)
        self.assertEqual([r.category_id for r in rows], [self.new.id, self.new.id, self.old.id])
        rules = self.db.query(UserCategoryRule).all()
        self.assertEqual(categorize_movement('farmacia central', [self.old, self.new], rules), self.new.id)

    def test_single_edit_and_clear_category(self):
        rows = self.db.query(Movement).order_by(Movement.id).all()
        update_movement(rows[0].id, MovementUpdate(category_id=self.new.id), self.db)
        self.assertEqual(rows[1].category_id, self.old.id)
        update_movement(rows[0].id, MovementUpdate(category_id=None), self.db)
        self.assertIsNone(rows[0].category_id)
