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


async def test_someone_with_no_permission_has_only_their_own_screen_and_changes_nothing():
    env = await _env()
    async with _client() as c:
        assert (await c.get("/settings/pages")).status_code == 401
        got = await _pages(c, env, "cashier")
        refused = await _put(c, env, "cashier", inventory__prevent_negative_stock=False)
    assert {p["id"] for p in got["pages"]} == {s["page"] for s in got["sections"]} == {"me"} and got["values"] == {}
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
        emptied = await _put(c, env, settings__tax_number="")
        off = await _put(c, env, settings__tax_number="", settings__vat_registered=False)
    assert saved.json()["values"]["settings.tax_number"] == "123-456-789"
    assert await _stored(env, "tax_number") == ""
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


async def test_every_page_is_in_the_settings_and_none_leads_to_an_old_screen():
    env = await _env()
    async with _client() as c:
        await _modules(env, "inventory", "pos", "repairs")
        got = await _pages(c, env)
    assert got["pages"] and not [p["id"] for p in got["pages"] if "to" in p]


async def test_the_first_page_says_how_each_is_set_and_what_is_still_to_finish():
    env = await _env()
    async with _client() as c:
        await _modules(env, "inventory", "pos", "sales")
        await _exec(env, "DELETE FROM store_settings WHERE tenant_id = :t AND key IN ('store_phone', 'store_address')", t=env["tenant_id"])
        await _exec(env, "UPDATE users SET all_branches = false WHERE tenant_id = :t AND full_name = 'accountant'", t=env["tenant_id"])  # who has them all needs none
        first = await _pages(c, env)
        await _exec(env, "UPDATE sys_roles SET grants = grants || '[\"users\"]' WHERE tenant_id = :t AND code LIKE 'manager%'", t=env["tenant_id"])
        with_people = await _pages(c, env)
        await _exec(env, "UPDATE users SET is_active = false WHERE tenant_id = :t AND full_name = 'accountant'", t=env["tenant_id"])
        one_stopped = await _pages(c, env)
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
    assert "staff" not in todo and "accountant" not in json.dumps([first["now"], first["checks"]])
    staff = next(check for check in with_people["checks"] if check["page"] == "staff")
    assert (staff["done"], staff["title"]) == (False, "accountant وواحد كمان من غير فرع")
    assert with_people["now"]["staff"] == {"ar": "4 شغالين · accountant وواحد كمان من غير فرع", "en": "4 active · accountant and 1 more have no branch"}
    # Whoever was stopped isn't counted, nor asked about.
    assert one_stopped["now"]["staff"]["en"].startswith("3 active · ") and "accountant" not in one_stopped["now"]["staff"]["en"]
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


async def _preview(c, env, section, who="manager", lang="ar", **values):
    return await c.post("/settings/preview", headers=env["h"][who], json={
        "section": section, "lang": lang, "values": {k.replace("__", "."): v for k, v in values.items()}})


async def test_a_preview_shows_what_is_typed_and_saves_nothing():
    env = await _env()
    async with _client() as c:
        await _modules(env, "inventory", "pos", "sales", "finance", "contacts", "repairs")
        sale = await _preview(c, env, "receipts/sale", printing__roll_width="58mm", sales__footer_note="الاستبدال <خلال> أسبوع")
        assert sale.status_code == 200, sale.text
        assert (sale.json()["width"], sale.json()["height"]) == (58, None)
        assert "الاستبدال &lt;خلال&gt; أسبوع" in sale.json()["html"] and "<script" not in sale.json()["html"]
        # The repair's roll is the same one; a sheet is its own.
        for paper, size in (("roll", (80, None)), ("A5", (148, 210)), ("A4", (210, 297))):
            r = (await _preview(c, env, "receipts/repairs", lang="en", repairs__paper=paper, repairs__terms="شروط", repairs__terms_en="Pick up in a month")).json()
            assert (r["width"], r["height"]) == size
            assert "Pick up in a month" in r["html"] and "SAMPLE" in r["html"] and "<script" not in r["html"], paper
        # Two copies on one A4 while the conditions leave room for both, with no script to work it out.
        for lines, fit in ((8, "one"), (14, "one tight"), (15, "")):
            r = (await _preview(c, env, "receipts/repairs", repairs__paper="A4", repairs__terms="\n".join(["شرط"] * lines))).json()
            assert f'<div class="{fit}"><main class="copies">' in r["html"], lines
        values = (await _pages(c, env))["values"]
        assert values["sales.footer_note"] == "" and values["repairs.terms"] == "" and values["repairs.paper"] == "roll"
        # A value that couldn't be saved, one from another page, a section without a preview, a stranger, a module that is off.
        assert "repairs.paper" in (await _preview(c, env, "receipts/repairs", repairs__paper="A3")).json()["problems"]
        assert (await _preview(c, env, "receipts/sale", pos__require_active_shift=False)).status_code == 403
        assert (await _preview(c, env, "receipts/printer")).status_code == 403
        assert (await _preview(c, env, "receipts/sale", "cashier")).status_code == 403
        await _modules(env, "inventory", "sales", "finance")
        assert (await _preview(c, env, "receipts/repairs")).status_code == 403


