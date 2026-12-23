"""Importing customers and suppliers from Excel or CSV (ADR-019), against the database.

- Customers: contact fields (email and tax ID included), credit limit (the workspace's default when
  empty), opening balances through «تسوية الرصيد» (an «opening» adjustment, receivables against
  opening balance equity), never applied twice; matching by phone (with or without +20) or name.
- Suppliers: kind, notes, opening balances as an amount due marked as opening (payables against
  opening balance equity, not an expense); a negative opening balance is refused.
- Balances need finance (or a manager for customers); the routes need customers / purchases.
"""
import io
import json
from decimal import Decimal

import openpyxl
import pytest

from app.platform.tenancy.context import current_tenant_id
from tests.test_accounting_ledger import _lines
from tests.test_ready_finance import _client, _one, _sql, _ws, pytestmark  # noqa: F401

D = Decimal
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(list(r))
    wb.save(buf := io.BytesIO())
    return buf.getvalue()


async def post(c, path, content, headers, settings=None):
    return await c.post(path, files={"file": ("list.xlsx", content, XLSX)},
                        data={"settings": json.dumps(settings or {})}, headers=headers)


CUSTOMER_HEADERS = ["اسم العميل", "الموبايل", "Email", "العنوان", "الرقم الضريبي", "الحد الائتماني", "الرصيد الافتتاحي"]


async def test_customers_import_with_contacts_limits_and_opening_balances_in_the_ledger():
    env = await _ws(accounting=True)
    h = env["h"]
    rows = [[f"عميل {i}", 1012345600 + i, f"c{i}@shop.eg", "الدقي", f"TAX-{i}", 2000 if i % 2 else None, 100 * i]
            for i in range(1, 6)]
    rows.append(["عميل سالب", "01099999999", None, None, None, None, "-250"])
    rows.append(["عميل غلط", "01088888888", "not-an-email", None, None, None, None])
    content = xlsx(CUSTOMER_HEADERS, rows)
    async with _client() as c:
        prev = (await post(c, "/customers/import/preview", content, h["accountant"])).json()
        assert all(prev["mapping"][k] is not None for k in ("name", "phone", "email", "address", "tax_id", "credit_limit", "opening_balance"))
        assert prev["counts"] == {"rows": 7, "create": 6, "update": 0, "skip": 0, "errors": 1, "warnings": 0}
        assert "مش إيميل صحيح" in prev["issues"][0]["message"] and prev["issues"][0]["line"] == 8
        out = (await post(c, "/customers/import/run", content, h["accountant"], {"mode": "valid"})).json()
        assert out["committed"] is True and out["counts"]["created"] == 6, out
        listed = {x["name"]: x for x in (await c.get("/customers", params={"search": "عميل"}, headers=h["accountant"])).json()}
    one = listed["عميل 1"]
    assert (one["phone"], one["email"], one["tax_id"], D(str(one["balance"])), D(str(one["credit_limit"]))) == \
        ("01012345601", "c1@shop.eg", "TAX-1", D("100"), D("2000"))
    assert listed["عميل 2"]["credit_limit"] is None  # no limit given, and the workspace has no default
    assert D(str(listed["عميل سالب"]["balance"])) == D("-250")
    adj = (await _sql(env, "SELECT id, kind, amount FROM customer_adjustments WHERE customer_id = :c", c=one["id"]))[0]
    assert (adj.kind, adj.amount) == ("opening", D("100.00"))
    lines = await _lines("customer_adjustment", adj.id)
    assert [(acc, d, cr) for acc, d, cr, _ in lines] == [("receivables", D("100.00"), D("0")), ("opening_equity", D("0"), D("100.00"))]

    # Again, with the phone written another way: updated, the balance not applied twice.
    rows2 = [["عميل 1 (معدل)", "+20 101 234 5601", None, "المهندسين", None, None, 100]]
    async with _client() as c:
        out = (await post(c, "/customers/import/run", xlsx(CUSTOMER_HEADERS, rows2), h["accountant"])).json()
    assert out["counts"]["updated"] == 1 and any("اتجاهل" in i["message"] for i in out["issues"])
    row = (await _sql(env, "SELECT name, address, email, balance FROM customers WHERE id = :c", c=one["id"]))[0]
    assert (row.name, row.address, row.email, row.balance) == ("عميل 1 (معدل)", "المهندسين", "c1@shop.eg", D("100.00"))
    assert await _one(env, "SELECT count(*) FROM customer_adjustments WHERE customer_id = :c", c=one["id"]) == 1


async def test_customer_balances_need_finance_or_a_manager_and_the_route_needs_customers():
    env = await _ws()
    h = env["h"]
    content = xlsx(["الاسم", "الرصيد الافتتاحي"], [["عميل", "50"]])
    async with _client() as c:
        out = (await post(c, "/customers/import/run", content, h["cashier"])).json()
        assert out["committed"] is False and "المالية أو مدير" in out["problems"][0]["message"]
        out = (await post(c, "/customers/import/run", content, h["boss"])).json()  # a manager
        assert out["committed"] is True, out
        assert (await post(c, "/customers/import/preview", content, h["doctor"])).status_code == 403


