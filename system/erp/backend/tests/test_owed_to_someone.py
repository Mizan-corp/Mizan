"""An amount owed to someone, made by a module: a doctor's share of a visit, a courier's fee.

It raises what we owe him and is an expense of the day and branch it belongs to, once, the same with
accounting on or off; no money moves until he is paid as suppliers are (purchases/owed.py).
"""
import asyncio
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.activities.general.modules.finance.services.categories import Category
from app.activities.general.modules.purchases import owed
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.clock import current_month, today
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_accounting_ledger import _balances, _lines
from tests.test_money_before_bill import _do, _refused
from tests.test_record_sale import _another_user
from tests.test_reporting import _auth
from tests.test_ready_finance import _client, _one, _sql, _ws, pytestmark  # noqa: F401

D = Decimal
SHARE = Category("clinic.doctor_fees", "نصيب الدكاترة")
VISIT, OTHER = uuid.uuid4(), uuid.uuid4()


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _person(env, name, **kw) -> uuid.UUID:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        out = await owed.save_person(s, name, **kw)
        await s.commit()
        return out


async def _shop(accounting=False) -> dict:
    env = await _ws(accounting=accounting)
    env["doctor_id"] = await _person(env, "د. سامي فؤاد", phone="01001112223")
    return env


async def _owe(env, amount, record=VISIT, person=None, **kw):
    kw = {"module": "clinic", "record": record, "on": today(), "category": SHARE, "branch": env["warehouse_id"], "note": "نصيبه من كشف منى علي", **kw}
    return await _do(env, owed.owe, person or env["doctor_id"], D(str(amount)), **kw)


async def _balance(env, person=None) -> Decimal:
    return await _one(env, "SELECT balance FROM suppliers WHERE id = :s", s=person or env["doctor_id"])


async def _get(env, path, who="admin", status=200, **params):
    async with _client() as c:
        r = await c.get(path, params=params, headers=env["h"][who])
    assert r.status_code == status, f"{path}: {r.status_code} {r.text}"
    return r.json()


async def _profit(env, on: date, branch=None) -> tuple[Decimal, Decimal]:
    body = await _get(env, "/reports/profit", from_date=on.isoformat(), to_date=on.isoformat(), **({"warehouse_id": str(branch)} if branch else {}))
    return D(str(body["total_expenses"])), D(str(body["net_profit"]))


async def _close_month(env, month: str) -> None:
    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')", t=env["tenant_id"], m=month)


async def _pay(env, amount, person=None, status=201):
    async with _client() as c:
        r = await c.post(f"/suppliers/{person or env['doctor_id']}/transactions", headers=env["h"]["admin"],
                         json={"amount": str(amount), "type": "credit", "safe_id": str(env["safe_id"])})
    assert r.status_code == status, r.text


# ── The line ───────────────────────────────────────────────

async def test_it_raises_what_we_owe_him_and_no_money_moves():
    env = await _shop(accounting=True)
    safe = await _one(env, "SELECT balance FROM safes WHERE id = :s", s=env["safe_id"])
    line = await _owe(env, 120)

    assert line.day == today() and not line.already
    assert await _balance(env) == D("120")
    assert await _one(env, "SELECT balance FROM safes WHERE id = :s", s=env["safe_id"]) == safe
    cost, due = await _lines("supplier_tx", line.id)
    assert cost == ("other_expenses", D("120"), D("0"), None)
    assert due[:3] == ("payables", D("0"), D("120")) and due[3] == env["doctor_id"]
    assert await _one(env, "SELECT warehouse_id FROM acc_entries WHERE source_id = :i", i=line.id) == env["warehouse_id"]

    row = (await _get(env, f"/suppliers/{env['doctor_id']}/ledger"))["items"]
    assert [(r["type"], D(str(r["amount"])), r["notes"]) for r in row] == [("debit", D("120"), "نصيبه من كشف منى علي")]
    assert await _one(env, "SELECT count(*) FROM audit_log WHERE action_type = 'owe' AND entity_id = :i", i=str(env["doctor_id"])) == 1


