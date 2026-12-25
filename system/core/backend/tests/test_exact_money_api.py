"""Exact money past the database (sf5 follow-up 2 to E1-01).

The order totals are numeric(14,2) since E1-01, but the ERP's website orders (/site/orders, a
customer's orders) and the Studio's «اللي وصلك» (/site/simple/today) sent them as JSON numbers:
265.0, and 265.5 for 265.50. Each amount now leaves as its exact decimal text with two places
("265.00"), the way delivery zones' fees already do, and screens write it with the shop's rule.
The Wirya trial's orders are 265.00 and 315.00."""

import os
import sys
import unittest
import uuid
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.encoders import jsonable_encoder

from app.models.registry import load_all_models

load_all_models()

from app.platform.settings.countries import money
from app.platform.site import orders
from app.platform.site.simple import today


def wirya_order(**over):
    o = SimpleNamespace(
        id=uuid.uuid4(), order_number="ORD-202612-4383", customer_name="اختبار ميزان",
        customer_phone="01000000000", customer_email=None, delivery_type="delivery",
        delivery_address="Test address, Suez", table_number=None, notes=None,
        zone_id=None, zone_name="داخل السويس", zone_name_en=None,
        subtotal=Decimal("265.00"), delivery_fee=Decimal("50.00"), discount_amount=Decimal("0.00"),
        coupon_code=None, total_amount=Decimal("315.00"), status="completed", payment_method="cod",
        payment_status="paid", created_at=None,
        items=[SimpleNamespace(product_id=None, product_name="ماوس لوجيتك B100 سلك", product_name_en=None,
                               unit_price=Decimal("132.50"), quantity=Decimal("2"),
                               total_price=Decimal("265.00"), notes=None)],
    )
    for k, v in over.items():
        setattr(o, k, v)
    return o


class ExactTextTests(unittest.TestCase):
    def test_an_amount_is_its_decimal_text_with_two_places(self):
        self.assertEqual(money.exact(Decimal("265.00")), "265.00")
        self.assertEqual(money.exact(Decimal("265")), "265.00")
        self.assertEqual(money.exact("265.5"), "265.50")
        self.assertEqual(money.exact(Decimal("0.05")), "0.05")
        self.assertEqual(money.exact(0), "0.00")
        self.assertEqual(money.exact(Decimal("12345678901234.25")), "12345678901234.25")

    def test_no_amount_stays_none(self):
        self.assertIsNone(money.exact(None))

    def test_it_never_rounds(self):
        for bad in ("1.005", "abc", Decimal("NaN"), Decimal("Infinity")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                money.exact(bad)
        self.assertEqual(money.exact(Decimal("265.000")), "265.00")


class WebsiteOrdersTests(unittest.TestCase):
    def test_an_order_and_its_lines_send_exact_amounts(self):
        sent = jsonable_encoder(orders._order(wirya_order()))
        self.assertEqual((sent["subtotal"], sent["delivery_fee"], sent["discount_amount"], sent["total_amount"]),
                         ("265.00", "50.00", "0.00", "315.00"))
        self.assertEqual((sent["items"][0]["unit_price"], sent["items"][0]["total_price"]), ("132.50", "265.00"))

    def test_piastres_are_kept(self):
        sent = jsonable_encoder(orders._order(wirya_order(total_amount=Decimal("315.50"))))
        self.assertEqual(sent["total_amount"], "315.50")


def card(order):
    # The website order stages as a workspace that changed none of them runs them (E1-05).
    from app.framework.stages import declared

    stages = [{**s, "hidden": False} for s in declared("website_order", None)]
    return jsonable_encoder(today._order(order, None, stages, today.stage_names(stages)))


class StudioTodayTests(unittest.TestCase):
    def test_an_order_card_sends_exact_amounts(self):
        sent = card(wirya_order())
        self.assertEqual((sent["amount"], sent["subtotal"], sent["fee"]), ("315.00", "265.00", "50.00"))

    def test_piastres_are_kept_on_the_card_too(self):
        sent = card(wirya_order(total_amount=Decimal("265.50"), delivery_fee=Decimal("0.00")))
        self.assertEqual((sent["amount"], sent["fee"]), ("265.50", "0.00"))


if __name__ == "__main__":
    unittest.main()
