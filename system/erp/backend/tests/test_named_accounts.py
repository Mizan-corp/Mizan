"""Money that goes into a safe, a bank account or a wallet somebody names, and comes back out of the same one.

Named, it needs no shift when the module says so; unnamed, cash is the taker's own drawer in the branch he works in. The
shift's report, the books and the papers all name the account (finance/services/accounts.py, sales/services/held.py, record.py).
"""
import re
import uuid
from decimal import Decimal as D

import pytest
from fastapi import HTTPException

from app.activities.general.modules.accounting.services import reports
from app.activities.general.modules.pos.service import compute_summary
from app.activities.general.modules.sales.services import held, papers
from app.activities.general.modules.sales.services.payment_receipt import payment_receipt
from app.activities.general.modules.sales.services.record import COD, Line, Payment, Source, record_sale, undo_sale
from app.db.base import AsyncSessionLocal
from app.platform.printing.routes import ar_egp
from app.platform.tenancy.context import bind_tenant
from tests import test_order_is_a_sale as orders
from tests.test_money_before_bill import TICKET, _back, _do, _held, _key, _open_shift, _reports, _shift, _take
from tests.test_own_money import _post
from tests.test_ready_finance import _client, _one, _sql, _ws, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _another_user

NAMED = ["cash", "bank", "card", "wallet"]
BOX = "حسابات وخزن تانية (مش في الدرج)"


def _grand_total(page: str) -> str:
    """The figure under «الإجمالي الكلي» on the printed shift."""
    return re.search(r"الإجمالي الكلي</span>\s*<span[^>]*>([^<]*)</span>", page)[1]


async def _shop(accounting=True) -> dict:
    """The ledger tests' workspace (its cashier has a shift open, with 1000 in the drawer, and its safe holds 1000), a bank
    account, and an admin with no shift."""
    env = await _ws(accounting=accounting)
    env["bank_id"] = uuid.UUID((await _post(env, "/safes", name="بنك مصر", safe_type="bank"))["id"])
    env["admin_id"] = env["users"]["admin"]
    env["other_id"] = await _open_shift({**env, "warehouse_id": env["warehouse2_id"]}, env["admin_id"], "50")
    return env


def _into(env, method) -> dict:
    return {"cash": {"safe_id": env["safe_id"]}, "wallet": {"wallet_id": env["wallet_id"]}}.get(method, {"safe_id": env["bank_id"]})


async def _account(env, where: dict) -> tuple[D, D]:
    """What a safe, a bank account or a wallet took since the start, and what its account in the books moved by."""
    kind, one = ("wallet", where["wallet_id"]) if "wallet_id" in where else ("safe", where["safe_id"])
    balance = await _one(env, f"SELECT balance FROM {'payment_wallets' if kind == 'wallet' else 'safes'} WHERE id = :i", i=one)  # noqa: S608
    return (balance - (1000 if one == env["safe_id"] else 0),
            await _one(env, "SELECT COALESCE(SUM(l.debit - l.credit), 0) FROM acc_lines l JOIN acc_money_accounts m ON m.account_id = l.account_id "
                            "AND m.tenant_id = :t WHERE l.tenant_id = :t AND m.kind = :k AND m.ref_id = :i", t=env["tenant_id"], k=kind, i=one))


async def _drawer(env) -> D:
    """What the cashier's drawer should hold, over the 1000 it opened with."""
    return D((await _shift(env))["expected_balance"]) - 1000


async def _bill(env, *payments, user=None, record=TICKET, press="s1", price="100", **kw):
    kw = {"branch": env["warehouse_id"], "shift_needed": False, **kw}
    return await _do(env, record_sale, source=Source("repairs", record), request=_key(f"{press}{record}"), user=user,
                     lines=[Line(env["product_id"], D(1), D(price))], payments=list(payments), **kw)


async def _in(env, method, amount=100, *, by="take", **kw):
    """The same money, taken before a bill or with one."""
    where = {**_into(env, method), **kw.pop("where", {})}
    if by == "sale":
        return await _bill(env, Payment(method, **where), price=str(amount), **kw)
    return await _take(env, amount, method=method, **where, shift_needed=kw.pop("shift_needed", False), **kw)


async def _refusal(call) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        await call
    return e.value


async def _written(env) -> tuple:
    return tuple([await _one(env, f"SELECT COUNT(*) FROM {t}") for t in  # noqa: S608
                  ("held_payments", "sales", "sale_payments", "drawer_transactions", "safe_transactions", "wallet_transactions")])


# ── Taking it ──────────────────────────────────────────────

