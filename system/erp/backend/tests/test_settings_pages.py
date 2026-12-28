"""GET /settings/pages and PUT /settings/values (ADR-022): what each person may see of the settings, and one
save for every owner at once. What each settings.json must hold to is in
system/core/backend/tests/test_settings_declarations.py.
"""
import json
import os
import uuid

import pytest

from tests.test_c_stock_pur import _client, _env, _exec, _scalar, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _pages(c, env, who="manager") -> dict:
    r = await c.get("/settings/pages", headers=env["h"][who])
    assert r.status_code == 200, r.text
    return r.json()


async def _put(c, env, who="manager", **values):
    return await c.put("/settings/values", json={"values": {k.replace("__", "."): v for k, v in values.items()}}, headers=env["h"][who])


async def _modules(env, *modules):
    await _exec(env, "UPDATE tenants SET active_modules = :m WHERE id = :t", m=json.dumps(["core", *modules]))


async def _stored(env, key):
    return await _scalar(env, "SELECT value FROM store_settings WHERE tenant_id = :t AND key = :k", t=env["tenant_id"], k=key)


async def test_a_page_is_there_only_with_its_module():
    env = await _env()
    async with _client() as c:
        await _modules(env, "inventory", "pos", "finance", "contacts")
        with_till = await _pages(c, env)
        await _modules(env, "inventory", "finance")
        without = await _pages(c, env)
        refused = await _put(c, env, pos__require_active_shift=False)
    assert {"till", "stock", "tax", "shop"} <= {p["id"] for p in with_till["pages"]}
    assert with_till["values"]["pos.require_active_shift"] is True
    assert "till" not in {p["id"] for p in without["pages"]} and "stock" in {p["id"] for p in without["pages"]}
    assert not [n for n in without["values"] if n.startswith("pos.")]
    assert "pos." not in json.dumps(without)
    assert refused.status_code == 403


async def test_someone_with_no_permission_sees_nothing_and_changes_nothing():
    env = await _env()
    async with _client() as c:
        assert (await c.get("/settings/pages")).status_code == 401
        got = await _pages(c, env, "cashier")
        refused = await _put(c, env, "cashier", inventory__prevent_negative_stock=False)
    assert got["pages"] == [] and got["sections"] == [] and got["values"] == {}
    assert refused.status_code == 403
    assert await _stored(env, "mod_settings_inventory") is None


async def test_one_save_reaches_every_owner():
    env = await _env()
    await _exec(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, 'mod_settings_pos', :v)",
                i=uuid.uuid4(), v=json.dumps({"enable_quick_numpad": False}))
    async with _client() as c:
        await _modules(env, "inventory", "pos", "finance")
        saved = await _put(c, env, pos__require_active_shift=False, inventory__prevent_negative_stock=False,
                           printing__roll_width="58mm", settings__prices_include_vat=False)
        assert saved.status_code == 200, saved.text
        again = await _pages(c, env)
        # As each module itself reads it.
        till = await c.get("/modules/pos/settings", headers=env["h"]["manager"])
        vat = await c.get("/settings/vat", headers=env["h"]["manager"])
        # null puts one back to its default.
        await _put(c, env, pos__require_active_shift=None, settings__prices_include_vat=None)
        back = await _pages(c, env)
    for name, value in {"pos.require_active_shift": False, "inventory.prevent_negative_stock": False,
                        "printing.roll_width": "58mm", "settings.prices_include_vat": False}.items():
        assert saved.json()["values"][name] == value and again["values"][name] == value, name
    assert till.json()["values"]["require_active_shift"] is False and till.json()["values"]["enable_quick_numpad"] is False
    assert vat.json()["prices_include_vat"] is False
    assert back["values"]["pos.require_active_shift"] is True and back["values"]["settings.prices_include_vat"] is True
    assert json.loads(await _stored(env, "mod_settings_pos")) == {"enable_quick_numpad": False}


