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