@pytest.mark.parametrize("by", ["take", "sale"])
@pytest.mark.parametrize("method", NAMED)
async def test_a_named_account_takes_the_money_with_no_shift_when_the_module_says_so(method, by):
    env = await _shop()
    assert (await _refusal(_in(env, method, by=by, user=env["admin_id"], shift_needed=True))).status_code == 400
    assert await _account(env, _into(env, method)) == (0, 0)

    await _in(env, method, by=by, user=env["admin_id"])
    assert await _account(env, _into(env, method)) == (100, 100)
    assert await _one(env, "SELECT COUNT(*) FROM drawer_transactions") == 0
    assert await _one(env, f"SELECT shift_id FROM {'sales' if by == 'sale' else 'held_payments'}") is None  # noqa: S608
    assert (await _shift(env, env["other_id"]))["expected_balance"] == "50.00", "his shift in another branch isn't touched"


@pytest.mark.parametrize("by", ["take", "sale"])
async def test_cash_with_no_safe_named_needs_his_own_drawer_in_that_branch(by):
    """His shift is open in the other branch: refused, saying which branch, and nothing is written."""
    env = await _shop()
    before = await _written(env)
    no = await _refusal(_in(env, "cash", by=by, user=env["admin_id"], where={"safe_id": None}))
    assert no.status_code == 400
    assert await _one(env, "SELECT name FROM warehouses WHERE id = :w", w=env["warehouse_id"]) in no.detail
    assert "الخزنة" in no.detail, "the other way out is said"
    assert await _written(env) == before

    await _in(env, "cash", by=by, where={"safe_id": None})
    assert await _drawer(env) == 100


async def test_a_website_order_to_collect_and_a_sale_into_a_named_safe_with_no_shift_open_at_all():
    """The two sales that need no shift, in one shop: what is to be collected is in no account yet, what was paid is in the one named."""
    env = await orders._shop()
    env["cashier_id"] = await _one(env, "SELECT id FROM users WHERE username LIKE 'own%'")
    safe = uuid.UUID((await _post({**env, "h": {"admin": env["h"]}}, "/safes", name="خزنة المكتب", safe_type="permanent"))["id"])
    env["safe_id"] = None  # `_account` takes 1000 off the ledger tests' own safe
    await _sql(env, "UPDATE shifts SET status = 'closed', closed_at = now() WHERE tenant_id = :t", t=env["tenant_id"])

    _, order = await orders._completed(env)
    assert (order.shift_id, order.payment_method, order.net_total) == (None, COD, 335)
    assert (await orders._to_collect(env), await _account(env, {"safe_id": safe})) == (335, (0, 0))

    sale = (await _bill(env, Payment("cash", safe_id=safe), prices_include_vat=True)).sale
    assert (sale.shift_id, sale.payment_method, sale.paid_amount) == (None, "cash", 100)
    assert (await orders._to_collect(env), await _account(env, {"safe_id": safe})) == (335, (100, 100))
    assert await _one(env, "SELECT COUNT(*) FROM drawer_transactions") == 0

    # Neither way opens a door for the other: money to collect names no safe, and cash that names none needs a drawer.
    before = await _written(env)
    assert (await _refusal(_bill(env, Payment(COD, safe_id=safe), record=uuid.uuid4()))).code == "account_kind"
    assert (await _refusal(_bill(env, Payment("cash"), record=uuid.uuid4()))).status_code == 400
    assert (await _refusal(_bill(env, Payment("cash", safe_id=safe), record=uuid.uuid4(), shift_needed=True))).status_code == 400
    assert await _written(env) == before


async def test_cash_beside_what_is_still_to_collect_is_in_a_drawer_or_in_the_safe_it_names():
    """Part paid now, the rest on delivery. What is to collect needs no shift, and doesn't lift that from the cash beside it."""
    env = await _shop()
    now, later = Payment("cash", D(30)), Payment(COD)
    before = await _written(env)
    for needed in (True, False):
        assert (await _refusal(_bill(env, now, later, user=env["admin_id"], shift_needed=needed))).status_code == 400
    assert await _written(env) == before, "with no shift of his in this branch nothing is written"

    sale = (await _bill(env, now, later)).sale
    assert sale.shift_id == env["shift_id"] and await _drawer(env) == 30
    assert await orders._to_collect(env) == 70
    shift = await _shift(env)
    assert D(shift["wallet_total"]) == 0, "nobody has it yet: it came in nowhere"
    assert {p["method"]: D(p["total"]) for p in shift["payment_breakdown"]} == {"cash": 30, "cod": 70}

    in_safe = (await _bill(env, Payment("cash", D(30), safe_id=env["safe_id"]), later, user=env["admin_id"], record=uuid.uuid4())).sale
    assert in_safe.shift_id is None and await _account(env, {"safe_id": env["safe_id"]}) == (30, 30)
    assert (await _drawer(env), await orders._to_collect(env)) == (30, 140)

    await _do(env, undo_sale, Source("repairs", TICKET), reason="اتلغى", work_started=False)
    assert (await _drawer(env), await orders._to_collect(env)) == (0, 70), "each part goes back where it was"

    await _take(env, 30, record=(ticket := uuid.uuid4()))
    billed = (await _bill(env, later, user=env["admin_id"], record=ticket)).sale
    assert billed.shift_id is None, "a deposit was in the drawer from the day it was taken: the rest alone is to collect"
    assert (await _drawer(env), await orders._to_collect(env)) == (30, 140)


