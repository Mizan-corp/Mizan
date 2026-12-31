"""A table paid in shares, one of its dishes returned: the table is over, so nothing is held for it again. What was on the
customer's account comes off it, and the rest leaves from one place, the returner's own open drawer first
(held.OVER_ONCE_BILLED, sales/services/sales.py `_out_of_one`)."""
import io
import uuid
from decimal import Decimal as D

import openpyxl
import pytest

from app.activities.general.modules.finance.services.accounts import DRAWER, Place
from app.activities.general.modules.sales.services import held, papers
from app.activities.general.modules.sales.services import sales as sales_service
from app.activities.general.modules.sales.services.record import Line, Payment, Source, record_sale, undo_sale
from tests.test_money_before_bill import TICKET, _do, _held, _key, _open_shift, _shift, _take
from tests.test_named_accounts import _agree, _into, _refusal, _shop, _written
from tests.test_ready_finance import _client, _one, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _another_user
from tests.test_return_from_elsewhere import _balance, _holds
from tests.test_shift_boxes import _boxes

DISH, REST = D(100), D(945)


@pytest.fixture
def over(monkeypatch):
    """The tests' module is one whose record is over once it is billed, as a table is."""
    monkeypatch.setattr(held, "OVER_ONCE_BILLED", {"repairs"})


async def _table(env, *last):
    """1,045 paid by a share in the drawer, one in the wallet and one by card, and the last with the bill: on account unless
    another way is said."""
    for n, (method, amount) in enumerate((("cash", 261), ("wallet", 261), ("card", 262))):
        await _take(env, amount, press=f"share{n}", method=method, **({} if method == "cash" else _into(env, method)))
    lines = [Line(env["product_id"], D(1), DISH), Line(env["product_id"], D(1), REST)]
    return (await _do(env, record_sale, source=Source("repairs", TICKET), request=_key("table"), lines=lines, branch=env["warehouse_id"],
                      customer=env["customer_id"], payments=list(last) or [Payment("credit")])).sale


async def _dish(env, sale, price=DISH) -> str:
    return str(await _one(env, "SELECT id FROM sale_items WHERE sale_id = :s AND unit_price = :p", s=sale.id, p=price))


async def _return(env, sale, by, *, price=DISH, qty=1, **kw):
    items = [{"line_id": await _dish(env, sale, price), "qty": D(str(qty))}]
    async def back(db, user):
        return await sales_service.partial_return_sale(db, sale.id, {"items": items}, user.id, actor=user, **kw)
    return await _do(env, back, user=by)


async def _paid_back(env, sale) -> dict:
    """What the sale's returns gave back, by where it left from."""
    rows = await _sql(env, "SELECT p.method, p.wallet_id, p.safe_id, SUM(p.amount) AS amount FROM sale_payments p JOIN sales r ON r.id = p.sale_id "
                           "WHERE p.tenant_id = :t AND r.return_of = :s GROUP BY 1, 2, 3", t=env["tenant_id"], s=sale.id)
    return {(r.method, r.wallet_id or r.safe_id): r.amount for r in rows}


async def _owes(env) -> D:
    return await _one(env, "SELECT balance FROM customers WHERE id = :c", c=env["customer_id"])


async def _seller(env) -> uuid.UUID:
    """Makes returns and nothing with money, and has the shop's drawer open."""
    user = await _another_user(env, "sales", "sales:return")
    await _sql(env, "UPDATE shifts SET cashier_id = :u WHERE id = :s", u=user, s=env["shift_id"])
    return user


async def test_the_account_first_then_the_rest_out_of_his_drawer(over):
    env = await _shop()
    sale, seller = await _table(env), await _seller(env)
    assert await _owes(env) == 261
    before = await _written(env)
    asked = await _refusal(_return(env, sale, seller))
    assert (asked.code, asked.more["about"]) == ("choose_place", {"amount": "75.02", "off_account": "24.98"})
    assert await _written(env) == before, "nothing is recorded until he picks"

    drawer = D((await _shift(env))["expected_balance"])
    await _return(env, sale, seller, out_of=DRAWER)
    shift = await _shift(env)
    assert drawer - D(shift["expected_balance"]) == D("75.02") == D(shift["returns_total"])
    assert sum(_boxes(shift).values()) == D(shift["expected_balance"])
    assert await _owes(env) == 261 - D("24.98")
    assert await _paid_back(env, sale) == {("credit", None): D("24.98"), ("cash", None): D("75.02")}
    assert (await _held(env)).total == 0 and await _one(env, "SELECT COUNT(*) FROM held_uses WHERE amount < 0") == 0, "nothing is held for a table that is over"
    assert await _one(env, "SELECT COUNT(*) FROM drawer_transactions WHERE type = 'return_'") == 1, "one movement, whichever way each share was paid"
    await _agree(env)