async def test_a_wrong_value_saves_nothing_and_names_its_field():
    env = await _env()
    async with _client() as c:
        await _modules(env, "inventory", "pos", "finance")
        wrong = await _put(c, env, pos__require_active_shift=False, contacts__default_credit_limit=-5)
        # Refused by its owner, after another owner has already written.
        late = await _put(c, env, pos__require_active_shift=False, settings__vat_registered=True)
        unknown = await _put(c, env, pos__no_such_thing=1)
        fact = await _put(c, env, settings__currency="USD")
        values = (await _pages(c, env))["values"]
    assert wrong.status_code == 422 and set(wrong.json()["problems"]) == {"contacts.default_credit_limit"}
    assert late.status_code == 422 and set(late.json()["problems"]) == {"settings.tax_number"}
    assert set(late.json()["problems"]["settings.tax_number"]) == {"ar", "en"}
    assert unknown.status_code == 403 and fact.status_code == 403
    assert values["pos.require_active_shift"] is True and values["settings.vat_registered"] is False


async def test_the_tax_number_is_one_value():
    env = await _env()
    async with _client() as c:
        saved = await _put(c, env, settings__tax_number="123 456 789", settings__vat_registered=True)
        assert saved.status_code == 200, saved.text
        profile = await c.get("/settings/business-profile", headers=env["h"]["manager"])
        emptied = await _put(c, env, settings__tax_number="")
        off = await _put(c, env, settings__tax_number="", settings__vat_registered=False)
    assert saved.json()["values"]["settings.tax_number"] == "123-456-789"
    assert await _stored(env, "tax_number") == ""
    assert profile.json()["values"]["tax_number"] == "123-456-789"
    assert emptied.status_code == 422 and off.status_code == 200


async def test_paper_written_by_hand_shows_as_it_prints():
    env = await _env()
    async with _client() as c:
        assert (await _pages(c, env))["values"]["printing.paper_size"] == "A4"
        await _exec(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, 'paper_size', 'A5')", i=uuid.uuid4())
        assert (await _pages(c, env))["values"]["printing.paper_size"] == "80mm"


async def test_who_changed_what_is_kept():
    env = await _env()
    async with _client() as c:
        await _put(c, env, inventory__prevent_negative_stock=False)
        await _put(c, env, inventory__prevent_negative_stock=False)  # nothing changed: nothing to keep
    kept = await _scalar(env, "SELECT json_agg(details) FROM audit_log WHERE tenant_id = :t AND entity_type = 'settings'",
                         t=env["tenant_id"])
    assert [json.loads(e) for e in kept] == [{"inventory.prevent_negative_stock": {"from": True, "to": False}}]


async def test_the_till_page_names_the_shops_wallets():
    env = await _env()
    await _modules(env, "inventory", "pos", "finance", "contacts")
    for name, on in (("Vodafone Cash", True), ("InstaPay", True), ("Old one", False)):
        await _exec(env, "INSERT INTO payment_wallets (id, tenant_id, name, type, balance, is_active) VALUES (:i, :t, :n, 'mobile', 0, :on)",
                    i=str(uuid.uuid4()), n=name, on=on)
    async with _client() as c:
        got = await _pages(c, env)
    assert got["values"]["finance.wallets"] == {"ar": "InstaPay، Vodafone Cash", "en": "InstaPay, Vodafone Cash"}
    assert got["values"]["pos.cash"] == {"ar": "دايمًا", "en": "Always"}


async def test_the_till_obeys_its_settings_for_a_cashier_too():
    env = await _env()
    async with _client() as c:
        await _modules(env, "inventory", "pos", "finance")
        await _put(c, env, pos__require_active_shift=False, pos__auto_print_receipt=True)
        till = await c.get("/pos/settings", headers=env["h"]["cashier"])
        stores = await c.get("/pos/settings", headers=env["h"]["storekeeper"])
    assert till.status_code == 200, till.text
    assert till.json()["values"]["require_active_shift"] is False and till.json()["values"]["auto_print_receipt"] is True
    assert stores.status_code == 403


async def test_the_till_answers_every_setting_of_its_own():
    # The route names its fields: a setting declared without one there would never reach the till.
    from app.activities.general.modules.pos.routes.settings import TillValues
    from app.framework.loader import registry

    assert set(TillValues.model_fields) == {f.key for f in registry.get_manifest("pos").settings_schema}