async def test_with_a_shift_open_each_is_on_its_report_and_only_unnamed_cash_is_in_its_drawer():
    env = await _shop()
    await _in(env, "cash", 5, where={"safe_id": None}, press="drawer")
    for n, method in enumerate(NAMED):
        await _in(env, method, 10 + n, press=method)
        await _in(env, method, 20 + n, by="sale", record=uuid.uuid4())
    shift = await _shift(env)
    assert D(shift["expected_balance"]) == 1005
    ways = {"cash": ("cash", None, "الخزنة"), "bank": ("bank", None, "بنك مصر"), "card": ("card", None, "بنك مصر"), "wallet": ("wallet", "فودافون كاش", None)}
    safe = await _one(env, "SELECT name FROM safes WHERE id = :s", s=env["safe_id"])
    ways["cash"] = ("cash", None, safe)
    held_by = {(w["method"], w["wallet_name"], w["safe_name"]): D(w["taken"]) for w in shift["held_breakdown"]}
    assert held_by == {("cash", None, None): 5, **{way: 10 + n for n, way in enumerate(ways.values())}}
    sold_by = {(p["method"], p["wallet_name"], p["safe_name"]): D(str(p["total"])) for p in shift["payment_breakdown"]}
    assert sold_by == {way: 20 + n for n, way in enumerate(ways.values())}

    async with _client() as c:
        token = (await c.post("/auth/print-token", json={}, headers=env["h"]["admin"])).json()["token"]
        page = (await c.get(f"/print/shift/{env['shift_id']}", params={"token": token})).text
    # Drawer 1005, wallet 13 + 23; the safe and the bank account took 10 + 20, 11 + 21 and 12 + 22.
    assert {(p["method"], p["wallet_name"], p["safe_name"]): D(p["amount"]) for p in shift["elsewhere"]} == {
        ways["cash"]: 30, ways["bank"]: 32, ways["card"]: 34, ways["wallet"]: 36}
    assert D(shift["elsewhere_total"]) == 96 + 36
    for words in (f"كاش دخل خزنة تانية — {safe}", "كارت — بنك مصر", "تحويل بنكي — بنك مصر", "فودافون كاش", BOX,
                  f"الدرج والمحافظ بس، من غير {ar_egp(96)} دخلت حسابات وخزن تانية"):
        assert words in page, words
    assert _grand_total(page) == ar_egp(1005 + 36)


async def test_a_shift_with_no_named_account_shows_what_is_out_of_its_drawer_by_how_it_was_paid():
    env = await _shop()
    await _in(env, "cash", 5, where={"safe_id": None})
    await _in(env, "wallet", 7, by="sale", record=uuid.uuid4())
    await _take(env, 9, press="p2", method="bank")
    shift = await _shift(env)
    assert {(p["method"], p["wallet_name"], p["safe_name"]): D(p["amount"]) for p in shift["elsewhere"]} == {
        ("wallet", "فودافون كاش", None): 7, ("bank", None, None): 9}
    assert D(shift["elsewhere_total"]) == 16
    async with _client() as c:
        token = (await c.post("/auth/print-token", json={}, headers=env["h"]["admin"])).json()["token"]
        page = (await c.get(f"/print/shift/{env['shift_id']}", params={"token": token})).text
    assert BOX in page and f"الدرج والمحافظ بس، من غير {ar_egp(9)} دخلت حسابات وخزن تانية" in page
    assert _grand_total(page) == ar_egp(1005 + 7)


async def test_a_shift_being_closed_takes_nothing_more():
    env = await _shop()
    await _sql(env, "UPDATE shifts SET status = 'closed', closed_at = now() WHERE id = :s", s=env["shift_id"])
    assert (await _refusal(_in(env, "cash", where={"safe_id": None}))).status_code == 400
    await _in(env, "cash")
    assert await _account(env, _into(env, "cash")) == (100, 100)
    assert await _one(env, "SELECT shift_id FROM held_payments") is None


