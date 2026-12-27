"""Every activity an owner can pick has a real name in both languages (PLAN E1-08).

electrical, tiles and paint were offered under their ids: the catalogue named them «electrical»,
«tiles», «paint» with no English and no description, and that name reaches owners ("the workspace's
activity is now «paint»").
"""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.catalog import activities  # noqa: E402
from app.catalog.sectors import OFFERED  # noqa: E402

ARABIC, LATIN = re.compile(r"[\u0600-\u06FF]"), re.compile(r"[A-Za-z]")


@pytest.mark.parametrize("activity_id", OFFERED)
def test_an_offered_activity_is_named_in_both_languages(activity_id):
    a = activities()[activity_id]
    assert ARABIC.search(a["name"]) and not LATIN.search(a["name"]), a["name"]
    assert a["name_en"] and a["name_en"] != activity_id and not ARABIC.search(a["name_en"]), a["name_en"]
    assert ARABIC.search(a["description"]) and not LATIN.search(a["description"]), a["description"]


def test_the_building_trades_are_offered_each_on_its_own():
    assert {"plumbing", "electrical", "tiles", "paint"} <= set(OFFERED)
    names = [activities()[a]["name"] for a in OFFERED]
    assert len(names) == len(set(names))