async def test_one_record_is_one_line():
    env = await _shop()
    first = await _owe(env, 120)
    again = await _owe(env, 120)
    assert again.id == first.id and again.already and again.day == first.day
    await _refused(_owe(env, 130), 409, "120.00")
    other = await _person(env, "د. هدى")
    await _refused(_owe(env, 120, person=other), 409)
    assert await _balance(env) == D("120") and await _balance(env, other) == 0
    # The same call late, once that month is closed and the branch stopped, still gets its line.
    await _close_month(env, current_month())
    await _sql(env, "UPDATE warehouses SET is_active = false WHERE id = :w", w=env["warehouse_id"])
    assert (await _owe(env, 120)).id == first.id


async def test_twice_at_the_same_moment_is_one_line():
    env = await _shop()
    lines = await asyncio.gather(*(_owe(env, 120) for _ in range(5)))
    assert len({ln.id for ln in lines}) == 1 and sum(not ln.already for ln in lines) == 1
    assert await _balance(env) == D("120")

    other = await _person(env, "د. هدى")
    got = await asyncio.gather(_owe(env, 50, record=OTHER), _owe(env, 50, record=OTHER, person=other), return_exceptions=True)
    assert sorted(getattr(g, "status_code", 200) for g in got) == [200, 409]
    assert {await _balance(env), await _balance(env, other)} in ({D("170"), D("0")}, {D("120"), D("50")})


async def test_nothing_is_left_when_the_caller_fails_after():
    env = await _shop(accounting=True)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        from app.activities.general.modules.sales.services import checks

        await owed.owe(s, env["doctor_id"], D("120"), await checks.load_actor(s, env["cashier_id"]), module="clinic", record=VISIT,
                       on=today(), category=SHARE, branch=env["warehouse_id"], note="نصيبه")
        await s.rollback()
    assert await _balance(env) == 0
    assert await _one(env, "SELECT count(*) FROM supplier_transactions WHERE tenant_id = :t", t=env["tenant_id"]) == 0
    assert await _one(env, "SELECT count(*) FROM acc_entries WHERE tenant_id = :t AND source_type = 'supplier_tx'", t=env["tenant_id"]) == 0


async def test_what_it_refuses():
    env = await _shop()
    await _refused(_owe(env, 0), 400)
    await _refused(_owe(env, "0.004"), 400)
    await _refused(_owe(env, 10, on=today() + timedelta(days=1)), 400)
    await _refused(_owe(env, 10, person=uuid.uuid4()), 404)
    await _refused(_owe(env, 10, branch=uuid.uuid4()), 404)
    assert await _balance(env) == 0


async def test_less_can_be_owed_down_to_him_owing_us():
    got = []
    for accounting in (True, False):
        env = await _shop(accounting=accounting)
        await _owe(env, 120)
        back = await _owe(env, -200, record=OTHER, note="مرتجع كشف منى علي")
        assert await _balance(env) == D("-80")
        rows = (await _get(env, f"/suppliers/{env['doctor_id']}/ledger"))["items"]
        assert [(r["type"], D(str(r["amount"])), D(str(r["balance"]))) for r in rows] == [("debit", D("120"), D("120")), ("credit", D("200"), D("-80"))]
        assert (await _owe(env, -200, record=OTHER)).id == back.id
        await _refused(_owe(env, 200, record=OTHER), 409)
        flow = await _get(env, "/reports/cash-flow", from_date=today().isoformat(), to_date=today().isoformat())
        assert D(str(flow["total_out"])) == 0, "nobody was paid"
        got.append(await _profit(env, today()))
    assert got == [(D("-80"), D("80"))] * 2


# ── The day and the branch ─────────────────────────────────

async def test_it_is_an_expense_of_its_day_and_branch_with_accounting_on_and_off():
    earlier = today() - timedelta(days=1)
    got = []
    for accounting in (True, False):
        env = await _shop(accounting=accounting)
        line = await _owe(env, 120, on=earlier)
        assert line.day == earlier
        got.append([await _profit(env, earlier), await _profit(env, today()), await _profit(env, earlier, env["warehouse_id"]),
                    await _profit(env, earlier, env["warehouse2_id"])])
        dates = await _get(env, f"/suppliers/{env['doctor_id']}/ledger")
        assert dates["items"][0]["date"][:10] == earlier.isoformat()
        months = await _get(env, "/reports/ledger/periodic", period="monthly")
        assert sum(D(str(m["expenses"])) for m in months) == D("120")
    assert got[0] == got[1] == [(D("120"), D("-120")), (D("0"), D("0")), (D("120"), D("-120")), (D("0"), D("0"))]