@pytest.mark.parametrize("by", ["take", "sale"])
async def test_an_account_that_does_not_fit_is_refused_with_a_code(by):
    env, theirs = await _shop(accounting=False), await _shop(accounting=False)
    stopped = {k: uuid.UUID((await _post(env, "/safes", name=k, safe_type=k))["id"]) for k in ("bank", "permanent")}
    await _sql(env, "UPDATE safes SET is_active = false WHERE id = ANY(:s)", s=list(stopped.values()))
    idle = uuid.uuid4()
    await _sql(env, "INSERT INTO payment_wallets (id, tenant_id, name, type, balance, is_active) VALUES (:i, :t, 'قديمة', 'other', 0, false)",
               i=idle, t=env["tenant_id"])
    safe, bank, wallet = env["safe_id"], env["bank_id"], env["wallet_id"]
    before = await _written(env)
    for method, safe_id, wallet_id, status, code in (
            ("cash", safe, wallet, 400, "account_two"), ("wallet", safe, wallet, 400, "account_two"),
            ("cash", bank, None, 400, "account_kind"), ("bank", safe, None, 400, "account_kind"), ("card", safe, None, 400, "account_kind"),
            ("wallet", bank, None, 400, "account_missing"), ("cash", None, wallet, 400, "account_kind"), ("bank", None, wallet, 400, "account_kind"),
            ("card", None, None, 400, "account_missing"), ("wallet", None, None, 400, "account_missing"),
            ("cash", stopped["permanent"], None, 400, "account_stopped"), ("card", stopped["bank"], None, 400, "account_stopped"),
            ("wallet", None, idle, 400, "account_stopped"), ("cash", theirs["safe_id"], None, 404, "account_unknown"),
            ("card", theirs["bank_id"], None, 404, "account_unknown"), ("wallet", None, theirs["wallet_id"], 404, "account_unknown")):
        no = await _refusal(_in(env, method, by=by, where={"safe_id": safe_id, "wallet_id": wallet_id}))
        assert (no.status_code, getattr(no, "code", None)) == (status, code), (method, no.detail)
        assert no.en and no.en != no.detail
    assert await _written(env) == before


async def test_a_transfer_with_no_account_named_is_as_it_was():
    """The till and the repairs name none: recorded, in the default bank account in the books, and no safe moves."""
    env = await _shop()
    await _take(env, 100, method="bank")
    await _bill(env, Payment("bank"), record=uuid.uuid4(), shift_needed=True)
    assert [tuple(r) for r in await _sql(env, "SELECT method, safe_id FROM sale_payments UNION ALL SELECT method, safe_id FROM held_payments")] == [("bank", None)] * 2
    assert (await _account(env, _into(env, "bank")))[0] == 0


async def test_the_same_press_is_one_payment_and_another_account_is_refused():
    env = await _shop()
    first = await _in(env, "cash", user=env["admin_id"])
    assert (await _in(env, "cash", user=env["admin_id"])).id == first.id
    assert (await _refusal(_in(env, "bank", user=env["admin_id"]))).status_code == 409
    other = uuid.UUID((await _post(env, "/safes", name="خزنة المكتب"))["id"])
    assert (await _refusal(_in(env, "cash", user=env["admin_id"], where={"safe_id": other}))).status_code == 409
    assert await _account(env, _into(env, "cash")) == (100, 100)

    # A sale answers with its first, and says which safe took the money.
    record = uuid.uuid4()
    sale = await _in(env, "cash", by="sale", record=record)
    again = await _in(env, "cash", by="sale", record=record, where={"safe_id": other})
    assert (again.new, again.sale.id) == (False, sale.sale.id)
    assert again.payments == [Payment("cash", D(100), safe_id=env["safe_id"])] == sale.payments
    assert await _account(env, _into(env, "cash")) == (200, 200)


@pytest.mark.parametrize("method", NAMED)
async def test_held_money_a_sale_uses_moved_once(method):
    env = await _shop()
    await _in(env, method, 60, user=env["admin_id"])
    await _bill(env, Payment("cash", safe_id=env["safe_id"]), user=env["admin_id"])
    assert await _account(env, _into(env, method)) == ((100, 100) if method == "cash" else (60, 60))
    assert (await _held(env)).total == 0


async def test_with_the_till_off_a_named_account_works():
    env = await _shop()
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'pos' WHERE id = :t", t=env["tenant_id"])
    await _in(env, "cash", user=env["admin_id"])
    await _in(env, "card", by="sale", user=env["admin_id"], record=uuid.uuid4())
    assert await _account(env, _into(env, "cash")) == (100, 100) == await _account(env, _into(env, "card"))
    no = await _refusal(_in(env, "cash", user=env["admin_id"], where={"safe_id": None}, press="p2"))
    assert no.status_code != 200 and "الكاشير" in str(no.detail)


# ── Giving it back ─────────────────────────────────────────

