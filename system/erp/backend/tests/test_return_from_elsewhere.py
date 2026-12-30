"""A return isn't stuck because the safe, bank account or wallet its money went into is empty or stopped: the person picks
another one, or the drawer of his own open shift, and the return keeps where the money came in and where it left
(finance/services/accounts.py `stuck`, sales/services/sales.py `_other_places`)."""
import uuid
from decimal import Decimal as D

import pytest

from app.activities.general.modules.finance.services.accounts import DRAWER, Place
from app.activities.general.modules.sales.services import papers
from app.activities.general.modules.sales.services import sales as sales_service
from app.activities.general.modules.sales.services.record import Line, Payment, Source, record_sale, undo_sale
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import bind_tenant
from tests.test_money_before_bill import TICKET, _back, _do, _held, _open_shift, _reports
from tests.test_named_accounts import _account, _agree, _bill, _drawer, _in, _into, _refusal, _shop, _written
from tests.test_ready_finance import _client, _one, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _another_user


async def _holds(env, where: dict, amount: int, active=True) -> None:
    """What a safe or a wallet holds from now on, by a movement the books know nothing of."""
    table, one = ("payment_wallets", where["wallet_id"]) if "wallet_id" in where else ("safes", where["safe_id"])
    await _sql(env, f"UPDATE {table} SET balance = :a, is_active = :on WHERE id = :i", a=D(amount), on=active, i=one)  # noqa: S608


async def _balance(env, where: dict) -> D:
    table, one = ("payment_wallets", where["wallet_id"]) if "wallet_id" in where else ("safes", where["safe_id"])
    return await _one(env, f"SELECT balance FROM {table} WHERE id = :i", i=one)  # noqa: S608


async def _sold(env, method="cash", price="350", **kw):
    return (await _bill(env, Payment(method, **_into(env, method)), price=price, user=env["admin_id"], **kw)).sale


async def _ask(env, sale, path="return", who="admin", **body):
    async with _client() as c:
        return await c.post(f"/sales/{sale.id}/{path}", json=body, headers=env["h"][who])


def _from(env, account: dict, method: str, **where) -> list[dict]:
    return [{"account": str(next(iter(account.values()))), "method": method, **{k: str(v) for k, v in where.items()}}]


async def _undo(env, user, **instead):
    return await _do(env, undo_sale, Source("repairs", TICKET), user=user, reason="اتلغى", work_started=True, **instead)


@pytest.mark.parametrize("active", [True, False], ids=["short", "stopped"])
async def test_a_return_its_safe_cannot_pay_comes_out_of_the_one_picked(active):
    env = await _shop()
    sale, safe, wallet = await _sold(env), _into(env, "cash"), _into(env, "wallet")
    await _holds(env, safe, 120 if active else 900, active)
    await _holds(env, wallet, 400)

    r = await _ask(env, sale)
    assert (r.status_code, r.json()["code"], r.json()["about"]) == (
        400, "account_short" if active else "account_stopped", {"account": str(env["safe_id"]), "amount": "350.00"})
    assert "اختار مكان تاني" in r.json()["detail"] and "Choose another place" in r.json()["detail_en"]

    r = await _ask(env, sale, instead=_from(env, safe, "wallet", **wallet))
    assert r.status_code == 200, r.text
    assert (await _balance(env, safe), await _balance(env, wallet)) == (120 if active else 900, 50)
    row, = await _sql(env, "SELECT method, amount, wallet_id, safe_id, of_method, of_wallet_id, of_safe_id FROM sale_payments WHERE sale_id = :r", r=uuid.UUID(r.json()["sale_id"]))
    assert tuple(row) == ("wallet", D("350.00"), env["wallet_id"], None, "cash", None, env["safe_id"])


async def test_in_the_books_it_leaves_the_place_picked():
    env = await _shop()
    sale = await _sold(env, "card", price="100")
    await _in(env, "wallet", 300, by="sale", user=env["admin_id"], record=uuid.uuid4())
    await _sql(env, "UPDATE safes SET is_active = false WHERE id = :s", s=env["bank_id"])
    r = await _ask(env, sale, instead=_from(env, _into(env, "card"), "wallet", **_into(env, "wallet")))
    assert r.status_code == 200, r.text
    assert (await _account(env, _into(env, "card")), await _account(env, _into(env, "wallet"))) == ((100, 100), (200, 200))
    await _agree(env)
    _, flow = await _reports(env)
    assert D(str(flow["net_cash_flow"])) == 300


