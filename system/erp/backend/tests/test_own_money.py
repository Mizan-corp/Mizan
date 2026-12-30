"""The shop's own money moving is never income or an expense: cash put in or taken out of a drawer or a
safe by hand, a delivery to the safe, opening cash and a handover. Money that is income is said to be."""
import os
from decimal import Decimal as D
from uuid import UUID

import pytest

from app.platform.tenancy.clock import today
from tests.test_ready_finance import _client, _one, _sale, _sql, _ws, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _post(env: dict, path: str, who: str = "admin", **body) -> dict:
    async with _client() as c:
        r = await c.post(path, json=body, headers=env["h"][who])
    assert r.status_code in (200, 201), (path, r.text)
    return r.json()


async def _get(env: dict, path: str) -> dict:
    async with _client() as c:
        r = await c.get(path, headers=env["h"]["admin"])
    assert r.status_code == 200, (path, r.text)
    return r.json()


async def _profit(env: dict) -> tuple:
    p = await _get(env, f"/reports/profit?from_date={today()}&to_date={today()}")
    return D(p["other_income"]), D(p["total_expenses"]), D(p["net_profit"])


async def _balance(env: dict, role: str) -> D:
    return await _one(env, "SELECT COALESCE(SUM(l.debit - l.credit), 0) FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id "
                           "WHERE l.tenant_id = :t AND a.role = :r", t=env["tenant_id"], r=role)


async def _shift(env: dict, cash: str = "1000") -> str:
    """The admin's own open shift, opened with `cash`: a drawer row by hand is only its cashier's."""
    return (await _post(env, "/shifts/open", warehouse_id=str(env["warehouse2_id"]), initial_amount=cash))["id"]


@pytest.mark.parametrize("accounting", [True, False], ids=["ledger", "operations"])
async def test_the_shops_own_money_is_never_profit(accounting):
    env = await _ws(accounting)
    await _sale(env)
    before, did, shift = await _profit(env), {}, None
    safe, wallet, cashier = env["safe_id"], str(env["wallet_id"]), str(env["users"]["cashier"])

    async def after(move: str) -> None:
        now = await _profit(env)
        if now != before:
            did[move] = tuple(str(n - b) for n, b in zip(now, before, strict=True))

    shift = await _shift(env)
    await after("opening cash")
    for name, path, body in (
        ("into the drawer", f"/shifts/{shift}/transactions", {"type": "deposit", "amount": "25000"}),
        ("into a wallet at the drawer", f"/shifts/{shift}/transactions",
         {"type": "deposit", "amount": "300", "payment_method": "wallet", "wallet_id": wallet}),
        ("out of the drawer", f"/shifts/{shift}/transactions", {"type": "withdrawal", "amount": "4000"}),
        ("drawer to safe", f"/shifts/{shift}/revenue-delivery", {
            "amount": "1500", "safe_id": str(safe), "manager_id": str(env["users"]["admin"]), "manager_password": "Pass12345!"}),
        ("into a safe", f"/safes/{safe}/deposit", {"amount": "700"}),
        ("out of a safe", f"/safes/{safe}/withdraw", {"amount": "200"}),
        ("wallet to safe", "/safes/transfer", {"from_wallet_id": wallet, "to_safe_id": str(safe), "amount": "100"}),
    ):
        await _post(env, path, **body)
        await after(name)
        before = await _profit(env)
    await _sql(env, "UPDATE users SET is_manager = true, all_branches = true WHERE id = :u", u=env["users"]["cashier"])
    cash = (await _get(env, f"/shifts/{shift}/summary"))["expected_balance"]
    assert D(str(cash)) == D("20500")
    await _post(env, f"/shifts/{shift}/transfer", to_user_id=cashier, amount=str(cash))
    await after("handover")
    assert did == {}, "(other income, expenses, net profit) each one added"