@pytest.mark.parametrize("method", NAMED)
async def test_it_goes_back_out_of_the_same_account_with_no_shift_and_never_below_what_is_in_it(method):
    env = await _shop()
    await _in(env, method, user=env["admin_id"])
    await _back(env, 30, user=env["admin_id"])
    assert await _account(env, _into(env, method)) == (70, 70)
    table = "payment_wallets" if method == "wallet" else "safes"
    await _sql(env, f"UPDATE {table} SET balance = 20 WHERE id = :i", i=next(iter(_into(env, method).values())))  # noqa: S608
    refused = await _refusal(_back(env, 70, press="b2", user=env["admin_id"]))
    assert refused.code == "account_short" and "20.00" in refused.detail and "70.00" in refused.detail and "70.00" in refused.en
    assert (await _held(env)).total == 70


async def test_with_no_shift_giving_back_or_correcting_takes_the_permission_returns_take():
    env = await _shop()
    desk = await _another_user(env, "repairs:manage")
    paid = await _in(env, "cash", user=desk)
    assert (await _refusal(_back(env, 30, user=desk))).status_code == 403
    fix = {"reason": "بنك", "request": _key("fix"), "amount": D(80), "method": "bank", "safe_id": env["bank_id"]}
    assert (await _refusal(_do(env, held.correct_payment, Source("repairs", TICKET), paid.id, user=desk, **fix))).status_code == 403

    boss = await _another_user(env, "repairs:manage", "sales:return")
    await _back(env, user=boss)
    paid = await _in(env, "cash", user=boss, press="his")
    right = await _do(env, held.correct_payment, Source("repairs", TICKET), paid.id, user=boss, **fix)
    assert right.shift_id is None
    assert await _account(env, _into(env, "cash")) == (0, 0) and await _account(env, _into(env, "bank")) == (80, 80)
    assert (await _do(env, held.correct_payment, Source("repairs", TICKET), paid.id, user=boss, **fix)).id == right.id
    await _back(env, 80, user=boss, press="b2")
    assert await _account(env, _into(env, "bank")) == (0, 0)


async def test_another_place_is_by_choice_and_takes_the_finance_permission():
    env = await _shop()
    await _in(env, "card", user=env["admin_id"])
    clerk = await _another_user(env, "repairs:manage", "sales:return")
    to_safe = held.Place("cash", safe_id=env["safe_id"])
    no = await _refusal(_back(env, 40, user=clerk, to=to_safe))
    assert (no.status_code, no.code) == (403, "account_not_yours")
    assert (await _refusal(_back(env, 40, user=env["admin_id"], to=held.Place("cash", safe_id=env["bank_id"])))).code == "account_kind"

    await _back(env, 40, user=env["admin_id"], to=to_safe)
    await _back(env, 40, user=env["admin_id"], to=to_safe)  # the same press
    assert (await _refusal(_back(env, 40, user=env["admin_id"], to=held.Place("bank", safe_id=env["bank_id"])))).status_code == 409
    assert await _account(env, _into(env, "cash")) == (-40, -40) and await _account(env, _into(env, "card")) == (100, 100)
    assert (await _held(env)).total == 60
    # Out of a drawer it is cash, so it needs the giver's own shift, and is on its report as what it is.
    assert (await _refusal(_back(env, 10, press="b2", user=env["admin_id"], to=held.DRAWER))).status_code == 400
    boss = await _another_user(env, "sales:return", "finance")
    his = await _open_shift(env, boss, "500")
    await _back(env, 10, press="b2", user=boss, to=held.DRAWER)
    shift = await _shift(env, his)
    assert D(shift["expected_balance"]) == 490
    assert [(w["method"], w["safe_name"], D(w["back"])) for w in shift["held_breakdown"]] == [("cash", None, 10)]
    await _agree(env)


@pytest.mark.parametrize("method", NAMED)
async def test_a_sale_undone_leaves_the_same_account(method):
    env = await _shop()
    await _in(env, method, by="sale", user=env["admin_id"])
    await _do(env, undo_sale, Source("repairs", TICKET), user=env["admin_id"], reason="اتلغى", work_started=True)
    assert await _account(env, _into(env, method)) == (0, 0)
    assert await _one(env, "SELECT COUNT(*) FROM drawer_transactions") == 0


async def test_a_sale_partly_on_account_gives_back_only_what_went_into_the_safe():
    env = await _shop()
    await _bill(env, Payment("cash", D(40), safe_id=env["safe_id"]), Payment("credit"), user=env["admin_id"], customer=env["customer_id"])
    owes = "SELECT balance FROM customers WHERE id = :c"
    assert await _account(env, _into(env, "cash")) == (40, 40) and await _one(env, owes, c=env["customer_id"]) == 60
    await _do(env, undo_sale, Source("repairs", TICKET), user=env["admin_id"], reason="اتلغى", work_started=True)
    assert await _account(env, _into(env, "cash")) == (0, 0) and await _one(env, owes, c=env["customer_id"]) == 0


