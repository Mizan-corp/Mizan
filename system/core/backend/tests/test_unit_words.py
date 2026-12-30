"""What a branch can sell of a product and what it can't, in the product's own unit. The screens' words are held to the
same cases (system/erp/frontend/src/lib/__tests__/unitWords.test.ts)."""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.framework.units import stock_words

CASES = json.loads((Path(__file__).parent / "unit_words.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("left, unit, expired, held, said", CASES)
def test_the_stock_is_said_in_the_products_own_unit(left, unit, expired, held, said):
    assert stock_words(Decimal(left), unit, {"expired": Decimal(expired), "held": Decimal(held)}) == said


@pytest.mark.parametrize("left, unit, n, said", [  # as in unitWords.test.ts
    ("2", "علبة", "10", "المتاح علبتين، و10 علب محتاجة رقم تشغيلة وتاريخ صلاحية"),
    ("0", "شريط", "1", "مفيش منه حاجة تتباع في الفرع ده: الشريط محتاج رقم تشغيلة وتاريخ صلاحية")])
def test_a_controlled_medicine_that_waits_for_its_batch_and_date(left, unit, n, said):
    assert stock_words(Decimal(left), unit, {"expired": Decimal(0), "held": Decimal(0), "needs_date": Decimal(n)}) == said