async def test_returns_one_after_the_other_never_give_back_more_than_was_paid(over):
    env = await _shop()
    sale, seller = await _table(env), await _seller(env)
    await _return(env, sale, seller, out_of=DRAWER)
    await _return(env, sale, seller, price=REST, qty="0.4", out_of=DRAWER)
    async def rest(db, user):
        return await sales_service.return_sale(db, sale.id, user.id, actor=user, out_of=DRAWER)
    await _do(env, rest, user=seller)
    assert await _paid_back(env, sale) == {("credit", None): 261, ("cash", None): 784}
    assert await _owes(env) == 0 and D((await _shift(env))["expected_balance"]) == 1000 + 261 - 784
    assert (await _held(env)).total == 0
    assert (await _refusal(_return(env, sale, seller, out_of=DRAWER))).status_code == 400
    await _agree(env)


async def test_a_last_share_paid_in_the_drawer_or_by_card_leaves_from_the_same_place(over):
    env = await _shop()
    sale, seller = await _table(env, Payment("card", D(200), safe_id=env["bank_id"]), Payment("cash")), await _seller(env)
    await _return(env, sale, seller, out_of=DRAWER)
    assert await _paid_back(env, sale) == {("cash", None): 100}
    assert await _one(env, "SELECT COUNT(*) FROM drawer_transactions WHERE type = 'return_'") == 1
    await _agree(env)


async def test_another_place_only_when_the_drawer_cannot_pay_or_for_who_moves_money(over):
    env = await _shop()
    sale, seller = await _table(env), await _seller(env)
    wallet, safe = _into(env, "wallet"), _into(env, "cash")
    out = Place("wallet", None, wallet["wallet_id"])
    refused = await _refusal(_return(env, sale, seller, out_of=out))
    assert (refused.status_code, refused.code) == (403, "account_not_yours") and "drawer" in refused.en
    undoes = await _another_user(env, "sales")
    refused = await _refusal(_do(env, undo_sale, Source("repairs", TICKET), user=undoes, reason="x", work_started=True, out_of=out))
    assert refused.status_code == 403

    # His drawer can't cover it: he picks another, and one that can't is refused as in any return, with nothing recorded.
    await _sql(env, "UPDATE shifts SET initial_amount = 0 WHERE id = :s", s=env["shift_id"])
    await _sql(env, "UPDATE drawer_transactions SET amount = 50 WHERE shift_id = :s AND tenant_id = :t", s=env["shift_id"], t=env["tenant_id"])
    before = await _written(env)
    refused = await _refusal(_return(env, sale, seller, out_of=DRAWER))
    assert refused.code == "account_short" and "50" not in refused.detail + refused.en, "he isn't told what is in it"
    await _holds(env, safe, 10)
    refused = await _refusal(_return(env, sale, seller, out_of=Place("cash", safe["safe_id"])))
    assert (refused.code, refused.more["about"]) == ("account_short", {"account": str(safe["safe_id"]), "amount": "75.02"})
    assert await _written(env) == before
    held_in_wallet = await _balance(env, wallet)
    await _return(env, sale, seller, out_of=out)
    assert held_in_wallet - await _balance(env, wallet) == D("75.02")


async def test_with_no_drawer_open_he_picks_another_place(over):
    env = await _shop()
    sale, returns = await _table(env), await _another_user(env, "sales", "sales:return")
    assert (await _refusal(_return(env, sale, returns, out_of=DRAWER))).code == "account_missing"
    await _return(env, sale, returns, out_of=Place("bank", env["bank_id"]))
    assert await _paid_back(env, sale) == {("credit", None): D("24.98"), ("bank", env["bank_id"]): D("75.02")}
    await _agree(env)


@pytest.mark.parametrize("enough", [True, False])
async def test_who_moves_money_picks_any_place_and_the_activity_page_says_which(over, enough):
    env = await _shop()
    sale, moves = await _table(env), await _another_user(env, "sales", "sales:return", "finance")
    await _open_shift(env, moves, "500" if enough else "10")
    await _return(env, sale, moves, out_of=Place("wallet", None, env["wallet_id"]))
    said = await _one(env, "SELECT details::jsonb FROM audit_log WHERE action_type = 'partial_return' ORDER BY created_at DESC LIMIT 1")
    assert said["out_of"] == "فودافون كاش" and ("own_drawer" in said) is enough and "paid_from" not in said
    # 100 returned, 75.02 of it out of the wallet: the amount beside the place is what left it, in the list, the row opened and the file.
    async with _client() as c:
        page = (await c.get("/audit/activity", headers=env["h"]["admin"])).json()["items"]
        file = await c.get("/audit/activity/export", headers=env["h"]["admin"])
    row = next(r for r in page if "مكان اختاره" in r["what"])
    assert [(row["change"][k]["text"].strip("\u2068\u2069"), row["change"][k].get("money", False)) for k in ("was", "now")] == [("فودافون كاش", False), ("75.02", True)]
    opened = {d["name"]: d["now"]["text"] for d in row["details"]}
    assert {k: D(opened[k]) for k in ("المبلغ", "اترد للعميل", "اتخصم من حساب العميل")} == {"المبلغ": 100, "اترد للعميل": D("75.02"), "اتخصم من حساب العميل": D("24.98")}
    assert opened.get("درجه") == ("كان فيه المبلغ، واتختار غيره" if enough else None)
    cells = next(r for r in openpyxl.load_workbook(io.BytesIO(file.content)).active.iter_rows(values_only=True) if any("مكان اختاره" in str(v) for v in r))
    at = cells.index("فودافون كاش")
    assert D(str(cells[at + 1])) == D("75.02")
    assert "اترد للعميل: 75.02" in cells[at + 2] and "اتخصم من حساب العميل: 24.98" in cells[at + 2]