@pytest.mark.parametrize("shift_open", [True, False], ids=["with a shift open", "with none"])
async def test_a_sale_paid_into_a_safe_is_returned_from_that_safe(shift_open):
    env = await _ws(accounting=True)
    if shift_open:
        shift = (await _post(env, "/shifts/open", warehouse_id=str(env["warehouse_id"]), initial_amount="500"))["id"]
    quote = await _post(env, "/sales/quotations", warehouse_id=str(env["warehouse_id"]), customer_id=str(env["customer_id"]),
                        items=[{"product_id": str(env["product_id"]), "qty": 2, "unit_price": "100"}])
    sale = await _post(env, f"/sales/{quote['id']}/confirm-quotation", destination="safe", safe_id=str(env["safe_id"]))
    where = {"safe_id": env["safe_id"]}
    assert await _account(env, where) == (200, 200)

    await _post(env, f"/sales/{sale['id']}/partial-return", items=[{"product_id": str(env["product_id"]), "qty": 1}])
    assert await _account(env, where) == (100, 100)
    await _post(env, f"/sales/{sale['id']}/return")
    assert await _account(env, where) == (0, 0)
    if shift_open:
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            assert D(str((await compute_summary(s, uuid.UUID(shift)))["expected_balance"])) == 500


@pytest.mark.parametrize("path", ["return", "partial-return", "cancel"])
async def test_a_return_its_safe_cannot_pay_says_which_safe_and_what_is_in_it(path):
    """Nothing goes below zero or out of a stopped safe, and nothing of the return is written; then, with the money there, it goes on."""
    env = await _ws(accounting=True)
    quote = await _post(env, "/sales/quotations", warehouse_id=str(env["warehouse_id"]), customer_id=str(env["customer_id"]),
                        items=[{"product_id": str(env["product_id"]), "qty": 2, "unit_price": "100"}])
    sale = (await _post(env, f"/sales/{quote['id']}/confirm-quotation", destination="safe", safe_id=str(env["safe_id"])))["id"]
    name = await _one(env, "SELECT name FROM safes WHERE id = :s", s=env["safe_id"])
    body = {"items": [{"product_id": str(env["product_id"]), "qty": 2}]} if path == "partial-return" else {}

    async def ask():
        async with _client() as c:
            r = await c.request("PUT" if path == "cancel" else "POST", f"/sales/{sale}/{path}", json=body, headers=env["h"]["admin"])
        return r.status_code, r.json()

    async def refused(code) -> dict:
        before = await _written(env), await _one(env, "SELECT SUM(qty) FROM stock_movements")
        status, said = await ask()
        assert (status, said["code"]) == (400, code) and name in said["detail"] and name in said["detail_en"]
        assert (await _written(env), await _one(env, "SELECT SUM(qty) FROM stock_movements")) == before
        assert await _one(env, "SELECT CAST(status AS text) FROM sales WHERE id = :s", s=uuid.UUID(sale)) == "confirmed"
        return said

    await _sql(env, "UPDATE safes SET balance = 120 WHERE id = :s", s=env["safe_id"])
    said = await refused("account_short")
    assert all(x in said[w] for x in ("120.00", "200.00") for w in ("detail", "detail_en"))
    await _sql(env, "UPDATE safes SET balance = 200, is_active = false WHERE id = :s", s=env["safe_id"])
    await refused("account_stopped")
    await _sql(env, "UPDATE safes SET is_active = true WHERE id = :s", s=env["safe_id"])
    assert (await ask())[0] == 200
    assert await _one(env, "SELECT balance FROM safes WHERE id = :s", s=env["safe_id"]) == 0


async def test_a_return_from_before_that_named_no_safe_is_not_given_back_twice():
    env = await _ws(accounting=True)
    quote = await _post(env, "/sales/quotations", warehouse_id=str(env["warehouse_id"]), customer_id=str(env["customer_id"]),
                        items=[{"product_id": str(env["product_id"]), "qty": 2, "unit_price": "100"}])
    sale = await _post(env, f"/sales/{quote['id']}/confirm-quotation", destination="safe", safe_id=str(env["safe_id"]))
    await _post(env, f"/sales/{sale['id']}/partial-return", items=[{"product_id": str(env["product_id"]), "qty": 1}])
    await _sql(env, "UPDATE sale_payments SET safe_id = NULL WHERE tenant_id = :t AND sale_id IN (SELECT id FROM sales WHERE return_of = :s)",
               t=env["tenant_id"], s=uuid.UUID(sale["id"]))
    await _post(env, f"/sales/{sale['id']}/return")
    assert (await _account(env, {"safe_id": env["safe_id"]}))[0] == 0
    assert await _one(env, "SELECT SUM(amount) FROM sale_payments WHERE sale_id IN (SELECT id FROM sales WHERE return_of = :s)", s=uuid.UUID(sale["id"])) == 200


