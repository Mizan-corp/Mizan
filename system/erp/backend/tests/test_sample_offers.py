"""The sample products of every activity: one marked «عرض خاص» costs less than the same item without it."""
import asyncio
import random
import uuid
from types import SimpleNamespace

import pytest

import main  # noqa: F401  (loads every model)
from app.activities.general.modules.inventory import seed
from app.catalog import activities
from app.framework.demo import catalog_for

OFFER = " (عرض خاص)"


class Db:
    def add_all(self, rows):
        pass


def _samples(activity: str, size: int) -> list:
    ctx = SimpleNamespace(rng=random.Random(size), catalog=catalog_for(activity), n_products=size, new_id=uuid.uuid4)
    asyncio.run(seed.seed_catalog(Db(), ctx))
    return ctx.products


@pytest.mark.parametrize("activity", sorted(activities()))
def test_an_offer_is_the_cheapest_of_its_item(activity):
    listed = dict(i for _, items in catalog_for(activity) for i in items if not isinstance(i, str))
    wrong, offers = [], 0
    for size in (12, 25, 40, 60, 150):
        products = _samples(activity, size)
        for p in products:
            assert 0 < p.cost_price < p.wholesale_price < p.retail_price, p.name
            if not p.name.endswith(OFFER):
                continue
            offers += 1
            item = p.name.removesuffix(OFFER)
            others = [o.retail_price for o in products if not o.name.endswith(OFFER) and o.name.split(" — ")[0] == item]
            wrong += [f"{p.name}: {p.retail_price} against {o}" for o in others + ([listed[item]] if item in listed else []) if p.retail_price >= o]
    assert offers and not wrong, "\n".join(sorted(set(wrong)))
