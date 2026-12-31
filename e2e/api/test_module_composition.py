"""How a workspace is composed (ADR-006 D2, ADR-024 D8): what it may turn on for its activity, and turning a part off: seen before
it is saved, everything kept and back as it was when it is turned on again, and what was left deleted only when it is asked for, with
a copy. What the activity itself is built on can't be turned off."""
import gzip
import json

import pytest
from helpers import uid

from conftest import owner_api, db  # noqa: F401

CLINIC = "clinic"


@pytest.fixture
def pharmacy(owner_api, db):
    tid = owner_api.ok(owner_api.get("/auth/me"))["tenant_id"]
    before = db.one("SELECT sector, active_modules FROM tenants WHERE id = %s", (tid,))
    db.q("UPDATE tenants SET sector = 'pharmacy', active_modules = active_modules || '[\"batches\"]'::jsonb WHERE id = %s", (tid,))
    try:
        yield tid
    finally:
        db.q("UPDATE tenants SET sector = %s, active_modules = %s::jsonb WHERE id = %s", (before[0], json.dumps(before[1]), tid))
        db.q("DELETE FROM module_retention WHERE tenant_id = %s", (tid,))


def _press(name, on):
    return {"presses": [{"name": name, "on": on}]}


def _save(api, name, on):
    seen = api.ok(api.post("/modules/shape/look", json=_press(name, on)))
    return api.ok(api.put("/modules/shape", json={**_press(name, on), "expects": [c["name"] for c in seen["changes"]]}))


def test_what_may_be_turned_on_follows_the_activity(owner_api, pharmacy):
    catalog = {m["id"]: m for m in owner_api.ok(owner_api.get("/modules"))["catalog"]}
    assert catalog[CLINIC]["installable"]  # same family (health)
    assert not catalog["restaurant"]["installable"] and catalog["restaurant"]["not_installable_reason"]
    page = owner_api.ok(owner_api.get("/modules/shape"))
    assert not {CLINIC, "restaurant"} & {line["name"] for line in page["lines"]}  # the clinic is unfinished: only those who have it see it
    assert owner_api.post("/modules/shape/look", json=_press("restaurant", True)).status_code == 409
    # The pharmacy's own till and stock use batches.
    assert owner_api.post("/modules/shape/look", json=_press("batches", False)).status_code == 409


def test_a_part_turned_off_keeps_everything_and_what_it_left_is_deleted_with_a_copy(owner_api, pharmacy, db):
    db.q("UPDATE tenants SET active_modules = active_modules || %s::jsonb WHERE id = %s", (json.dumps([CLINIC]), pharmacy))
    mrn = "E2E-" + uid("m")
    owner_api.ok(owner_api.post("/clinic/patients", json={
        "patient_mrn": mrn, "full_name": "مريض تجربة", "national_id": "29001010000000", "phone": "0100",
        "gender": "male", "date_of_birth": "1990-01-01"}), 200, 201)

    def patients():
        return db.one("SELECT count(*) FROM clinic_patients WHERE patient_mrn = %s", (mrn,))[0]

    _save(owner_api, CLINIC, False)
    assert owner_api.get("/clinic/patients").status_code in (403, 404)  # hidden
    assert patients() == 1  # still there

    _save(owner_api, CLINIC, True)
    assert owner_api.get("/clinic/patients").status_code == 200 and patients() == 1
    assert owner_api.post(f"/modules/left/{CLINIC}/delete", json={"confirm": "delete"}).status_code == 404  # it is on

    _save(owner_api, CLINIC, False)
    assert owner_api.post(f"/modules/left/{CLINIC}/delete", json={"confirm": "nope"}).status_code == 422
    left = owner_api.ok(owner_api.post(f"/modules/left/{CLINIC}/delete", json={"confirm": "delete"}))
    assert patients() == 0
    entry = next(x for x in left if x["module"] == CLINIC and x["deleted"])
    r = owner_api.get(f"/modules/left/{entry['id']}/copy")
    assert r.status_code == 200
    dump = json.loads(gzip.decompress(r.content))
    assert any(p.get("patient_mrn") == mrn for p in dump["tables"]["clinic_patients"])