async def test_in_a_closed_month_it_goes_on_the_first_open_day():
    for accounting in (True, False):
        env = await _shop(accounting=accounting)
        this = today().replace(day=1)
        before = (this - timedelta(days=1)).replace(day=1)
        two = (before - timedelta(days=1)).replace(day=1)
        await _close_month(env, two.strftime("%Y-%m"))
        line = await _owe(env, 120, on=two + timedelta(days=9))
        assert line.day == before, "the month after it is open"
        await _close_month(env, before.strftime("%Y-%m"))
        later = await _owe(env, 50, on=two + timedelta(days=9), record=OTHER)
        assert later.day == this
        assert (await _profit(env, before))[0] == D("120") and (await _profit(env, this))[0] == D("50")
        notes = await _one(env, "SELECT notes FROM supplier_transactions WHERE id = :i", i=later.id)
        assert notes.startswith("نصيبه من كشف منى علي") and (two + timedelta(days=9)).strftime("%d/%m/%Y") in notes


async def test_no_open_day_refuses_like_any_other_money():
    env = await _shop()
    await _close_month(env, current_month())
    await _refused(_owe(env, 120), 400, "مغلق")


# ── Its category ───────────────────────────────────────────

async def test_its_category_is_made_once_and_found_after_the_shop_changes_it():
    env = await _shop(accounting=True)
    await _owe(env, 120)
    cat = await _one(env, "SELECT id FROM financial_categories WHERE key = :k AND type = 'expense' AND name = :n", k=SHARE.key, n=SHARE.name)
    account = await _one(env, "SELECT id FROM acc_accounts WHERE tenant_id = :t AND NOT is_group AND active AND type = 'expense' "
                              "AND COALESCE(role, '') <> 'other_expenses' ORDER BY code LIMIT 1", t=env["tenant_id"])
    await _sql(env, "UPDATE financial_categories SET name = 'حساب الأطباء', is_active = false, account_id = :a WHERE id = :c", a=account, c=cat)
    line = await _owe(env, 50, record=OTHER)
    assert await _one(env, "SELECT count(*) FROM financial_categories WHERE key = :k", k=SHARE.key) == 1
    assert await _one(env, "SELECT category_id FROM supplier_transactions WHERE id = :i", i=line.id) == cat
    assert await _one(env, "SELECT l.debit FROM acc_lines l JOIN acc_entries e ON e.id = l.entry_id WHERE e.source_id = :i AND l.account_id = :a",
                      i=line.id, a=account) == D("50")
    async with _client() as c:
        r = await c.delete(f"/financial-categories/{cat}", headers=env["h"]["admin"])
    assert r.status_code in (200, 204), r.text
    assert await _one(env, "SELECT count(*) FROM financial_categories WHERE id = :c", c=cat) == 1, "used: stopped, never deleted"


async def test_a_category_the_shop_already_has_by_that_name_is_used():
    env = await _shop()
    mine = await _one(env, "INSERT INTO financial_categories (tenant_id, name, type) VALUES (:t, :n, 'expense') RETURNING id", t=env["tenant_id"], n=SHARE.name)
    await asyncio.gather(_owe(env, 120), _owe(env, 50, record=OTHER))
    assert (await _sql(env, "SELECT id, key FROM financial_categories WHERE name = :n", n=SHARE.name)) == [(mine, SHARE.key)]


# ── Paying him ─────────────────────────────────────────────

async def test_he_is_paid_as_a_supplier_is():
    got = []
    for accounting in (True, False):
        env = await _shop(accounting=accounting)
        await _owe(env, 120, on=today() - timedelta(days=1))
        await _owe(env, -20, record=OTHER)
        await _pay(env, 60)
        assert await _balance(env) == D("40")
        day = {"from_date": today().isoformat(), "to_date": today().isoformat()}
        flow = await _get(env, "/reports/cash-flow", **day)
        aging = (await _get(env, "/reports/aging"))["suppliers"]
        got.append((D(str(flow["total_out"])), D(str(aging["totals"]["total"])), await _profit(env, today())))
    assert got == [(D("60"), D("40"), (D("-20"), D("20")))] * 2, "a payment isn't an expense again"