async def test_todays_screens_are_in_the_list_until_their_pages_are():
    env = await _env()
    async with _client() as c:
        await _modules(env, "inventory", "pos", "repairs")
        got = await _pages(c, env)
        await _modules(env, "inventory")
        fewer = await _pages(c, env)
    # Staff is there too, for whoever holds `users`; this manager doesn't.
    assert {p["id"]: p["to"] for p in got["pages"] if "to" in p} == {"branches": "/inventory/warehouses", "modules": "/modules"}

    def links(answer):
        return {s["name"]: s["to"] for panel in answer["sections"] if panel["page"] == "receipts" for s in panel["settings"] if s["type"] == "link"}
    assert links(got) == {"pos.receipt_words": "/pos", "repairs.receipt_terms": "/repairs"}
    assert links(fewer) == {}


async def test_the_first_page_says_how_each_is_set_and_what_is_still_to_finish():
    env = await _env()
    async with _client() as c:
        await _modules(env, "inventory", "pos", "sales")
        await _exec(env, "DELETE FROM store_settings WHERE tenant_id = :t AND key IN ('store_phone', 'store_address')", t=env["tenant_id"])
        first = await _pages(c, env)
        await _exec(env, "UPDATE sys_roles SET grants = grants || '[\"users\"]' WHERE tenant_id = :t AND code LIKE 'manager%'", t=env["tenant_id"])
        with_people = await _pages(c, env)
        for key, value in (("store_phone", "062 333 4444"), ("store_address", "شارع الجيش")):
            await _exec(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (gen_random_uuid(), :t, :k, :v)", t=env["tenant_id"], k=key, v=value)
        await _put(c, env, pos__require_active_shift=False)
        then = await _pages(c, env)
        await _modules(env, "inventory")
        fewer = await _pages(c, env)
        nothing = await _pages(c, env, "cashier")
    assert set(first["now"]) <= {p["id"] for p in first["pages"]}
    assert first["now"]["till"] == {"ar": "لازم وردية · الخصم مسموح", "en": "Shift needed · Discounts allowed"}
    assert first["now"]["receipts"]["ar"].startswith("80 مم · ")
    assert "ناقص تليفون المحل وعنوانه" in first["now"]["shop"]["ar"]
    todo = {check["page"]: check for check in first["checks"]}
    assert (todo["shop"]["done"], todo["shop"]["title_en"]) == (False, "Write the shop's phone and address")
    # Two have no branch, and are named only to whoever manages people.
    assert "staff" not in todo and "accountant" not in json.dumps(first)
    staff = next(check for check in with_people["checks"] if check["page"] == "staff")
    assert (staff["done"], staff["title"]) == (False, "accountant وواحد كمان من غير فرع")
    assert with_people["now"]["staff"] == {"ar": "4 شغالين · accountant وواحد كمان من غير فرع", "en": "4 active · accountant and 1 more have no branch"}
    assert then["now"]["till"]["en"] == "No shift needed · Discounts allowed"
    assert {check["page"]: check["done"] for check in then["checks"]}["shop"] is True and "ناقص" not in then["now"]["shop"]["ar"]
    assert "till" not in fewer["now"]
    assert nothing["now"] == {} and nothing["checks"] == []


async def test_every_line_and_check_is_of_a_page_that_is_declared():
    # One for a page nobody declares would be left out without a word.
    from app.db.base import AsyncSessionLocal
    from app.framework.settings import owners
    from app.platform.tenancy.context import bind_tenant

    env = await _env()
    declared = {p["id"] for o in owners() for p in o.declared.get("pages", [])}
    said = 0
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, env["tenant_id"])
        for owner in owners():
            code = owner.code()
            lines = await code.now(db) if hasattr(code, "now") else {}
            checks = await code.checks(db) if hasattr(code, "checks") else []
            assert {*lines, *(c.page for c in checks)} <= declared, owner.id
            assert all(ar.strip() and en.strip() for ar, en in lines.values()), owner.id
            assert all(c.name and c.name_en and (c.done or c.title and c.title_en and c.help and c.help_en) for c in checks), owner.id
            said += len(lines) + len(checks)
    assert said > 5


async def test_a_workspace_sees_only_its_own():
    a, b = await _env(), await _env()
    async with _client() as c:
        await _put(c, a, inventory__prevent_negative_stock=False)
        assert (await _pages(c, b))["values"]["inventory.prevent_negative_stock"] is True