async def test_the_receipts_page_is_saved_as_one():
    env = await _env()
    async with _client() as c:
        await _modules(env, "inventory", "sales", "finance", "repairs")
        long = "شرط " * 700
        saved = await _put(c, env, printing__roll_width="58mm", sales__header_note="  أهلًا  ", repairs__paper="roll", repairs__terms=long)
        assert saved.status_code == 200, saved.text
        now = saved.json()["values"]
        assert (now["printing.roll_width"], now["sales.header_note"], now["repairs.paper"], now["repairs.terms"]) == ("58mm", "أهلًا", "roll", long.strip())
        own = (await c.get("/repairs/settings/receipt", headers=env["h"]["manager"])).json()
        assert own["paper"] == "58mm", "the intake receipt's own dialog sees the shop's one roll"
        assert (await _put(c, env, repairs__paper="A5")).json()["values"]["printing.roll_width"] == "58mm"
        # All or none: the words are refused, so the width stays.
        refused = await _put(c, env, printing__roll_width="80mm", repairs__terms="x" * 3001)
        assert refused.status_code == 422 and list(refused.json()["problems"]) == ["repairs.terms"]
        assert (await _pages(c, env))["values"]["printing.roll_width"] == "58mm"
        # Emptied, the line at the top is gone; put back to its default, it is ours again.
        assert (await _put(c, env, sales__header_note="")).json()["values"]["sales.header_note"] == ""
        assert (await _put(c, env, sales__header_note=None)).json()["values"]["sales.header_note"].startswith("أهلاً وسهلاً")


async def test_a_shop_without_an_address_says_so_once():
    env = await _env()

    async def shop(c) -> dict:
        return next(x for x in (await _pages(c, env))["checks"] if x["page"] == "shop")

    async def none(c, value, page="shop", who="manager"):
        return (await c.put("/settings/none", headers=env["h"][who], json={"page": page, "none": value})).status_code

    async with _client() as c:
        assert (await shop(c))["none"] == "مفيش عنوان للمحل"
        assert await none(c, True, who="cashier") == 403
        assert await none(c, True, page="stock") == 403, "nothing there asks"
        assert await none(c, True) == 200
        left = await shop(c)
        assert (left["done"], left["title"], left["none"]) == (False, "اكتب تليفون المحل", ""), "it still has a phone to write"
        assert await none(c, True) == 403, "not offered any more"
        assert await none(c, False) == 200, "a slip is undone"
        assert (await shop(c))["none_en"] == "The shop has no address"
        await none(c, True)
        await _exec(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, 'store_phone', :v)", i=uuid.uuid4(), v="01000000000")
        done = await _pages(c, env)
    assert next(x for x in done["checks"] if x["page"] == "shop")["done"] and "ناقص" not in done["now"]["shop"]["ar"]


async def test_the_repairs_page_says_who_prices_and_leads_to_the_rest():
    env = await _env()
    async with _client() as c:
        await _modules(env, "inventory", "repairs", "website")
        got = await _pages(c, env)
        assert got["now"]["repairs"]["en"] == "8 stages · Receipt on a roll"
        assert got["values"]["repairs.who_prices"] == {"ar": "manager", "en": "manager"}
        panels = {s["id"]: s for s in got["sections"] if s["page"] == "repairs"}
        assert list(panels) == ["intake", "price", "warranty", "stages", "device", "branches"]
        # Its receipt's settings stay on the receipts page; the panel that leads to them holds none.
        assert panels["intake"]["settings"] == []
        assert [s["name"] for p in got["sections"] for s in p["settings"] if "repairs/intake" in (s.get("also_on") or [])] == ["repairs.paper", "repairs.terms"]
        # Whoever is given the permission is named, whoever was stopped isn't, and a crowd is counted.
        await _exec(env, "UPDATE sys_roles SET grants = grants || '[\"repairs:price\"]' WHERE tenant_id = :t", t=env["tenant_id"])
        assert (await _pages(c, env))["values"]["repairs.who_prices"] == {"ar": "accountant، cashier واتنين كمان", "en": "accountant, cashier and 2 more"}
        await _exec(env, "UPDATE users SET is_active = false WHERE tenant_id = :t AND full_name IN ('accountant', 'cashier')", t=env["tenant_id"])
        assert (await _pages(c, env))["values"]["repairs.who_prices"]["en"] == "manager, storekeeper"
        assert (await _put(c, env, repairs__who_prices="x")).status_code == 403


async def test_stages_and_extra_fields_are_of_the_modules_that_are_on():
    env = await _env()
    h = env["h"]["manager"]

    async def records(c, what) -> dict:
        return {r["record"]: r for r in (await c.get(f"/settings/{what}", headers=h)).json()["records"]}

    async with _client() as c:
        await _modules(env, "inventory", "repairs")
        stages = await records(c, "stages")
        assert set(stages) == {"repair_ticket"} and "repair_ticket" in await records(c, "fields")
        # What a customer reads: the steps they see, in order, never the cancelled one.
        seen = [s for s in stages["repair_ticket"]["stages"] if s["public"] is not None and s["kind"] != "cancelled"]
        assert [s["name"] for s in stages["repair_ticket"]["steps"]][0] == seen[0]["name"] and len(stages["repair_ticket"]["steps"]) == len({s["public"] for s in seen})
        await _modules(env, "inventory", "website")
        assert set(await records(c, "stages")) == {"website_order"}
        assert set(await records(c, "fields")) == {"product"}
        assert not [p for p in (await _pages(c, env))["pages"] if p["id"] == "repairs"]