async def test_the_books_agree_with_what_he_is_owed():
    from app.activities.general.modules.accounting.services import reports

    env = await _shop(accounting=True)
    await _owe(env, 120)
    await _owe(env, -20, record=OTHER)
    await _pay(env, 60)
    assert -(await _balances())["payables"] == D("40")
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        check = next(i for i in (await reports.reconciliation(s, env["tenant_id"]))["items"] if i["key"] == "payables")
    assert check["ok"], check


# ── The person ─────────────────────────────────────────────

async def test_buying_never_offers_him_and_a_buyer_never_sees_what_he_is_owed():
    env = await _shop()
    await _owe(env, 120)
    supplier = await _one(env, "INSERT INTO suppliers (id, tenant_id, name, balance) VALUES (gen_random_uuid(), :t, 'شركة الأمل', 70) RETURNING id", t=env["tenant_id"])
    env["h"]["buyer"] = _auth(await _another_user(env, "purchases"), env["tenant_id"])
    him = str(env["doctor_id"])

    for who in ("buyer", "admin"):
        assert [s["id"] for s in (await _get(env, "/suppliers", who=who))["items"]] == [str(supplier)]
        assert D(str((await _get(env, "/suppliers/summary", who=who))["total_payables"])) == D("70")
    await _get(env, "/suppliers", who="buyer", status=403, people="true")
    await _get(env, f"/suppliers/{him}/ledger", who="buyer", status=404)

    both = (await _get(env, "/suppliers", people="true"))["items"]
    assert {s["id"]: s["type"] for s in both} == {him: "person", str(supplier): "supplier"}
    assert D(str((await _get(env, "/suppliers/summary", people="true"))["total_payables"])) == D("190")

    async with _client() as c:
        order = await c.post("/purchases", headers=env["h"]["admin"], json={
            "supplier_id": him, "warehouse_id": str(env["warehouse_id"]), "items": [{"product_id": str(env["product_id"]), "qty": 1, "unit_cost": "10"}]})
        assert order.status_code == 404, order.text
        for call in (c.put(f"/suppliers/{him}", headers=env["h"]["buyer"], json={"name": "شركة"}), c.post(f"/suppliers/{him}/deactivate", headers=env["h"]["buyer"]),
                     c.delete(f"/suppliers/{him}", headers=env["h"]["buyer"])):
            r = await call
            assert r.status_code in (404, 409), r.text
        sheet = await c.get("/export/suppliers", headers=env["h"]["buyer"])
    assert sheet.status_code == 200
    from io import BytesIO

    from openpyxl import load_workbook

    names = [row[0] for row in load_workbook(BytesIO(sheet.content)).active.iter_rows(values_only=True)]
    assert "شركة الأمل" in names and "د. سامي فؤاد" not in names
    assert await _one(env, "SELECT type || name FROM suppliers WHERE id = :s", s=env["doctor_id"]) == "personد. سامي فؤاد"


async def test_his_name_and_phone_follow_the_modules_record():
    env = await _shop()
    same = await _person(env, "د. سامي فؤاد حسن", phone="01001112224", person=env["doctor_id"])
    assert same == env["doctor_id"]
    assert (await _sql(env, "SELECT name, phone, type FROM suppliers WHERE id = :s", s=same)) == [("د. سامي فؤاد حسن", "01001112224", "person")]
    supplier = await _one(env, "INSERT INTO suppliers (id, tenant_id, name) VALUES (gen_random_uuid(), :t, 'شركة الأمل') RETURNING id", t=env["tenant_id"])
    await _refused(_person(env, "د. سامي", person=supplier), 404)


async def test_an_excel_file_of_suppliers_leaves_him_alone():
    from app.activities.general.modules.purchases.importing import SupplierImporter

    env = await _shop()
    supplier = await _one(env, "INSERT INTO suppliers (id, tenant_id, name) VALUES (gen_random_uuid(), :t, 'شركة الأمل') RETURNING id", t=env["tenant_id"])

    async def known(s, user):
        importer = SupplierImporter()
        await importer.columns(s, user)
        return set((await importer.prepare(s, user, {}, [])).records)
    assert await _do(env, known) == {supplier}


async def test_two_shops_never_see_each_others():
    first = await _shop()
    await _owe(first, 120)
    second = await _shop()
    await _refused(_owe(second, 10, person=first["doctor_id"]), 404)
    mine = await _owe(second, 30)
    assert not mine.already and await _balance(second) == D("30") and await _balance(first) == D("120")
