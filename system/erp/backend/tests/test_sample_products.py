"""The sample products of every activity: one marked «عرض خاص» costs less than the same item without it, and
each is sold by a unit that fits it."""
import asyncio
import random
import re
import uuid
from types import SimpleNamespace

import pytest

import main  # noqa: F401  (loads every model)
from app.activities.general.modules.inventory import seed
from app.catalog import activities
from app.framework.demo import catalog_for, english_names

OFFER = " (عرض خاص)"


class Db:
    def add_all(self, rows):
        pass


def _samples(activity: str, size: int) -> list:
    ctx = SimpleNamespace(rng=random.Random(size), catalog=catalog_for(activity), names_en=english_names(activity), n_products=size, new_id=uuid.uuid4)
    asyncio.run(seed.seed_catalog(Db(), ctx))
    return ctx.products


@pytest.mark.parametrize("activity", sorted(activities()))
def test_an_offer_is_the_cheapest_of_its_item(activity):
    listed = {i[0]: i[1] for _, items in catalog_for(activity) for i in items if not isinstance(i, str) and i[1] is not None}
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


@pytest.mark.parametrize("activity", sorted(activities()))
def test_every_sample_has_an_english_name(activity):
    """An English site shows the samples' names in its menu, filters, cards and product pages."""
    names = english_names(activity)
    said = [n for category, items in catalog_for(activity) for n in (category, *(i if isinstance(i, str) else i[0] for i in items))]
    assert [n for n in said if not names.get(n)] == []
    assert [en for en in names.values() if re.search(r"[\u0600-\u06FF]", en)] == []
    assert all(p.name_en and len(p.name_en) <= 256 and not re.search(r"[\u0600-\u06FF]", p.name_en) for p in _samples(activity, 60))


# Every sample that isn't sold by the piece, by how its name begins. Anything else is one piece, or a box when it's a medicine.
MEASURED = {
    "متر": ("سلك نحاس", "كوابل مسلحة", "ماسورة", "درابزين"),
    "متر مربع": ("بورسلان", "سيراميك", "بلاط مقاوم", "ديكور حائط", "جرانيت", "رخام"),
    "كجم": ("طماطم (بالكيلو)", "خيار (بالكيلو)", "بطاطس (بالكيلو)", "موز (بالكيلو)", "جبنة رومي (بالكيلو)", "لحم بقري مفروم (بالكيلو)"),
}
BOXES = ("pharmacy", "healthcare")


@pytest.mark.parametrize("activity", sorted(activities()))
def test_a_sample_is_sold_by_a_unit_that_fits_it(activity):
    wrong = {}
    for p in _samples(activity, 150):
        fits = next((unit for unit, names in MEASURED.items() if p.name.startswith(names)), None)
        if p.unit != fits if fits else p.unit not in ("عدد", "علبة"):
            wrong[p.name] = p.unit
    assert not wrong


def test_a_medicine_is_sold_by_the_box():
    from app.activities.healthcare.seed import CATALOG as clinic
    from app.activities.pharmacy.seed import DRUGS

    assert {p.unit for p in _samples("pharmacy", 150)} == {"علبة"}
    names = tuple(DRUGS) + tuple(i[0] for shelf, items in clinic if shelf in ("أدوية ومسكنات", "فيتامينات ومكملات") for i in items)
    sold = [p for activity in BOXES for p in _samples(activity, 150) if p.name.startswith(names)]
    assert len(sold) > 150 and {p.unit for p in sold} == {"علبة"}
