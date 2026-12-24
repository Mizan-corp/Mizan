"""The shop's one availability rule (storefront.stock.availability), sf2 trial.

Every product printed «متوفر» and InStock at stock 0 because a product whose stock was never
recorded counted as in stock. Now:
- stock counted above zero: in stock;
- not counted, or counted at zero or below on a product allowed to backorder: available to order;
- otherwise: out of stock.
What the label says and what the cart and checkout accept agree for every case: a product that
shows an add button is never refused one unit, and one without it always is.
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.activities.general.modules.inventory.storefront import stock  # noqa: E402


class Rule(unittest.TestCase):
    def test_the_table(self):
        cases = [((5, False), stock.IN_STOCK), ((1, True), stock.IN_STOCK),
                 ((None, False), stock.ON_ORDER), ((None, True), stock.ON_ORDER),
                 ((0, True), stock.ON_ORDER), ((-1, True), stock.ON_ORDER),
                 ((0, False), stock.OUT_OF_STOCK), ((-1, False), stock.OUT_OF_STOCK)]
        for args, want in cases:
            with self.subTest(args=args):
                self.assertEqual(stock.availability(*args), want)

    def test_the_label_and_the_checkout_agree(self):
        for available in (None, -2, -1, 0, 1, 3):
            for backorder in (False, True, None):
                with self.subTest(available=available, backorder=backorder):
                    shown = stock.availability(available, backorder) != stock.OUT_OF_STOCK
                    self.assertEqual(shown, not stock.exceeds_available(available, 1, backorder))


if __name__ == '__main__':
    unittest.main()