async def test_the_whole_table_returned_says_what_left_the_place(over):
    env = await _shop()
    sale, moves = await _table(env), await _another_user(env, "sales", "sales:return", "finance")
    # 784 leaves the bank, and he has 800 in his drawer: less than the 1,045 returned, and enough for what goes back.
    await _open_shift(env, moves, "800")
    await _holds(env, _into(env, "card"), 5000)
    async def back(db, user):
        return await sales_service.return_sale(db, sale.id, user.id, actor=user, out_of=Place("bank", env["bank_id"]))
    await _do(env, back, user=moves)
    said = await _one(env, "SELECT details::jsonb FROM audit_log WHERE action_type = 'return' ORDER BY created_at DESC LIMIT 1")
    assert {k: D(said[k]) for k in ("amount", "paid_out", "off_account")} == {"amount": 1045, "paid_out": 784, "off_account": 261}
    assert said["own_drawer"] == "had_it"


async def test_the_return_says_one_place_and_the_customers_paper_nothing_of_the_shares(over):
    env = await _shop()
    sale, seller = await _table(env, Payment("card", safe_id=env["bank_id"])), await _seller(env)
    done = await _return(env, sale, seller, out_of=DRAWER)
    async with _client() as c:
        page = (await c.get(f"/sales/{done['sale_id']}", headers=env["h"]["admin"])).json()
    assert page["paid_by"] == [{"method": "cash", "wallet_name": None, "safe_name": None, "of_method": None, "of_account": None, "amount": "100.00"}]
    assert page["paid_before"] == 0, "nothing is held for him again"
    async def read(db, user):
        return await papers._paid_elsewhere(db, uuid.UUID(done["sale_id"]), papers.WORDS["ar"])
    assert await _do(env, read) == ""


async def test_through_the_window(over):
    env = await _shop()
    sale = await _table(env)
    items = [{"line_id": await _dish(env, sale), "qty": "1"}]
    async with _client() as c:
        async def ask(**body):
            return await c.post(f"/sales/{sale.id}/partial-return", json={"items": items, **body}, headers=env["h"]["admin"])
        r = await ask()
        assert (r.status_code, r.json()["code"], r.json()["about"]) == (400, "choose_place", {"amount": "75.02", "off_account": "24.98"})
        listed = (await c.get("/sales/page", params={"kind": "invoices"}, headers=env["h"]["admin"])).json()["items"]
        opened = (await c.get(f"/sales/{sale.id}", headers=env["h"]["admin"])).json()
        assert [s["paid_in_shares"] for s in (*listed, opened)] == [True, True], "the screen doesn't say that it stays kept for him"
        r = await ask(out_of={"method": "wallet", "wallet_id": str(env["wallet_id"])})
        assert r.status_code == 200, r.text
        r = await c.post(f"/sales/{sale.id}/return", json={"out_of": {"method": "wallet", "wallet_id": str(env["wallet_id"])}}, headers=env["h"]["admin"])
        assert r.json()["code"] == "account_short"


async def test_taking_the_whole_table_back_pays_every_share_out(over):
    env = await _shop()
    sale = await _table(env)
    undo = {"source": Source("repairs", TICKET), "reason": "اتلغى", "work_started": True}
    assert (await _refusal(_do(env, undo_sale, user=env["admin_id"], **undo))).code == "choose_place"
    await _holds(env, _into(env, "wallet"), 5000)
    await _do(env, undo_sale, user=env["admin_id"], out_of=Place("wallet", None, env["wallet_id"]), **undo)
    assert await _paid_back(env, sale) == {("credit", None): 261, ("wallet", env["wallet_id"]): 784}
    assert (await _held(env)).total == 0


async def test_a_repairs_money_is_held_again_as_before():
    env = await _shop()
    sale = await _table(env)
    async with _client() as c:
        assert (await c.get(f"/sales/{sale.id}", headers=env["h"]["admin"])).json()["paid_in_shares"] is False
    await _return(env, sale, env["cashier_id"])
    assert await _paid_back(env, sale) == {("credit", None): D("24.98"), ("held", None): D("75.02")}
    assert (await _held(env)).total == D("75.02")
    await _agree(env)


async def test_a_table_paid_in_one_go_returns_as_any_sale(over):
    env = await _shop()
    lines = [Line(env["product_id"], D(1), DISH), Line(env["product_id"], D(1), REST)]
    sale = (await _do(env, record_sale, source=Source("repairs", TICKET), request=_key("whole"), lines=lines, branch=env["warehouse_id"],
                      payments=[Payment("cash")])).sale
    await _return(env, sale, env["cashier_id"])
    assert await _paid_back(env, sale) == {("cash", None): 100}