@pytest.mark.parametrize("accounting", [True, False], ids=["ledger", "operations"])
async def test_money_said_to_be_income_counts_once_in_every_report(accounting):
    env = await _ws(accounting)
    shift = await _shift(env)
    for amount in ("150", "50"):
        row = await _post(env, f"/shifts/{shift}/transactions", type="deposit", amount=amount, income=True)
    assert await _sql(env, "SELECT id, name, type FROM financial_categories WHERE tenant_id = :t", t=env["tenant_id"]) == [
        (UUID(row["category_id"]), "إيرادات أخرى", "income")]  # made once, and named on the row
    assert await _profit(env) == (D("200"), D("0"), D("200"))
    await _post(env, f"/safes/{env['safe_id']}/deposit", amount="80", income=True)
    assert (await _profit(env))[0] == (D("280") if accounting else D("200"))  # the documents never saw a safe's
    async with _client() as c:
        for body in ({"type": "withdrawal"}, {"type": "deposit", "customer_id": str(env["customer_id"])}):
            r = await c.post(f"/shifts/{shift}/transactions", json={"amount": "5", "income": True, **body}, headers=env["h"]["admin"])
            assert r.status_code == 400, r.text


async def test_the_owners_account_holds_what_moved_and_the_overview_never_did():
    env = await _ws(accounting=True)
    await _sale(env)
    overview = (await _get(env, "/admin/overview"))["summary"]
    shift = await _shift(env)
    for kind, amount in (("deposit", "25000"), ("withdrawal", "4000")):
        await _post(env, f"/shifts/{shift}/transactions", type=kind, amount=amount)
    await _post(env, f"/safes/{env['safe_id']}/deposit", amount="700")
    await _post(env, f"/safes/{env['safe_id']}/withdraw", amount="200")
    assert await _balance(env, "owner_current") == D("-21500")  # the shop owes its owner what they put in
    now = (await _get(env, "/admin/overview"))["summary"]
    assert (now["total_profit"], now["total_revenue"]) == (overview["total_profit"], overview["total_revenue"])


async def test_an_entry_written_before_keeps_its_accounts_until_someone_corrects_it(monkeypatch):
    """Nothing says which old deposits were income, so none is rewritten. Cancelling one undoes the accounts it
    was posted to, and one journal entry moves the rest."""
    from app.activities.general.modules.accounting.posting import pos

    env = await _ws(accounting=True)
    shift, rows, role = await _shift(env), [], pos.role
    with monkeypatch.context() as old:
        old.setattr(pos, "role", lambda db, t, name: role(db, t, "other_income" if name == "owner_current" else name))
        for amount in ("25000", "300"):
            rows.append(await _post(env, f"/shifts/{shift}/transactions", type="deposit", amount=amount))
    await _sql(env, "DELETE FROM acc_accounts WHERE tenant_id = :t AND role = 'owner_current'", t=env["tenant_id"])  # nor had its chart one
    assert (await _profit(env))[2] == D("25300")
    async with _client() as c:
        assert (await c.delete(f"/shifts/transactions/{rows[1]['id']}", headers=env["h"]["admin"])).status_code == 204
    assert (await _profit(env))[2] == D("25000")
    await _post(env, f"/shifts/{shift}/transactions", type="deposit", amount="10")  # the chart gains it by itself
    assert ((await _profit(env))[2], await _balance(env, "owner_current")) == (D("25000"), D("-10"))

    ids = dict((await _sql(env, "SELECT role, id FROM acc_accounts WHERE tenant_id = :t AND role IN ('other_income', 'owner_current')",
                           t=env["tenant_id"])))
    draft = await _post(env, "/accounting/drafts", date=str(today()), memo="إيداعات المالك", lines=[
        {"account_id": str(ids["other_income"]), "debit": "25000"}, {"account_id": str(ids["owner_current"]), "credit": "25000"}])
    await _post(env, f"/accounting/drafts/{draft['id']}/post")
    assert ((await _profit(env))[2], await _balance(env, "owner_current")) == (D("0"), D("-25010"))