async def test_the_next_return_of_the_same_sale_knows_what_is_left_of_each_payment():
    """300 into a safe: 100 comes back out of a wallet while the safe is stopped, then the other 200 out of the safe. Nothing twice."""
    env = await _shop()
    safe, wallet = _into(env, "cash"), _into(env, "wallet")
    sale = (await _do(env, record_sale, source=Source("repairs", TICKET), request=uuid.uuid4(), user=env["admin_id"], branch=env["warehouse_id"], shift_needed=False,
                      lines=[Line(env["product_id"], D(3), D(100))], payments=[Payment("cash", **safe)])).sale
    await _holds(env, safe, 1300, False)
    await _holds(env, wallet, 500)
    r = await _ask(env, sale, "partial-return", items=[{"product_id": str(env["product_id"]), "qty": 1}], instead=_from(env, safe, "wallet", **wallet))
    assert r.status_code == 200, r.text
    await _holds(env, safe, 1300)
    r = await _ask(env, sale)
    assert r.status_code == 200, r.text
    assert (await _balance(env, safe), await _balance(env, wallet)) == (1100, 400)
    assert await _one(env, "SELECT SUM(p.amount) FROM sale_payments p JOIN sales s ON s.id = p.sale_id WHERE s.return_of = :s", s=sale.id) == 300


async def test_out_of_his_own_open_drawer_never_below_what_is_in_it():
    env = await _shop()
    sale, safe = await _sold(env), _into(env, "cash")
    await _holds(env, safe, 0)
    drawer = {safe["safe_id"]: DRAWER}
    refused = await _refusal(_undo(env, env["admin_id"], instead=drawer))
    assert refused.code == "account_missing", "his shift is open in another branch"

    seller = env["cashier_id"]
    await _sql(env, "UPDATE users SET is_manager = true WHERE id = :u", u=seller)
    await _sql(env, "UPDATE shifts SET initial_amount = 200 WHERE id = :s", s=env["shift_id"])
    refused = await _refusal(_undo(env, seller, instead=drawer))
    assert refused.code == "account_short"
    await _sql(env, "UPDATE shifts SET initial_amount = 1000 WHERE id = :s", s=env["shift_id"])
    before = await _drawer(env)
    await _undo(env, seller, instead=drawer)
    assert await _drawer(env) - before == -350 and await _balance(env, safe) == 0
    assert await _one(env, "SELECT returned.payment_method FROM sales returned WHERE return_of = :s", s=sale.id) == "cash"


@pytest.mark.parametrize("method", ["cash", "card", "wallet"])
async def test_what_is_in_a_place_is_said_only_to_who_sees_balances(method):
    """In the return's refusal, a cancel's, money given back before a bill, the list of places and his own drawer's."""
    env = await _shop()
    where, deposit = _into(env, method), uuid.uuid4()
    await _sold(env, method)
    await _in(env, method, 200, record=deposit, user=env["admin_id"])
    plain = await _sold(env, method, price="250", record=uuid.uuid4())
    await _sql(env, "UPDATE sales SET from_module = NULL, from_record = NULL, from_part = NULL WHERE id = :s", s=plain.id)
    await _holds(env, where, 123)
    sells, counts = await _another_user(env, "sales", "sales:return"), await _another_user(env, "sales", "sales:return", "finance")
    for user in (sells, counts):
        await _open_shift(env, user, "47")

    async def said(user) -> list:
        return [await _refusal(call) for call in (
            _undo(env, user), _undo(env, user, instead={next(iter(where.values())): DRAWER}), _cancel(env, plain, user), _back(env, user=user, record=deposit))]

    for refused in await said(sells):
        words = refused.detail + refused.en
        assert refused.code == "account_short" and "كفاية للمرتجع ده" in refused.detail and "doesn’t have enough for this return" in refused.en
        assert not any(figure in words for figure in ("123", "47", "350", "250", "200")), words
    for refused, holds in zip(await said(counts), ("123.00", "47.00", "123.00", "123.00"), strict=True):
        assert holds in refused.detail and holds in refused.en

    places = await _do(env, sales_service.places_to_return_from, env["warehouse_id"], user=sells)
    assert len(places["accounts"]) >= 3 and {a["balance"] for a in places["accounts"]} == {None} and places["drawer"] == {"cash": None}
    places = await _do(env, sales_service.places_to_return_from, env["warehouse_id"], user=counts)
    assert "123.00" in {a["balance"] for a in places["accounts"]} and places["drawer"] == {"cash": "47.00"}