async def test_matching_customers_by_name_and_duplicates_in_the_file():
    env = await _ws()  # has a customer named «عميل»
    content = xlsx(["الاسم", "الهاتف"], [["عميل", "0100"], ["عميل جديد", None], ["عميل جديد", None]])
    async with _client() as c:
        out = (await post(c, "/customers/import/preview", content, env["h"]["admin"], {"options": {"match_by": "name"}})).json()
    assert out["counts"]["update"] == 1 and out["counts"]["create"] == 1 and out["counts"]["errors"] == 1
    assert "متكرر في الملف (السطر 3)" in out["issues"][0]["message"]


SUPPLIER_HEADERS = ["اسم المورد", "رقم الهاتف", "البريد الإلكتروني", "الرقم الضريبي", "النوع", "ملاحظات", "الرصيد الافتتاحي"]


async def test_suppliers_import_with_opening_balances_against_equity():
    env = await _ws(accounting=True)
    h = env["h"]
    rows = [[f"مورد {i}", f"0111000000{i}", f"s{i}@sup.eg", f"T{i}", "مصنع" if i == 1 else "موزع", "يورد شهريا", 1000 * i]
            for i in range(1, 4)]
    rows.append(["مورد مدين لنا", "01119999999", None, None, None, None, "-300"])
    rows.append(["مورد نوعه غلط", "01118888888", None, None, "شيء", None, None])
    content = xlsx(SUPPLIER_HEADERS, rows)
    async with _client() as c:
        assert (await post(c, "/suppliers/import/preview", content, h["cashier"])).status_code == 403
        out = (await post(c, "/suppliers/import/run", content, h["accountant"], {"mode": "valid"})).json()
        assert out["committed"] is True and out["counts"]["created"] == 3 and out["counts"]["errors"] == 2, out
        messages = " ".join(i["message"] for i in out["issues"])
        assert "رقم موجب" in messages and "قيمة مش معروفة" in messages
        page = (await c.get("/suppliers", params={"search": "مورد"}, headers=h["accountant"])).json()
    sup = {s["name"]: s for s in page["items"]}["مورد 2"]
    assert (sup["type"], sup["email"], sup["tax_id"], D(str(sup["balance"]))) == ("distributor", "s2@sup.eg", "T2", D("2000"))
    tx = (await _sql(env, "SELECT id, type, amount, reference_doc FROM supplier_transactions WHERE supplier_id = :s", s=sup["id"]))[0]
    assert (tx.type, tx.amount, tx.reference_doc) == ("debit", D("2000.00"), "رصيد افتتاحي")
    lines = await _lines("supplier_tx", tx.id)
    assert [(acc, d, cr) for acc, d, cr, _ in lines] == [("opening_equity", D("2000.00"), D("0")), ("payables", D("0"), D("2000.00"))]
    # A second import does not add the balance again.
    async with _client() as c:
        again = (await post(c, "/suppliers/import/run", content, h["accountant"], {"mode": "valid"})).json()
    assert again["counts"]["updated"] == 3
    assert await _one(env, "SELECT balance FROM suppliers WHERE id = :s", s=sup["id"]) == D("2000.00")


async def _storekeeper(env) -> dict:
    """A user holding purchases and inventory but not finance, with a header."""
    import uuid

    from sqlalchemy import text

    from app.db.base import AsyncSessionLocal
    from app.platform.auth.models.user import User
    from app.platform.auth.security import create_access_token, hash_password
    from app.platform.permissions.roles import standard_permissions
    from tests.conftest import give_roles

    t = env["tenant_id"]
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        u = User(id=uuid.uuid4(), tenant_id=t, username=f"store_{uuid.uuid4().hex[:8]}", full_name="أمين مخزن",
                 role="storekeeper", password_hash=hash_password("Pass12345!"),
                 permissions=standard_permissions("storekeeper"), is_active=True, is_manager=False)
        s.add(u)
        await give_roles(s)
        await s.commit()
    current_tenant_id.set(t)
    return {"Authorization": "Bearer " + create_access_token({"sub": str(u.id), "role": u.role, "username": u.username, "tid": str(t)})}


async def test_supplier_balances_need_finance_and_a_hand_charge_stays_an_expense():
    env = await _ws(accounting=True)
    h = env["h"]
    store = await _storekeeper(env)
    content = xlsx(["الاسم", "الرصيد الافتتاحي"], [["مورد", "50"]])
    async with _client() as c:
        out = (await post(c, "/suppliers/import/run", content, store)).json()
        assert out["committed"] is False and "صلاحية المالية" in out["problems"][0]["message"]
        out = (await post(c, "/suppliers/import/run", xlsx(["الاسم"], [["مورد"]]), store)).json()
        assert out["committed"] is True and out["counts"]["created"] == 1
        # The supplier screen's own «مبلغ مستحق» is still an expense; email and tax ID are kept.
        sid = (await c.post("/suppliers", json={"name": "يدوي", "email": "x@y.eg", "tax_id": "9"}, headers=h["admin"])).json()["id"]
        assert (await c.post("/suppliers", json={"name": "بريد غلط", "email": "nope"}, headers=h["admin"])).status_code == 422
        r = await c.post(f"/suppliers/{sid}/transactions", json={"amount": 70, "type": "debit"}, headers=h["admin"])
        assert r.status_code == 201, r.text
    tx = await _one(env, "SELECT id FROM supplier_transactions WHERE supplier_id = :s", s=sid)
    assert sorted(acc for acc, *_ in await _lines("supplier_tx", tx)) == ["other_expenses", "payables"]
    assert await _one(env, "SELECT email FROM suppliers WHERE id = :s", s=sid) == "x@y.eg"