# ── The books and the papers ───────────────────────────────

async def _agree(env) -> None:
    """The books, what is held, and the safes and wallets say the same."""
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        items = {i["key"]: i for i in (await reports.reconciliation(s, env["tenant_id"]))["items"]}
    assert items["customer_deposits"]["ok"], items["customer_deposits"]
    for where in (_into(env, "cash"), _into(env, "bank"), _into(env, "wallet")):
        balance, books = await _account(env, where)
        assert balance == books, where


async def test_the_books_the_cash_flow_and_the_accounts_agree():
    env = await _shop()
    for n, method in enumerate(NAMED):
        await _in(env, method, 100 + n, press=method, user=env["admin_id"])
        await _in(env, method, 200 + n, by="sale", record=uuid.uuid4(), user=env["admin_id"])
    await _back(env, 150, user=env["admin_id"])
    await _agree(env)
    moved = sum([(await _account(env, where))[0] for where in (_into(env, "cash"), _into(env, "bank"), _into(env, "wallet"))])
    assert moved == 406 + 806 - 150
    _, flow = await _reports(env)
    assert D(str(flow["net_cash_flow"])) == moved


async def _print_token(c, env) -> str:
    return (await c.post("/auth/print-token", json={}, headers=env["h"]["admin"])).json()["token"]


async def test_the_customers_papers_say_the_way_and_the_invoices_page_says_the_account():
    """Which safe or bank account has the money is the shop's own business; a wallet is what the customer paid to."""
    env = await _shop()
    safe = await _one(env, "SELECT name FROM safes WHERE id = :s", s=env["safe_id"])
    says = {"cash": ("مدفوع كاش", "Paid in cash"), "bank": ("مدفوع بتحويل بنكي", "Paid by bank transfer"), "card": ("مدفوع بالكارت", "Paid by card"),
            "wallet": ("مدفوع على فودافون كاش", "Paid to فودافون كاش")}
    has = {"cash": (None, safe), "bank": (None, "بنك مصر"), "card": (None, "بنك مصر"), "wallet": ("فودافون كاش", None)}
    paid = {m: (await _in(env, m, press=m)).id for m in NAMED}
    for method in NAMED:
        sale = (await _in(env, method, by="sale", record=uuid.uuid4())).sale
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            for lang, words in zip(("ar", "en"), says[method], strict=True):
                paper = await papers.read(s, sale.id, lang)
                assert [papers.way(paper.w["paid"], m, wallet) for m, _, wallet in paper.ways] == [words]
                receipt = await payment_receipt(s, paid[method], lang)
                assert words in receipt and safe not in receipt and "بنك مصر" not in receipt
                for path in ("receipt", "document"):
                    async with _client() as c:
                        r = await c.get(f"/sales/{sale.id}/{path}", params={"token": env.setdefault("print", await _print_token(c, env)), "lang": lang})
                    assert r.status_code == 200 and safe not in r.text and "بنك مصر" not in r.text, path
        async with _client() as c:
            page = (await c.get(f"/sales/{sale.id}", headers=env["h"]["admin"])).json()
        assert [(p["method"], p["wallet_name"], p["safe_name"], D(p["amount"])) for p in page["paid_by"]] == [(method, *has[method], 100)]
    one = (await _held(env)).payments
    assert {p.method: (p.wallet_name, p.safe_name, p.safe_id) for p in one} == {
        "cash": (None, safe, env["safe_id"]), "bank": (None, "بنك مصر", env["bank_id"]), "card": (None, "بنك مصر", env["bank_id"]),
        "wallet": ("فودافون كاش", None, None)}


# ── Several ways at one press ──────────────────────────────

async def _press(env, *payments, press="p1", user=None, record=TICKET, **kw):
    kw = {"branch": env["warehouse_id"], "label": "نصيب 1 من 4", **kw}
    return await _do(env, held.take_payments, Source("restaurant", record), list(payments), user=user, request=_key(f"{press}{record}"), **kw)