async def test_who_cannot_move_money_is_told_to_ask_a_manager():
    env = await _shop()
    await _sold(env)
    reads = await _another_user(env, "sales", "sales:return", "reports")
    for active, ar, en in ((True, "اطلب من المدير يحوّل الفرق", "ask a manager to move the difference"), (False, "اطلب من المدير يشغّلها", "ask a manager to turn it on")):
        await _holds(env, _into(env, "cash"), 123, active)
        refused = await _refusal(_undo(env, reads))
        assert ar in refused.detail and en in refused.en and ("123.00" in refused.detail) is active, "who has the reports sees what is in it"


async def test_who_may_and_when():
    """With the money there, another place is a choice for who has `finance`. When it isn't, who makes returns may pick; who
    may only undo his own sale may not."""
    env = await _shop()
    await _sold(env)
    safe, wallet = _into(env, "cash"), _into(env, "wallet")
    await _holds(env, wallet, 500)
    returns, sells = await _another_user(env, "sales", "sales:return"), await _another_user(env, "sales")
    elsewhere = {"instead": {safe["safe_id"]: Place("wallet", None, wallet["wallet_id"])}}
    refused = await _refusal(_undo(env, returns, **elsewhere))
    assert (refused.status_code, refused.code) == (403, "account_not_yours"), "the safe has it"
    await _holds(env, safe, 10)
    assert (await _refusal(_undo(env, sells, **elsewhere))).status_code == 403
    await _undo(env, returns, **elsewhere)
    assert (await _balance(env, safe), await _balance(env, wallet)) == (10, 150)


async def test_the_place_picked_is_checked_like_any_other():
    env = await _shop()
    sale, safe = await _sold(env), _into(env, "cash")
    await _holds(env, safe, 0)
    await _holds(env, _into(env, "wallet"), 100)
    await _sql(env, "UPDATE safes SET is_active = false WHERE id = :s", s=env["bank_id"])
    before = await _written(env)
    for instead, code in ((_from(env, safe, "bank", safe_id=env["bank_id"]), "account_stopped"), (_from(env, safe, "bank"), "account_missing"),
                          (_from(env, safe, "cash", safe_id=uuid.uuid4()), "account_unknown"), (_from(env, safe, "wallet", **_into(env, "wallet")), "account_short"),
                          (_from(env, safe, "cash", safe_id=env["safe_id"]), "account_short"),
                          (_from(env, {"x": uuid.uuid4()}, "wallet", **_into(env, "wallet")), "account_unknown")):
        r = await _ask(env, sale, instead=instead)
        assert (r.status_code, r.json().get("code")) == (404 if code == "account_unknown" and instead[0]["account"] == str(env["safe_id"]) else 400, code), instead
    assert (await _ask(env, sale, instead=[{"account": str(env["safe_id"]), "method": "card", "safe_id": str(env["bank_id"])}])).status_code == 422
    assert await _written(env) == before


async def test_a_stopped_wallet_no_longer_pays_by_itself():
    env = await _shop()
    sale, wallet, safe = await _sold(env, "wallet"), _into(env, "wallet"), _into(env, "cash")
    await _holds(env, wallet, 350, False)
    r = await _ask(env, sale)
    assert (r.status_code, r.json()["code"], r.json()["about"]["account"]) == (400, "account_stopped", str(env["wallet_id"]))
    assert (await _ask(env, sale, instead=_from(env, wallet, "cash", **safe))).status_code == 200
    assert (await _balance(env, wallet), await _balance(env, safe)) == (350, 650)


