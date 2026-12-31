"""«شكل الشغل» (framework/shape.py): what a press brings or closes is said before it is saved and is what saving does; work that
isn't finished stops it; nothing is deleted; and what a closed part left is deleted only when the shop asks."""
import gzip
import json
import os
import uuid

import pytest

from app.activities.general.modules.accounting.services import chart, posting
from app.db.base import AsyncSessionLocal, engine
from app.framework import shape
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from app.platform.tenancy.models import Tenant
from tests.test_ready_sales_pos import _client, _env, _sql

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")

CLINIC = "clinic"
SELLING = ("sales", "pos", "inventory", "contacts", "finance", "purchases", "operations")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


class Shop:
    def __init__(self, env: dict):
        self.env, self.tid = env, env["tid"]

    async def call(self, method: str, path: str = "", status: int = 200, who: str = "manager", **kw):
        async with _client() as c:
            r = await c.request(method, f"/modules{path}", headers=self.env["h"][who], **kw)
        assert r.status_code == status, r.text
        return r.json() if "json" in r.headers.get("content-type", "") else r.content

    async def look(self, *presses: tuple[str, bool]) -> dict:
        return await self.call("POST", "/shape/look", json={"presses": [{"name": n, "on": on} for n, on in presses]})

    async def save(self, *presses: tuple[str, bool]) -> dict:
        seen = await self.look(*presses)
        return await self.call("PUT", "/shape", json={"presses": seen["presses"], "expects": [c["name"] for c in seen["changes"]]})

    async def on(self) -> set[str]:
        return set((await self.call("GET"))["active_modules"])

    async def sql(self, sql: str, **kw):
        return await _sql(self.env, sql, t=self.tid, **kw)

    async def patient(self) -> None:
        """A patient of the clinic, whose file is opened once."""
        async with _client() as c:
            r = await c.post("/clinic/patients", headers=self.env["h"]["manager"], json={
                "patient_mrn": uuid.uuid4().hex[:12], "full_name": "مريض تجربة", "national_id": "29001010000000", "phone": "0100",
                "gender": "male", "date_of_birth": "1990-01-01"})
        assert r.status_code in (200, 201), r.text
        await self.sql("INSERT INTO clinic_access_log (id, tenant_id, user_name, patient_id, resource, how, rows) "
                       "VALUES (gen_random_uuid()::text, :t, 'manager', :p, 'patient', 'team', 1)", p=r.json()["id"])

    async def log(self, lang: str) -> list[dict]:
        async with _client() as c:
            r = await c.get("/audit/activity", params={"lang": lang, "page_size": 100}, headers=self.env["h"]["manager"])
        assert r.status_code == 200, r.text
        return r.json()["items"]

    async def deleting(self, lang: str) -> dict:
        """The one line on «مين عمل إيه» of data that was deleted."""
        row, = [i for i in await self.log(lang) if i["what"] in ("مسح بيانات جزء مقفول", "Deleted the data of a part that is off")]
        return row

    async def count(self, table: str) -> int:
        return (await self.sql(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"))[0][0]


async def _shop(*modules: str, shifts: bool = False) -> Shop:
    shop = Shop(await _env())
    async with AsyncSessionLocal() as s:
        (await s.get(Tenant, shop.tid)).active_modules = ["core", *modules]
        await s.commit()
    if not shifts:
        await shop.sql("UPDATE shifts SET status = 'closed', closed_at = now() WHERE tenant_id = :t")
    return shop


def line(page: dict, name: str) -> dict:
    return next(s for one in page["lines"] for s in (one, *one["inside"]) if s["name"] == name)


def said(page: dict) -> dict[str, bool]:
    return {c["name"]: c["on"] for c in page["changes"]}


def test_the_areas_name_real_modules_once():
    assert not (wrong := shape.problems()), "\n".join(wrong)


@pytest.mark.parametrize("on, pressed, comes", [
    ((), "pos", {"inventory", "contacts", "finance", "sales", "pos_hardware", "operations", "purchases"}),
    (("inventory", "contacts", "operations", "purchases"), "pos", {"finance", "sales", "pos_hardware"}),
    ((), "repairs", set()),
    ((), "accounting", {"finance"}),
])
async def test_what_comes_with_a_part_is_said_before_it_is_turned_on(on, pressed, comes):
    shop = await _shop(*on)
    before, page = await shop.on(), await shop.look((pressed, True))
    assert said(page) == {pressed: True, **dict.fromkeys(comes, True)}
    assert await shop.on() == before, "looking changes nothing"
    after = await shop.save((pressed, True))
    assert await shop.on() - before == {pressed} | comes and not after["changes"] and line(after, pressed)["was"]


async def test_closing_stock_closes_the_till_says_so_and_deletes_nothing():
    shop = await _shop(*SELLING, "whatsapp_gateway")
    products = await shop.count("products")
    page = await shop.look(("inventory", False))
    assert said(page) == dict.fromkeys(["inventory", "pos", "sales", "purchases", "operations", "whatsapp_gateway"], False)
    stock, till = line(page, "inventory"), line(page, "pos")
    assert stock["because"] is None and till["because"] == {"kind": "gone", "name": {"ar": "المخزون", "en": "Stock"}}
    # What only goes along with an area has no name of its own on the page.
    assert {c["name"] for c in page["changes"] if c["label"]} == {"inventory", "pos", "whatsapp_gateway"}
    await shop.save(("inventory", False))
    assert await shop.on() & {*SELLING, "whatsapp_gateway"} == {"contacts", "finance"}
    assert await shop.count("products") == products and not (await shop.sql(
        "SELECT 1 FROM module_retention WHERE tenant_id = :t AND (mode <> 'kept' OR purge_after IS NOT NULL)"))
    # Turned on again, all that stopped because of it comes back.
    page = await shop.look(("inventory", True))
    assert line(page, "pos")["because"] == {"kind": "back", "name": {"ar": "المخزون", "en": "Stock"}}
    await shop.save(("inventory", True))
    assert {*SELLING, "whatsapp_gateway"} <= await shop.on()


async def test_what_was_closed_by_itself_stays_closed_when_the_other_comes_back():
    """In one save too: whatsapp by hand, and stock."""
    shop = await _shop(*SELLING, "whatsapp_gateway")
    await shop.save(("whatsapp_gateway", False), ("inventory", False))
    await shop.save(("inventory", True))
    assert set(SELLING) <= await shop.on() and "whatsapp_gateway" not in await shop.on()


async def test_pressing_back_and_forth_leaves_nothing_to_save():
    shop = await _shop(*SELLING)
    for presses in ([("inventory", False), ("pos", True)], [("repairs", True), ("repairs", False)]):
        page = await shop.look(*presses)
        assert not page["changes"] and not page["presses"], presses


async def test_a_shop_left_with_some_of_them_off_can_turn_each_on():
    """As shops were left before: the till and stock on, what goes along with them off. Each has a line of its own until it is on."""
    shop = await _shop("inventory", "pos", "contacts", "finance")
    page = await shop.call("GET", "/shape")
    assert not {"sales", "purchases", "operations"} & await shop.on() and not said(await shop.look(("repairs", True))).keys() - {"repairs"}
    for module in ("sales", "purchases", "operations"):
        assert not line(page, module)["on"]
        assert line(await shop.look((module, True)), module)["on"]
        page = await shop.save((module, True))
        assert module in await shop.on() and module not in [s["name"] for s in page["lines"]]


async def test_what_every_shop_has_is_listed_and_cannot_be_closed():
    shop = await _shop(*SELLING, "hr")
    page = await shop.call("GET", "/shape")
    assert [a["en"] for a in page["always"]] == ["Customers and suppliers", "Cash and expenses", "Reports"]
    for name in ("contacts", "finance", "core", "site", "marketplace", "nothing", "hr.nothing"):
        await shop.call("POST", "/shape/look", 409, json={"presses": [{"name": name, "on": False}]})


async def test_only_what_is_finished_and_what_the_shop_has_is_there():
    """A clinic isn't open for sign-up yet: a pharmacy, its family, could add it but isn't shown it, while one that has it, or closed it,
    sees it. A planned module is nowhere, and neither is Mizan's own engine or the appointments', which only come with another."""
    shop = await _shop("core", "automation_worker", "themes", "scheduling")

    async def on(sector: str) -> set:
        await shop.sql("UPDATE tenants SET sector = :s WHERE id = :t", s=sector)
        page = await shop.call("GET", "/shape")
        names = {s["name"] for s in page["lines"]}
        assert not {"automation_worker", "themes", "scheduling", "loyalty", "storefront", "fawry"} & names
        return names

    assert not {CLINIC, "restaurant", "pharmacy"} & await on("retail")
    await shop.call("POST", "/shape/look", 409, json={"presses": [{"name": CLINIC, "on": True}]})
    await shop.call("POST", "/shape/look", 409, json={"presses": [{"name": "scheduling", "on": False}]})
    assert CLINIC in await on("healthcare")
    first = await on("pharmacy")
    assert CLINIC not in first and {"pharmacy", "repairs"} <= first
    await shop.sql("""UPDATE tenants SET active_modules = active_modules || CAST(:m AS jsonb) WHERE id = :t""", m=json.dumps([CLINIC]))
    assert CLINIC in await on("pharmacy")
    await shop.save((CLINIC, False))
    assert CLINIC not in await shop.on() and CLINIC in await on("pharmacy")


async def test_an_open_shift_stops_the_till_and_stock_and_is_named():
    shop = await _shop(*SELLING, "repairs", shifts=True)
    for pressed, of in (("pos", None), ("inventory", {"ar": "الكاشير", "en": "Till"})):
        page = await shop.look(("repairs", False), (pressed, False))
        assert page["unfinished"]["name"] == pressed and page["unfinished"]["of"] == of
        assert [w["to"] for w in page["unfinished"]["work"]] == ["/shifts", "/shifts"]
        shift = page["unfinished"]["work"][0]
        assert len(shift["names"]) == 2 and "cashier" in shift["names"][0], "whose it is, then the branch"
        assert shift["text"] == "وردية مفتوحة من {at}" and shift["at"]
        assert said(page) == {"repairs": False}, "the other press stands"
    refused = await shop.call("PUT", "/shape", 409, json={"presses": [{"name": "pos", "on": False}], "expects": ["pos", "sales"]})
    assert "وردية" in refused["detail"] and "{at}" not in refused["detail"] and "Shift open since" in refused["detail_en"]
    assert "pos" in await shop.on()
    await shop.sql("UPDATE shifts SET status = 'closed', closed_at = now() WHERE tenant_id = :t")
    await shop.save(("pos", False))
    assert "pos" not in await shop.on()


async def _employee(shop: Shop) -> uuid.UUID:
    employee = uuid.uuid4()
    await shop.sql("INSERT INTO hr_employees (id, tenant_id, name, monthly_salary, is_active) VALUES (:i, :t, 'منى', 6000, TRUE)", i=employee)
    return employee


async def test_an_advance_or_an_unapproved_month_stops_closing_staff_and_salaries():
    shop = await _shop("finance", "hr")
    employee, period = await _employee(shop), uuid.uuid4()
    await shop.sql("INSERT INTO hr_advances (id, tenant_id, employee_id, record_type, amount, date, status) VALUES (:i, :t, :e, 'سلفة', 500, '2026-11-05', 'active')",
                   i=uuid.uuid4(), e=employee)
    for one, month in ((period, "2020-11"), (uuid.uuid4(), f"{clock.today().year}-01")):
        await shop.sql("INSERT INTO hr_payroll_periods (id, tenant_id, month, status) VALUES (:p, :t, :m, 'draft')", p=one, m=month)
        await shop.sql("INSERT INTO hr_payroll_entries (id, tenant_id, period_id, employee_id, base_salary) VALUES (:i, :t, :p, :e, 6000)", i=uuid.uuid4(), p=one, e=employee)
    work = (await shop.look(("hr", False)))["unfinished"]["work"]
    assert [(w["text"], w["to"]) for w in work] == [
        ("مرتبات نوفمبر 2020 اتحسبت ولسه ما اتعتمدتش", "/hr/payroll"), ("مرتبات يناير اتحسبت ولسه ما اتعتمدتش", "/hr/payroll"), ("سلفة واحدة لسه ما رجعتش", "/hr?tab=advances")]
    await shop.sql("UPDATE hr_payroll_periods SET status = 'approved' WHERE tenant_id = :t")
    await shop.sql("UPDATE hr_advances SET collected_in_period_id = :p WHERE tenant_id = :t", p=period)
    await shop.save(("hr", False))
    assert "hr" not in await shop.on() and await shop.count("hr_employees") == 1


def test_a_refusal_names_three_and_counts_the_rest_each_name_in_its_own_direction():
    work = [{"names": [f"كريم {n}", "المعادي"], "text": "وردية مفتوحة من {at}", "text_en": "Shift open since {at}", "at": "2026-12-29T08:00:00+00:00"}
            for n in range(20)]
    ar, en = shape.finish(work)
    assert ar.startswith("خلّص ده الأول: \u2068كريم 0\u2069 · \u2068المعادي\u2069 · وردية مفتوحة من 2026-12-29 10:00، ") and ar.endswith("، و17 كمان.")
    assert "\u2068كريم 2\u2069 · \u2068المعادي\u2069 · Shift open since" in en and "كريم 3" not in en and en.endswith("; and 17 more.")
    assert shape.finish([{"text": "سلفة واحدة لسه ما رجعتش", "text_en": "One advance isn't paid back"}]) == (
        "خلّص ده الأول: سلفة واحدة لسه ما رجعتش.", "Finish this first: One advance isn't paid back.")


def test_whatever_may_be_deleted_is_named_as_a_shop_calls_it():
    import main  # noqa: F401 (every module's tables)

    from app.framework.composition import keeps_data, module_tables
    from app.framework.loader import manifest_index

    for module, manifest in manifest_index().items():
        tables = {t.name for t in module_tables(module) if "tenant_id" in t.c}
        kinds = shape.kinds_of(module)
        if manifest.get("status") != "planned" and not keeps_data(module) and tables:
            assert kinds, f"{module}: RECORDS in its switching.py names what deleting it deletes"
        assert set(kinds) <= tables, f"{module}: {set(kinds) - tables} aren't its tables"
        assert all(ar and en for ar, en in kinds.values()) and len(set(kinds.values())) == len(kinds), module


async def test_a_feature_says_what_it_does_before_and_its_area_says_how_it_works():
    shop = await _shop("finance", "hr")
    page = await shop.call("GET", "/shape")
    assert line(page, "hr")["about"] == {"ar": "المرتب بالحضور، ومعاه السلف.", "en": "Paid by attendance, with advances."}
    assert [s["name"] for s in line(page, "hr")["inside"]] == ["hr.attendance", "hr.advances"]
    page = await shop.look(("hr.attendance", False), ("hr.advances", False))
    assert line(page, "hr")["about"]["ar"] == "المرتب كامل كل شهر." and "كامل" in line(page, "hr.attendance")["says"]["ar"]
    assert line(page, "hr.advances")["says"]["en"].startswith("Advances already paid are still shown"), "what stays"
    await shop.save(("hr.attendance", False))
    kept = await shop.sql("SELECT name, value, source, changed_by FROM workspace_choices WHERE tenant_id = :t")
    assert [tuple(r) for r in kept] == [("hr.attendance", "off", "hand", shop.env["manager"])]
    back = await shop.look(("hr.attendance", True))
    assert "هيبدأ يتحسب من 1" in line(back, "hr.attendance")["says"]["ar"]


async def test_closing_all_of_an_area_leaves_its_switches_as_they_were():
    shop = await _shop("finance", "hr")
    await shop.save(("hr.advances", False))
    page = await shop.look(("hr.attendance", False), ("hr", False))
    assert said(page) == {"hr": False} and not line(page, "hr")["inside"]
    await shop.save(("hr.attendance", False), ("hr", False))
    page = await shop.save(("hr", True))
    assert [line(page, f"hr.{part}")["on"] for part in ("attendance", "advances")] == [True, False]


async def test_accounting_says_what_the_books_miss_and_only_when_it_is_pressed():
    shop = await _shop("finance", "accounting")
    assert line(await shop.look(("accounting", False)), "accounting")["says"]["en"].startswith("What happens while it's off")
    assert line(await shop.look(), "accounting")["says"] is None
    await shop.save(("accounting", False))
    assert line(await shop.look(("accounting", True)), "accounting")["says"] is None, "never in the books: nothing is missing from them"
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, shop.tid)
        paid, earned = [(await chart.account_by_role(s, shop.tid, role)).id for role in ("salaries_expense", "other_income")]
        await posting.post(s, shop.tid, "manual", uuid.uuid4(), "manual", posting.today(), [posting.dr(paid, 10), posting.cr(earned, 10)])
        await s.commit()
    assert line(await shop.look(("accounting", True)), "accounting")["says"]["en"].startswith("What happened while it was off isn't in the books")


async def test_it_is_in_the_change_log_and_a_page_that_is_out_of_date_is_not_saved():
    shop = await _shop(*SELLING, "repairs")
    page = await shop.look(("repairs", False))
    await shop.save(("repairs", False))
    # Someone who still sees it on saves the same press, and another whose page didn't say that the till goes too.
    refused = await shop.call("PUT", "/shape", 409, json={"presses": page["presses"], "expects": ["repairs"]})
    assert "حد تاني" in refused["detail"] and "Someone else" in refused["detail_en"]
    await shop.call("PUT", "/shape", 409, json={"presses": [{"name": "inventory", "on": False}], "expects": ["inventory"]})
    await shop.save(("inventory", False))
    details = [json.loads(r[0]) for r in await shop.sql("SELECT details FROM audit_log WHERE tenant_id = :t AND entity_type = 'settings' ORDER BY created_at")]
    assert details == [{"repairs": {"from": True, "to": False}}, {"inventory": {"from": True, "to": False}, "pos": {"from": True, "to": False}}]
    [stock] = [row for row in await shop.log("ar") if any(d["name"] == "المخزون" for d in row["details"])]
    assert {(d["name"], d["was"]["text"], d["now"]["text"]) for d in stock["details"]} == {("المخزون", "شغال", "مقفول"), ("الكاشير", "شغال", "مقفول")}


async def test_a_cashier_neither_sees_nor_changes_it():
    shop = await _shop(*SELLING)
    await shop.call("GET", "/shape", 403, who="cashier")
    await shop.call("PUT", "/shape", 403, who="cashier", json={"presses": [], "expects": []})


async def test_what_a_closed_part_left_is_deleted_only_when_the_shop_asks_and_kept_in_a_copy():
    shop = await _shop("inventory", "finance", CLINIC)
    await shop.sql("UPDATE tenants SET sector = 'healthcare' WHERE id = :t")
    await shop.patient()
    assert await shop.call("GET", "/left") == []
    await shop.call("POST", f"/left/{CLINIC}/delete", 404, json={"confirm": "مسح"})  # it is on
    await shop.save(("inventory", False))  # the clinic needs it
    left = await shop.call("GET", "/left")
    assert [(x["module"], x["deleted"]) for x in left] == [(CLINIC, False)], "what a general module recorded always stays"
    assert (left[0]["name"], left[0]["name_en"]) == ("العيادة", "Clinic")
    assert left[0]["records"][0] == {"name": "المرضى", "name_en": "Patients", "many": 1}, "what deleting it deletes, by kind"
    await shop.call("POST", "/left/inventory/delete", 404, json={"confirm": "مسح"})
    refused = await shop.call("POST", f"/left/{CLINIC}/delete", 422, json={"confirm": "ok"})
    assert "مسح" in refused["detail"] and await shop.count("clinic_patients") == 1
    products = await shop.count("products")
    left = await shop.call("POST", f"/left/{CLINIC}/delete", json={"confirm": " Delete "})
    assert [(x["module"], x["deleted"], x["records"]) for x in left] == [(CLINIC, True, [])]
    assert await shop.count("clinic_patients") == 0 and await shop.count("products") == products
    copy = json.loads(gzip.decompress(await shop.call("GET", f"/left/{left[0]['id']}/copy")))
    assert len(copy["tables"]["clinic_patients"]) == 1
    # The clinic's own log went with the rest: who deleted it, what and how many stay on «مين عمل إيه».
    row = await shop.deleting("ar")
    assert row["who"] == "manager" and (row["what"], row["change"]["now"]["text"]) == ("مسح بيانات جزء مقفول", "العيادة")
    went = {d["name"]: d["now"]["text"] for d in row["details"]}
    assert went["المرضى"] == "1" and went["الجزء"] == "العيادة" and list(went)[:2] == ["الجزء", "المرضى"]
    assert int(went["سجل مين فتح ملفات المرضى"]) == len(copy["tables"]["clinic_access_log"]) == 1
    row = await shop.deleting("en")
    assert (row["what"], row["change"]["now"]["text"], row["details"][1]) == (
        "Deleted the data of a part that is off", "Clinic", {**row["details"][1], "name": "Patients", "now": {"text": "1", "money": False, "bad": False}})


async def test_what_a_change_of_activity_deletes_leaves_its_line_too():
    from app.platform.tenancy.activity_change import ActivityChange, apply

    shop = await _shop("inventory", CLINIC)
    await shop.sql("UPDATE tenants SET sector = 'healthcare' WHERE id = :t")
    await shop.patient()
    async with AsyncSessionLocal() as db:
        change = ActivityChange(tenant_id=shop.tid, from_activity="healthcare", to_activity="retail", data_mode="delete", status="requested")
        await apply(db, change, await db.get(Tenant, shop.tid), None)
    row = await shop.deleting("ar")
    assert await shop.count("clinic_patients") == 0
    assert (row["who"], row["change"]["now"]["text"], row["details"][1]["name"], row["details"][1]["now"]["text"]) == ("ميزان", "العيادة", "المرضى", "1")


async def test_the_page_is_named_after_its_parts_on_the_settings_front_page():
    from app.platform.marketplace.settings import now

    shop = await _shop("inventory", "repairs", "accounting")
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, shop.tid)
        assert (await now(db))["work"] == ("المخزون، الصيانة، المحاسبة", "Stock, Repairs, Accounting")


async def test_the_catalogue_calls_the_shops_activity_by_its_own_name():
    shop = await _shop("core")
    for sector, name in (("electronics", "Repair & electronics shop"), ("dental", "Dental clinic"), ("paint", "Paints"), ("general", None)):
        await shop.sql("UPDATE tenants SET sector = :s WHERE id = :t", s=sector)
        activity = (await shop.call("GET"))["activity"]
        assert (activity and activity["name_en"]) == name, sector
