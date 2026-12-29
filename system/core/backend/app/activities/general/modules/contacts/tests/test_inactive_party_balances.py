"""Stopping a customer or a supplier never settles their account (owner trial, 23 Dec 2026).

Before: /customers/summary and the supplier cards counted active parties only, so deactivating a
customer owing 150 showed receivables 0.00, and a supplier owed 300 showed payables 0.00, while the
balances (and the ledger) still had them. Now the totals count stopped parties' open balances, the
summaries say how many stopped parties still have one, the lists can show just them, and the
ledger's reconciliation and the aging report agree.
"""
from decimal import Decimal

import pytest

from app.platform.tenancy.context import current_tenant_id
from app.activities.general.modules.sales.schemas import SaleItemCreate
from tests.test_ready_finance import _client, _sale, _sql, _ws, pytestmark  # noqa: F401

D = Decimal


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def test_a_stopped_customers_balance_stays_in_the_totals_and_the_ledger_agrees():
    env = await _ws(accounting=True)
    h = env["h"]
    cid = env["customer_id"]
    await _sale(env, customer_id=cid, is_credit=True,
                items=[SaleItemCreate(product_id=env["product_id"], qty=D("1"), unit_price=D("100"))])
    async with _client() as c:
        assert (await c.put(f"/customers/{cid}/balance", json={"balance": "150"}, headers=h["accountant"])).status_code == 200
        other = (await c.post("/customers", json={"name": "عميل خالص"}, headers=h["admin"])).json()["id"]
        before = (await c.get("/customers/summary", headers=h["admin"])).json()
        assert (before["debtors"], D(str(before["total_due"])), before["total"]) == (1, D("150"), 2)
        assert (await c.post(f"/customers/{cid}/deactivate", headers=h["accountant"])).status_code == 200
        assert (await c.post(f"/customers/{other}/deactivate", headers=h["accountant"])).status_code == 200

        after = (await c.get("/customers/summary", headers=h["admin"])).json()
        assert (after["debtors"], D(str(after["total_due"])), after["total"]) == (1, D("150"), 0)
        assert (after["inactive_with_balance"], D(str(after["inactive_balance"]))) == (1, D("150"))
        listed = (await c.get("/customers", headers=h["admin"])).json()
        assert listed == []  # the list still hides stopped customers…
        owing = (await c.get("/customers", params={"inactive_with_balance": "true"}, headers=h["admin"])).json()
        assert [x["id"] for x in owing] == [str(cid)]  # …and shows the ones still owing on request

        rec = (await c.get("/accounting/reconciliation", headers=h["accountant"])).json()
        receivables = next(i for i in rec["items"] if i["key"] == "receivables")
        assert receivables["ok"] and D(str(receivables["ledger"])) == D("150"), receivables
        aging = (await c.get("/reports/aging", headers=h["accountant"])).json()
        # The aging report has the stopped customer, and the opening/adjustment part of the balance
        # beside the invoice, so its total is receivables.
        [party] = aging["customers"]["items"]
        assert party["name"] == "عميل" and D(party["total_debt"]) == D("150"), party
        assert [i["invoice"] for i in party["invoices"]][-1] == "رصيد افتتاحي وتسويات"
        assert D(aging["customers"]["totals"]["total"]) == D(str(receivables["ledger"]))


async def test_a_stopped_suppliers_balance_stays_in_the_totals_and_the_ledger_agrees():
    env = await _ws(accounting=True)
    h = env["h"]
    async with _client() as c:
        owed = (await c.post("/suppliers", json={"name": "مورد عليه"}, headers=h["admin"])).json()["id"]
        settled = (await c.post("/suppliers", json={"name": "مورد خالص"}, headers=h["admin"])).json()["id"]
        assert (await c.post(f"/suppliers/{owed}/transactions", json={"amount": 300, "type": "debit"},
                             headers=h["accountant"])).status_code == 201
        before = (await c.get("/suppliers/summary", headers=h["admin"])).json()
        assert (before["due_count"], D(str(before["total_payables"])), before["settled_count"], before["total"]) == (1, D("300"), 1, 2)
        ours = (await c.post("/suppliers", json={"name": "مورد لينا عنده"}, headers=h["admin"])).json()["id"]
        # Goods returned after they were paid for leave the account below zero.
        await _sql(env, "UPDATE suppliers SET balance = -20 WHERE id = :s", s=ours)
        paid_over = (await c.get("/suppliers/summary", headers=h["admin"])).json()
        assert (paid_over["due_count"], paid_over["settled_count"], paid_over["owes_us_count"], D(str(paid_over["owes_us"]))) == (1, 1, 1, D("20"))
        await _sql(env, "UPDATE suppliers SET balance = 0 WHERE id = :s", s=ours)
        assert (await c.post(f"/suppliers/{ours}/deactivate", headers=h["admin"])).status_code == 200
        for sid in (owed, settled):
            assert (await c.post(f"/suppliers/{sid}/deactivate", headers=h["admin"])).status_code == 200

        after = (await c.get("/suppliers/summary", headers=h["admin"])).json()
        assert (after["due_count"], D(str(after["total_payables"])), after["settled_count"], after["total"]) == (1, D("300"), 0, 0)
        assert (after["inactive_with_balance"], D(str(after["inactive_balance"]))) == (1, D("300"))
        assert (await c.get("/suppliers", headers=h["admin"])).json()["items"] == []
        owing = (await c.get("/suppliers", params={"inactive_with_balance": "true"}, headers=h["admin"])).json()["items"]
        assert [x["id"] for x in owing] == [owed]
        with_stopped = (await c.get("/suppliers/summary", params={"include_inactive": "true"}, headers=h["admin"])).json()
        assert (with_stopped["total"], with_stopped["settled_count"]) == (3, 2)

        rec = (await c.get("/accounting/reconciliation", headers=h["accountant"])).json()
        payables = next(i for i in rec["items"] if i["key"] == "payables")
        assert payables["ok"] and D(str(payables["ledger"])) == D("300"), payables
        aging = (await c.get("/reports/aging", headers=h["accountant"])).json()
        assert [p["name"] for p in aging["suppliers"]["items"]] == ["مورد عليه"]
        assert D(aging["suppliers"]["totals"]["total"]) == D(str(payables["ledger"]))
        assert (await c.get("/suppliers/summary", headers=h["cashier"])).status_code == 403


async def test_a_customer_whose_debt_is_an_opening_balance_is_in_the_aging_report():
    env = await _ws(accounting=True)
    h = env["h"]
    async with _client() as c:
        cid = (await c.post("/customers", json={"name": "رصيد افتتاحي فقط"}, headers=h["admin"])).json()["id"]
        assert (await c.put(f"/customers/{cid}/balance", json={"balance": "200"}, headers=h["accountant"])).status_code == 200
        credit = (await c.post("/customers", json={"name": "دافع مقدم"}, headers=h["admin"])).json()["id"]
        assert (await c.put(f"/customers/{credit}/balance", json={"balance": "-80"}, headers=h["accountant"])).status_code == 200
        aging = (await c.get("/reports/aging", headers=h["accountant"])).json()
        rec = (await c.get("/accounting/reconciliation", headers=h["accountant"])).json()
    [party] = aging["customers"]["items"]  # the customer paid in advance owes nothing: not listed
    assert (party["name"], party["buckets"]["0-30"]) == ("رصيد افتتاحي فقط", "200.00")
    receivables = next(i for i in rec["items"] if i["key"] == "receivables")
    assert receivables["ok"] and D(str(receivables["ledger"])) == D("120")