async def test_one_press_takes_several_ways_and_the_same_press_again_is_the_first():
    env = await _shop()
    share = [Payment("cash", D(100)), Payment("wallet", D(62), wallet_id=env["wallet_id"]), Payment("card", D(8), safe_id=env["bank_id"])]
    paid = await _press(env, *share)
    assert [(p.method, p.amount) for p in paid] == [("cash", 100), ("wallet", 62), ("card", 8)]
    assert [p.id for p in await _press(env, *share)] == [p.id for p in paid]
    assert await _drawer(env) == 100
    assert await _account(env, _into(env, "wallet")) == (62, 62) and await _account(env, _into(env, "card")) == (8, 8)

    for other in (share[:2], share[:1], [*share, Payment("cash", D(1))], [share[1], share[0], share[2]], [Payment("cash", D(101)), *share[1:]]):
        assert (await _refusal(_press(env, *other))).status_code == 409
    assert await _one(env, "SELECT SUM(amount) FROM held_payments") == 170

    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        page = await payment_receipt(s, paid[1].id, "ar")
    for words in ("المدفوع", "170", "كاش", "فودافون كاش", "كارت"):
        assert words in page, words
    await _agree(env)


async def test_a_press_is_taken_whole_or_not_at_all():
    env = await _shop()
    before = await _written(env)
    good = Payment("wallet", D(62), wallet_id=env["wallet_id"])
    for bad in (Payment("credit", D(10)), Payment("cheque", D(10)), Payment("card", D(10)), Payment("cash", D(0)), Payment("cash", D(10), safe_id=env["bank_id"])):
        assert (await _refusal(_press(env, good, bad))).status_code == 400, bad
    assert (await _refusal(_press(env, good, Payment("cash", D(10)), user=env["admin_id"], shift_needed=False))).status_code == 400
    for nothing in ([], [good, Payment("cash")]):
        with pytest.raises(ValueError):
            await _press(env, *nothing)
    assert await _written(env) == before


async def test_shares_of_a_bill_two_of_them_together_and_what_is_over_goes_back_as_it_is_billed():
    """A table of three: two shares, a dish is cancelled, and the bill is less than what they paid. In one transaction it is
    billed and the difference given back."""
    env = await _shop()
    await _press(env, Payment("cash", D(60)))
    await _press(env, Payment("cash", D(40)), Payment("wallet", D(20), wallet_id=env["wallet_id"]), press="p2")
    table = Source("restaurant", TICKET)

    async def bill(s, user):
        done = await record_sale(s, user=user, source=table, request=_key("bill"), branch=env["warehouse_id"], lines=[Line(env["product_id"], D(1), D(90))])
        await held.give_back(s, table, None, user, "طبق اتلغى", request=_key("over"), branch=env["warehouse_id"], work_started=False)
        return done
    done = await _do(env, bill)
    assert done.sale.net_total == 90
    assert await _one(env, "SELECT SUM(amount) FROM held_uses WHERE kind = 'sale'") == 90
    assert await _one(env, "SELECT SUM(amount) FROM held_uses WHERE kind = 'back'") == 30
    assert await _drawer(env) + (await _account(env, _into(env, "wallet")))[0] == 90
    await _agree(env)


async def test_whose_money_goes_back_can_be_named():
    """Three guests paid their shares: the first one's goes back to him, both ways he paid it, not the last one's."""
    env = await _shop()
    first = [p.id for p in await _press(env, Payment("cash", D(100)), Payment("wallet", D(62), wallet_id=env["wallet_id"]))]
    others = [p.id for press in ("p2", "p3") for p in await _press(env, Payment("cash", D(200)), press=press)]
    table = Source("restaurant", TICKET)

    async def back(amount, press, payments, record=table):
        return await _do(env, held.give_back, record, amount, reason="مشي", request=_key(press), branch=env["warehouse_id"], work_started=False, payments=payments)
    async def left() -> dict:
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            return {p.id: p.left for p in (await held.held_for(s, "restaurant", [TICKET]))[TICKET].payments}

    await back(D(30), "part", first[:1])
    assert await left() == {first[0]: 70, first[1]: 62, others[0]: 200, others[1]: 200}
    await back(D(30), "part", first[:1])  # the same press
    assert (await _refusal(back(D(30), "part", others[:1]))).status_code == 409
    no = await _refusal(back(D(71), "more", first[:1]))
    assert no.status_code == 409 and "70" in no.detail, "never more than is left of it, though more is held for the table"
    await back(None, "all", first)
    assert (await left()).get(first[0], 0) == (await left()).get(first[1], 0) == 0
    assert await _drawer(env) == 400 and await _account(env, _into(env, "wallet")) == (0, 0)
    assert (await _refusal(back(None, "again", first))).status_code == 409

    # Another record's payment, and one nobody took, aren't this table's to give back.
    for payments, record in (([others[0]], Source("restaurant", uuid.uuid4())), ([uuid.uuid4()], table), ([], table)):
        assert (await _refusal(back(None, "wrong", payments, record))).status_code == 404
    # Nobody named: the newest first, as before.
    await back(D(50), "newest", None)
    assert (await left())[others[1]] == 150
    await _agree(env)
