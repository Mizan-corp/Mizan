"""A transfer or a cheque goes into a bank account, as a card's money and a wallet's do. The till, a table's bill and a repair name
it; one that names none goes into the only one there is, and is refused otherwise. A sale a till made without a connection always goes
in: with no account to put its money in, the payment says so and is settled later."""
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest

from app.activities.general.modules.sales.services import held
from app.activities.general.modules.sales.services.record import Payment, Source
from app.platform.permissions.roles import standard_permissions
from app.platform.tenancy import clock
from tests.test_branch_of_an_account import call, shop
from tests.test_money_before_bill import TICKET, _back, _do, _key, _take
from tests.test_named_accounts import _bill, _refusal, _written
from tests.test_ready_finance import _client, _one, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_route_security_sweep import _user


async def _bank(env, name="بنك مصر", branch=None, kind="bank") -> str:
    return (await call(env, "POST", "/safes", status=201, json={"name": name, "safe_type": kind, "warehouse_id": branch and str(branch)}))["id"]


async def _till(env, who="clerk", status=200, qty=1, **paid) -> dict:
    """A sale of 100 each at the till, in the clerk's own shift."""
    if "till_shift" not in env:
        env["till_shift"] = (await call(env, "POST", "/shifts/open", who, json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": "0"}))["id"]
    return await call(env, "POST", "/sales", who, status, json={
        "warehouse_id": str(env["warehouse_id"]), "shift_id": env["till_shift"], "local_id": str(uuid.uuid4()),
        "items": [{"product_id": str(env["product_id"]), "qty": str(qty), "unit_price": "100"}], **paid})


def _offline(minutes=5) -> dict:
    return {"created_at": (clock.now() - timedelta(minutes=minutes)).isoformat(), "saved_seconds_ago": minutes * 60}


async def _in(env, safe) -> D:
    return await _one(env, "SELECT balance FROM safes WHERE id = :s", s=uuid.UUID(str(safe)))


async def _paid(env, sale: dict) -> list[tuple]:
    return [(m, a, str(s) if s else None) for m, a, s in await _sql(
        env, "SELECT method, amount, safe_id FROM sale_payments WHERE sale_id = :s ORDER BY amount DESC, method", s=uuid.UUID(sale["id"]))]


# ── The till ───────────────────────────────────────────────

@pytest.mark.parametrize("method", ["bank", "cheque"])
async def test_the_till_names_the_bank_account_and_the_money_is_in_it(method):
    env = await shop(given=False)
    cib, misr = await _bank(env, "CIB"), await _bank(env)
    sale = await _till(env, payment_method=method, safe_id=misr)
    assert await _paid(env, sale) == [(method, 100, misr)]
    assert (await _in(env, misr), await _in(env, cib)) == (100, 0)
    ref = await _sql(env, "SELECT ref_type, ref_id FROM safe_transactions WHERE safe_id = :s", s=uuid.UUID(misr))
    assert [tuple(r) for r in ref] == [("sale", uuid.UUID(sale["id"]))]


async def test_one_bill_over_two_accounts_a_cheque_and_cash():
    env = await shop(given=False)
    cib, misr = await _bank(env, "CIB"), await _bank(env)
    sale = await _till(env, qty=2, payments=[
        {"method": "bank", "amount": "90", "safe_id": misr}, {"method": "bank", "amount": "60", "safe_id": cib},
        {"method": "cheque", "amount": "30", "safe_id": misr}, {"method": "cash", "amount": "20"}])
    assert await _paid(env, sale) == [("bank", 90, misr), ("bank", 60, cib), ("cheque", 30, misr), ("cash", 20, None)]
    assert (await _in(env, misr), await _in(env, cib)) == (120, 60)
    assert {(p["method"], p["safe_id"]) for p in sale["payments"]} == {("bank", misr), ("bank", cib), ("cheque", misr), ("cash", None)}

    shift = await call(env, "GET", f"/shifts/{env['till_shift']}/summary")
    assert {(p["method"], p["safe_name"]): D(p["amount"]) for p in shift["elsewhere"]} == {
        ("bank", "بنك مصر"): 90, ("bank", "CIB"): 60, ("cheque", "بنك مصر"): 30}
    assert D(shift["expected_balance"]) == 20


async def test_a_till_that_names_none_puts_it_in_the_only_account_there_is():
    """A page open since before the till asked goes on selling."""
    env = await shop(given=False)
    there = await _bank(env, "بنك فرع ٢", env["warehouse2_id"])
    await _bank(env, "خزنة كاش", kind="permanent")
    misr = await _bank(env)
    assert await _paid(env, await _till(env, payment_method="bank")) == [("bank", 100, misr)]
    split = await _till(env, payments=[{"method": "cash", "amount": "40"}, {"method": "bank", "amount": "60"}])
    assert await _paid(env, split) == [("bank", 60, misr), ("cash", 40, None)]
    assert (await _in(env, misr), await _in(env, there)) == (160, 0)


@pytest.mark.parametrize(("accounts", "says"), [(0, "مفيش حساب بنكي"), (2, "اختار الحساب البنكي")])
async def test_with_no_account_or_several_a_transfer_that_names_none_is_refused(accounts, says):
    env = await shop(given=False)
    for n in range(accounts):
        await _bank(env, f"بنك {n}")
    await _till(env)  # the shift, and one in cash
    before = await _written(env)
    for paid in ({"payment_method": "bank"}, {"payment_method": "cheque"},
                 {"payments": [{"method": "cash", "amount": "40"}, {"method": "bank", "amount": "60"}]}):
        said = await _till(env, status=400, **paid)
        assert said["code"] == "account_missing" and says in said["detail"], said
    assert await _written(env) == before


async def test_a_cashier_is_offered_his_branchs_accounts_without_their_balances_and_may_use_no_other():
    env = await shop(given=False)
    _, there, company = [await _bank(env, *a) for a in (("هنا", env["warehouse_id"]), ("هناك", env["warehouse2_id"]), ("الشركة", None))]
    env["h"]["seller"] = await _user(env["tenant_id"], "seller", ["pos", "sales", "shifts"])
    await call(env, "PUT", f"/users/{(await call(env, 'GET', '/auth/me', 'seller'))['id']}/warehouses", json={"warehouse_ids": [str(env["warehouse_id"])]})
    rows = await call(env, "GET", "/safes", "seller", params={"branch": str(env["warehouse_id"])})
    assert [(r["name"], "balance" in r) for r in rows if r["safe_type"] == "bank"] == [("هنا", False), ("الشركة", False)]
    # Whatever the standard role of who sells or repairs: names, and no figure in the answer at all.
    for role in ("cashier", "repairs_desk", "repairs_technician"):
        env["h"][role] = await _user(env["tenant_id"], role, sorted(standard_permissions(role)))
        for path in ("/safes", "/wallets"):
            assert all("balance" not in r for r in await call(env, "GET", path, role)), (role, path)
    assert all("balance" in r for r in await call(env, "GET", "/safes"))
    assert (await _till(env, status=403, payment_method="bank", safe_id=there))["code"] == "account_elsewhere"
    for safe, code in ((str(env["safe_id"]), "account_kind"), (str(uuid.uuid4()), "account_unknown")):
        assert (await _till(env, status=404 if code == "account_unknown" else 400, payment_method="bank", safe_id=safe))["code"] == code
    await _till(env, payment_method="bank", safe_id=company)
    assert await _in(env, company) == 100


async def test_the_customers_paper_says_the_way_and_never_the_account():
    env = await shop(given=False)
    misr = await _bank(env)
    sale = await _till(env, payment_method="bank", safe_id=misr)
    async with _client() as c:
        token = (await c.post("/auth/print-token", json={}, headers=env["h"]["admin"])).json()["token"]
        for paper in ("receipt", "sale"):
            page = await c.get(f"/print/{paper}/{sale['id']}", params={"token": token})
            assert page.status_code == 200, (paper, page.text[:200])
            assert "بنك مصر" not in page.text, paper


# ── A sale made without a connection ───────────────────────

async def test_a_sale_made_offline_goes_in_whatever_its_account():
    """None there is, none it can tell between, one stopped since, one that isn't there: it goes in, and its payment names none."""
    env = await shop(given=False)
    none = await _till(env, payment_method="bank", **_offline())
    stopped = await _bank(env, "موقوف")
    await call(env, "DELETE", f"/safes/{stopped}")
    late = [await _till(env, payment_method="bank", safe_id=safe, **_offline()) for safe in (stopped, str(uuid.uuid4()), str(env["safe_id"]))]
    await _bank(env, "CIB")
    await _bank(env)
    split = await _till(env, payments=[{"method": "cash", "amount": "40"}, {"method": "cheque", "amount": "60"}], **_offline())
    for sale in (none, *late):
        assert await _paid(env, sale) == [("bank", 100, None)]
    assert await _paid(env, split) == [("cheque", 60, None), ("cash", 40, None)]
    assert await _one(env, "SELECT COUNT(*) FROM safe_transactions WHERE tx_type = 'deposit' AND ref_type = 'sale'") == 0


async def test_a_sale_made_offline_is_in_its_account_from_when_it_was_made():
    """In the one it names, though its branch changed since; in the only one, when it names none."""
    env = await shop(given=False)
    misr = await _bank(env, branch=env["warehouse2_id"])
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '2 hours' WHERE tenant_id = :t", t=env["tenant_id"])
    named = await _till(env, payment_method="bank", safe_id=misr, **_offline())
    assert await _paid(env, named) == [("bank", 100, misr)]
    await call(env, "PUT", f"/safes/{misr}", json={"warehouse_id": None})
    await _till(env, payment_method="bank", **_offline())
    assert await _in(env, misr) == 200
    same = await _sql(env, "SELECT t.created_at = p.created_at FROM safe_transactions t JOIN sale_payments p ON p.sale_id = t.ref_id WHERE t.safe_id = :s",
                      s=uuid.UUID(misr))
    assert [r[0] for r in same] == [True, True]


# ── A module's bill, and money before it ───────────────────

@pytest.mark.parametrize("by", ["bill", "deposit"])
async def test_a_modules_transfer_with_no_account_is_refused_and_the_only_one_takes_it(by):
    env = await shop(given=False)

    async def take(**kw):
        if by == "bill":
            return await _bill(env, Payment("bank"), **kw)
        return await _take(env, 100, method="bank", **kw)

    before = await _written(env)
    no = await _refusal(take())
    assert (no.status_code, no.code) == (400, "account_missing") and "مفيش حساب بنكي" in no.detail and no.en
    assert await _written(env) == before

    misr = await _bank(env)
    await take()
    assert await _in(env, misr) == 100
    if by == "deposit":  # the same press again, its first answer lost
        await _bank(env, "CIB")
        assert (await take()).safe_id == uuid.UUID(misr)
        assert await _in(env, misr) == 100


async def test_a_deposit_corrected_to_a_transfer_is_in_the_only_account():
    env = await shop(given=False)
    misr = await _bank(env)
    wrong = await _take(env, 100)

    async def fix():
        return await _do(env, held.correct_payment, Source("repairs", TICKET), wrong.id, reason="بنك مش كاش", request=_key("fix"), amount=D(100), method="bank")

    assert (await fix()).safe_id == uuid.UUID(misr)
    await _bank(env, "CIB")
    assert (await fix()).safe_id == uuid.UUID(misr), "the same press again"
    assert await _in(env, misr) == 100


# ── Going back ─────────────────────────────────────────────

async def test_a_transfer_goes_back_out_of_the_account_it_went_into():
    env = await shop(given=False)
    misr = await _bank(env)
    sale = await _till(env, payment_method="bank", safe_id=misr)
    await call(env, "POST", f"/sales/{sale['id']}/return")
    assert await _in(env, misr) == 0


async def test_money_taken_before_with_no_account_still_goes_back():
    """Recorded by an older release: its return names no account either, and moves none."""
    env = await shop(given=False)
    misr = await _bank(env)
    sale = await _till(env, payment_method="bank", safe_id=misr)
    payment = await _take(env, 50, method="bank")
    for table in ("sale_payments", "held_payments"):
        await _sql(env, f"UPDATE {table} SET safe_id = NULL WHERE tenant_id = :t", t=env["tenant_id"])  # noqa: S608
    await _sql(env, "UPDATE safes SET balance = 0 WHERE id = :s AND tenant_id = :t", s=uuid.UUID(misr), t=env["tenant_id"])
    await call(env, "POST", f"/sales/{sale['id']}/return")
    await _back(env, 50, payments=[payment.id], user=env["users"]["admin"])
    assert await _in(env, misr) == 0


async def test_a_module_may_name_the_account_as_before():
    env = await shop(given=False)
    misr = await _bank(env)
    await _bank(env, "CIB")
    done = await _bill(env, Payment("bank", safe_id=uuid.UUID(misr)))
    assert done.payments == [Payment("bank", D(100), None, uuid.UUID(misr))]