async def test_an_invoice_that_cannot_be_cancelled_is_returned_instead():
    env = await _shop()
    sale = await _sold(env)
    await _sql(env, "UPDATE sales SET from_module = NULL, from_record = NULL, from_part = NULL WHERE id = :s", s=sale.id)
    await _holds(env, _into(env, "cash"), 0)
    refused = await _refusal(_cancel(env, sale))
    assert refused.code == "account_short" and "اعمل لها مرتجع" in refused.detail and "Return it instead" in refused.en


async def _cancel(env, sale, user=None):
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        return await sales_service.cancel_sale(s, sale.id, user or env["admin_id"])


async def test_what_is_held_before_a_bill_follows_the_same_rule():
    env = await _shop()
    await _in(env, "cash", 100, user=env["admin_id"])
    safe, wallet = _into(env, "cash"), _into(env, "wallet")
    await _holds(env, wallet, 500)
    returns, to = await _another_user(env, "sales", "sales:return"), Place("wallet", None, wallet["wallet_id"])
    assert (await _refusal(_back(env, 100, user=returns, to=to))).code == "account_not_yours"
    await _holds(env, safe, 40)
    await _back(env, 100, press="stuck", user=returns, to=to)
    said = await _one(env, "SELECT details::jsonb FROM audit_log WHERE action_type = 'give_back' ORDER BY created_at DESC LIMIT 1")
    assert (said["paid_from"], "first_place" in said) == ("فودافون كاش", False)
    assert (await _balance(env, safe), await _balance(env, wallet), (await _held(env)).total) == (40, 400, 0)


async def test_the_return_and_the_activity_page_say_where_it_came_in_and_where_it_left():
    env = await _shop()
    sale, safe, wallet = await _sold(env), _into(env, "cash"), _into(env, "wallet")
    await _holds(env, safe, 0)
    await _holds(env, wallet, 500)
    done = (await _ask(env, sale, instead=_from(env, safe, "wallet", **wallet))).json()
    name = await _one(env, "SELECT name FROM safes WHERE id = :s", s=env["safe_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        ar, en = await papers.read(s, uuid.UUID(done["sale_id"]), "ar"), await papers.read(s, uuid.UUID(done["sale_id"]), "en")
    assert ar.ways == [("wallet", D("350.00"), "فودافون كاش")] and "الفاتورة كانت مدفوعة: كاش" in ar.notes
    assert "The invoice was paid by: Cash" in en.notes and name not in ar.notes + en.notes, "which safe is the shop's own business"
    async with _client() as c:
        paid, = (await c.get(f"/sales/{done['sale_id']}", headers=env["h"]["admin"])).json()["paid_by"]
        assert (paid["method"], paid["wallet_name"], paid["of_method"], paid["of_account"]) == ("wallet", "فودافون كاش", "cash", name)
        assert _shown(await c.get("/audit/activity", headers=env["h"]["admin"])) == (name, "فودافون كاش", False)
        # By choice, with the first place able to pay it: that is said too.
        await _holds(env, safe, 900)
        await _holds(env, wallet, 500)
        again = await _sold(env, press="s2", record=uuid.uuid4())
        assert (await _ask(env, again, instead=_from(env, safe, "wallet", **wallet))).status_code == 200
        assert _shown(await c.get("/audit/activity", headers=env["h"]["admin"])) == (name, "فودافون كاش", True)


def _shown(r) -> tuple:
    """Of the last return on the activity page: where its money came in, where it left, and whether it says the first place had it."""
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["items"] if "من مكان غير اللي دخلته" in x["what"])
    return row["change"]["was"]["text"], row["change"]["now"]["text"], "كان فيه المبلغ" in str(row)


async def test_where_a_return_can_come_out_of():
    env = await _shop()
    sale = await _sold(env)
    async with _client() as c:
        r = await c.get(f"/sales/{sale.id}/return-from", headers=env["h"]["admin"])
        assert r.status_code == 200, r.text
        assert (await c.get(f"/sales/{sale.id}/return-from", headers=env["h"]["doctor"])).status_code in (403, 404)
    said = r.json()
    assert {a["kind"] for a in said["accounts"]} == {"safe", "bank", "wallet"} and said["drawer"] is None, "his shift is in another branch"
    assert next(a for a in said["accounts"] if a["id"] == str(env["bank_id"]))["balance"] == "0.00"
