"""The boxes of a shift's window, and the cash lines of its printed report, add up to the cash expected in its drawer: whoever
counts the drawer adds them. What was taken and isn't there is in the box of the other accounts, or not collected yet
(pos/service.py `compute_summary`, platform/printing/routes/shift.py)."""
import re
import uuid
from decimal import Decimal as D

from app.activities.general.modules.finance.services.accounts import DRAWER
from app.activities.general.modules.pos import service as pos_service
from app.activities.general.modules.pos.models import DrawerTxType
from app.activities.general.modules.sales.services.record import COD, METHODS, Line, Payment, Source, record_sale, undo_sale
from app.activities.general.modules.sales.services.sales import partial_return_sale
from app.platform.printing.routes import ar_egp
from tests.test_money_before_bill import _back, _close, _correct, _do, _key, _open_shift, _shift, _take
from tests.test_named_accounts import BOX, _bill, _grand_total, _in, _none_named, _shop
from tests.test_own_money import _post
from tests.test_ready_finance import _client, _one, _sql, cleanup_db_connections, pytestmark  # noqa: F401

BOXES = {"initial_amount": 1, "sales_total": 1, "held_cash": 1, "deposits_total": 1, "returns_total": -1, "expenses_total": -1,
         "withdrawals_total": -1, "revenue_delivery_total": -1}


def _boxes(shift: dict) -> dict:
    """The boxes that aren't empty, each as it counts."""
    return {k: sign * D(shift[k]) for k, sign in BOXES.items() if shift[k] is not None and D(shift[k])}


async def _page(env) -> str:
    async with _client() as c:
        token = (await c.post("/auth/print-token", json={}, headers=env["h"]["admin"])).json()["token"]
        return (await c.get(f"/print/shift/{env['shift_id']}", params={"token": token})).text


def _table(page: str, title: str) -> dict:
    """The lines of one table of the printed report."""
    table = page[page.index(title):]
    rows = re.findall(r"<td[^>]*>([^<]*)</td>\s*<td[^>]*>\u200e?(\(?)(-?[\d,]+\.\d\d)[^<]*</td>", table[:table.index("</table>")])
    return {name: D(figure.replace(",", "")) * (-1 if out else 1) for name, out, figure in rows}


async def _paper(env) -> tuple[dict, D]:
    """The lines under «ملخص النقدي» on the printed report, and the figure under them."""
    lines = _table(await _page(env), "ملخص النقدي")
    return lines, lines.pop("صافي النقدي")


async def _by_hand(env, kind: str, amount: int, **way):
    async def add(db, user):
        return await pos_service.add_transaction(db, env["shift_id"], DrawerTxType(kind), D(amount), user.id, **way)
    return await _do(env, add)


async def test_the_boxes_and_the_paper_add_up_to_the_cash_expected_with_every_kind_of_movement():
    env = await _shop()
    undone, wallet = uuid.uuid4(), {"payment_method": "wallet", "wallet_id": env["wallet_id"]}
    await _bill(env, Payment("cash"), price="350", record=uuid.uuid4())
    await _bill(env, Payment("cash"), price="90", record=undone)
    await _do(env, undo_sale, Source("repairs", undone), reason="اتلغى", work_started=True)
    # Before a bill: typed wrong and corrected, part of it given back.
    wrong = await _take(env, 4000)
    await _correct(env, wrong.id, amount=D(400))
    await _back(env, 150)
    for kind, amount in (("deposit", 25), ("expense", 40), ("withdrawal", 15)):
        await _by_hand(env, kind, amount)
    await _post(env, f"/shifts/{env['shift_id']}/revenue-delivery", amount="300", safe_id=str(env["safe_id"]),
                manager_id=str(env["admin_id"]), manager_password="Pass12345!")
    # None of these is in the drawer: into the wallet, into a safe somebody named, and a row that was cancelled.
    await _in(env, "wallet", 60, by="sale", record=uuid.uuid4())
    await _in(env, "wallet", 120, record=uuid.uuid4())
    await _in(env, "cash", 45, by="sale", record=uuid.uuid4())
    for kind, amount in (("deposit", 70), ("expense", 30), ("withdrawal", 8)):
        await _by_hand(env, kind, amount, **wallet)
    gone = await _by_hand(env, "deposit", 500)
    await _do(env, lambda db, user: pos_service.delete_drawer_transaction(db, gone.id, user.id))

    there = {r[0] for r in await _sql(env, "SELECT DISTINCT type::text FROM drawer_transactions WHERE tenant_id = :t", t=env["tenant_id"])}
    assert there == {t.name for t in DrawerTxType}, "a new kind of movement goes in a box, and in this test"

    shift = await _shift(env)
    assert _boxes(shift) == {"initial_amount": 1000, "sales_total": 440, "held_cash": 250, "deposits_total": 25, "returns_total": -90,
                             "expenses_total": -40, "withdrawals_total": -15, "revenue_delivery_total": -300}
    assert sum(_boxes(shift).values()) == D(shift["expected_balance"]) == 1270

    lines, net = await _paper(env)
    assert sorted(lines.values()) == sorted([1000, 440, 400, -150, 25, -90, -40, -15, -300]), lines
    assert sum(lines.values()) == net == 1270


async def test_no_box_when_no_cash_was_taken_before_a_bill_and_what_an_earlier_shift_took_comes_off_when_given_back():
    env = await _shop()
    await _bill(env, Payment("cash"), price="350", record=uuid.uuid4())
    await _in(env, "wallet", 120, record=uuid.uuid4())
    shift = await _shift(env)
    assert shift["held_cash"] is None
    assert sum(_boxes(shift).values()) == D(shift["expected_balance"]) == 1350
    lines, net = await _paper(env)
    assert sum(lines.values()) == net == 1350 and not [name for name in lines if "قبل الفاتورة" in name]

    await _take(env, 400)
    await _close(env)
    env["shift_id"] = await _open_shift(env, env["cashier_id"], "500")
    await _back(env, 150)
    shift = await _shift(env)
    assert D(shift["held_cash"]) == -150
    assert sum(_boxes(shift).values()) == D(shift["expected_balance"]) == 350
    lines, net = await _paper(env)
    assert sum(lines.values()) == net == 350

    await _take(env, 150, press="again", record=uuid.uuid4())
    shift = await _shift(env)
    assert D(shift["held_cash"]) == 0, "there was such cash: the box is there, empty"
    assert sum(_boxes(shift).values()) == D(shift["expected_balance"]) == 500


async def test_everything_taken_is_in_the_drawer_or_in_the_box_of_the_other_accounts_or_not_collected_yet():
    env = await _shop()
    safe, bank, wallet = {"safe_id": env["safe_id"]}, {"safe_id": env["bank_id"]}, {"wallet_id": env["wallet_id"]}
    sold = [("cash", {}, 350), ("cash", safe, 45), ("wallet", wallet, 62), ("bank", bank, 850), ("bank", {}, 250), ("card", bank, 33),
            ("cheque", bank, 21), ("cheque", {}, 19), ("credit", {}, 140)]
    assert {method for method, _, _ in sold} | {COD} == METHODS, "a new way of paying goes in one of the three, and in this test"
    for method, where, amount in sold:
        await _bill(env, Payment(method, **where), price=str(amount), record=uuid.uuid4(), customer=env["customer_id"])
    await _bill(env, Payment("cash", D(30)), Payment(COD), record=uuid.uuid4())  # alone, what is to collect is of no shift
    # Before a bill: in the drawer, in the wallet with part of it given back, and in an account nobody named.
    for n, (method, where, amount) in enumerate([("cash", {}, 500), ("wallet", wallet, 120), ("bank", {}, 9)]):
        record = uuid.uuid4()
        await _take(env, amount, press=f"h{n}", method=method, record=record, **where)
        if method == "wallet":
            await _back(env, 20, record=record)
    await _none_named(env, 250, 19, 9)
    # Taken before its bill and used on it: it came in once.
    await _take(env, 80, press="used")
    await _bill(env, Payment("cash"), price="100")
    for kind, amount in (("deposit", 70), ("expense", 30), ("withdrawal", 8)):
        await _by_hand(env, kind, amount, payment_method="wallet", wallet_id=env["wallet_id"])

    shift = await _shift(env)
    by_method = {}
    for p in shift["payment_breakdown"]:
        by_method[p["method"]] = by_method.get(p["method"], 0) + D(str(p["total"]))
    assert by_method.pop("held") == 80
    taken = sum(by_method.values()) + D(shift["held_taken_total"]) - D(shift["held_back_total"]) + 70 - 30 - 8
    in_drawer = D(shift["sales_total"]) + D(shift["held_cash"])
    assert in_drawer == D(shift["expected_balance"]) - 1000 == 350 + 30 + 20 + 500 + 80
    not_yet = by_method["credit"] + by_method[COD]
    assert not_yet == 140 + 70
    assert taken == in_drawer + D(shift["elsewhere_total"]) + not_yet

    name = await _one(env, "SELECT name FROM safes WHERE id = :s", s=env["safe_id"])
    rows = {(p["method"], p["wallet_name"], p["safe_name"]): D(p["amount"]) for p in shift["elsewhere"]}
    assert rows == {("wallet", "فودافون كاش", None): 62 + 100 + 32, ("cash", None, name): 45, ("bank", None, "بنك مصر"): 850,
                    ("bank", None, None): 250 + 9, ("card", None, "بنك مصر"): 33,
                    ("cheque", None, "بنك مصر"): 21, ("cheque", None, None): 19}
    assert sum(rows.values()) == D(shift["elsewhere_total"]) and len(shift["elsewhere"]) == len(rows)

    # The paper has the wallets in a box of their own, and its total is the drawer and the wallets.
    page = await _page(env)
    wallets, others = _table(page, "المحافظ الإلكترونية"), _table(page, BOX)
    assert wallets == {"فودافون كاش": 194}
    assert others == {f"كاش دخل خزنة تانية — {name}": 45, "تحويل بنكي — بنك مصر": 850, "تحويل بنكي": 259, "كارت — بنك مصر": 33,
                      "شيك — بنك مصر": 21, "شيك": 19}
    assert sum(wallets.values()) + sum(others.values()) == D(shift["elsewhere_total"])
    assert f"الدرج والمحافظ بس، من غير {ar_egp(sum(others.values()))} دخلت حسابات وخزن تانية" in page
    assert _grand_total(page) == ar_egp(D(shift["expected_balance"]) + 194)


async def test_what_a_return_gave_back_is_no_longer_in_the_account_it_left():
    """In the window and on the paper, whose total counted a wallet's sale after it was returned."""
    env = await _shop()
    wallet, back = {"wallet_id": env["wallet_id"]}, uuid.uuid4()
    await _bill(env, Payment("wallet", **wallet), price="62", record=back)
    await _bill(env, Payment("wallet", **wallet), price="30", record=uuid.uuid4())
    await _do(env, undo_sale, Source("repairs", back), reason="رجعت", work_started=True)
    shift = await _shift(env)
    assert [(p["wallet_name"], D(p["amount"])) for p in shift["elsewhere"]] == [("فودافون كاش", 30)] and D(shift["elsewhere_total"]) == 30
    page = await _page(env)
    assert _table(page, "المحافظ الإلكترونية") == {"فودافون كاش": 30} and _grand_total(page) == ar_egp(1030)

    # After the closing, by somebody with no shift: the return is written on the sale's, which stays as it was closed.
    late = uuid.uuid4()
    await _bill(env, Payment("bank", safe_id=env["bank_id"]), price="80", record=late)
    await _close(env)
    before = (await _shift(env))["elsewhere"]
    await _do(env, undo_sale, Source("repairs", late), reason="رجعت", work_started=True)
    assert await _one(env, "SELECT r.shift_id FROM sales r JOIN sales s ON s.id = r.return_of WHERE s.from_record = :r", r=late) == env["shift_id"]
    assert (await _shift(env))["elsewhere"] == before and len(before) == 2


async def _in_the_wallet(env, record, qty=1, price="62"):
    return (await _do(env, record_sale, source=Source("repairs", record), request=_key(record), lines=[Line(env["product_id"], D(qty), D(price))],
                      payments=[Payment("wallet", wallet_id=env["wallet_id"])], branch=env["warehouse_id"])).sale


async def _count(env, cash: int, shift_id=None) -> dict:
    """The shift closed with so much counted in its drawer."""
    await _sql(env, "UPDATE shifts SET closing_balance = :c WHERE id = :s", c=D(cash), s=shift_id or env["shift_id"])
    await _close(env, shift_id)
    return await _shift(env, shift_id)


def _drawer_of(shift: dict) -> tuple[D, D]:
    """The cash its drawer expects, and what it is short of or over by."""
    return D(shift["expected_balance"]), D(shift["variance"])


def _outside(shift: dict) -> list:
    return [(p["wallet_name"], D(p["amount"])) for p in shift["elsewhere"]]


async def test_part_of_a_wallets_sale_returned_in_the_same_shift():
    env = await _shop()
    sale = await _in_the_wallet(env, uuid.uuid4(), qty=2, price="31")

    async def one(db, user):
        return await partial_return_sale(db, sale.id, {"items": [{"product_id": env["product_id"], "qty": 1}]}, user.id, actor=user)
    await _do(env, one)
    shift = await _count(env, 990)
    assert _drawer_of(shift) == (1000, -10)
    assert _outside(shift) == [("فودافون كاش", 31)]
    page = await _page(env)
    assert _table(page, "المحافظ الإلكترونية") == {"فودافون كاش": 31} and _grand_total(page) == ar_egp(1031)


async def test_a_wallets_sale_returned_in_a_later_shift_is_out_of_that_one():
    env = await _shop()
    first, record = env["shift_id"], uuid.uuid4()
    await _in_the_wallet(env, record)
    closed, paper = await _count(env, 1005), await _page(env)
    assert _drawer_of(closed) == (1000, 5)
    env["shift_id"] = await _open_shift(env, env["cashier_id"], "500")
    await _do(env, undo_sale, Source("repairs", record), reason="رجعت", work_started=True)
    second = await _count(env, 500)
    assert _drawer_of(second) == (500, 0)
    page = await _page(env)

    env["shift_id"] = first
    assert await _shift(env) == closed, "the first shift is as it was closed"
    again = await _page(env)
    for title in ("المحافظ الإلكترونية", "ملخص النقدي"):
        assert _table(again, title) == _table(paper, title)
    assert _grand_total(again) == _grand_total(paper) == ar_egp(1062) and _outside(closed) == [("فودافون كاش", 62)]

    assert _outside(second) == [("فودافون كاش", -62)], "the money went out in the second"
    assert _table(page, "المحافظ الإلكترونية") == {"فودافون كاش": -62} and _grand_total(page) == ar_egp(438)


async def test_a_wallets_sale_given_back_in_cash_leaves_the_drawer_and_the_wallet_keeps_it():
    env = await _shop()
    await _sql(env, "UPDATE users SET is_manager = true WHERE id = :u", u=env["cashier_id"])  # may choose another place
    record = uuid.uuid4()
    await _in_the_wallet(env, record)
    await _do(env, undo_sale, Source("repairs", record), reason="رجعت", work_started=True, instead={env["wallet_id"]: DRAWER})
    shift = await _count(env, 930)
    assert _drawer_of(shift) == (938, -8) and D(shift["returns_total"]) == 62
    assert _outside(shift) == [("فودافون كاش", 62)]
    page = await _page(env)
    assert _table(page, "المحافظ الإلكترونية") == {"فودافون كاش": 62} and _grand_total(page) == ar_egp(1000)


async def test_a_shift_paid_in_its_drawer_only_has_no_box_of_other_accounts():
    env = await _shop()
    await _bill(env, Payment("cash"), price="350", record=uuid.uuid4())
    await _bill(env, Payment("credit"), price="60", record=uuid.uuid4(), customer=env["customer_id"])
    await _take(env, 40)
    shift = await _shift(env)
    assert (shift["elsewhere"], D(shift["elsewhere_total"])) == ([], 0)
    page = await _page(env)
    assert BOX not in page and "الدرج والمحافظ بس" not in page and _grand_total(page) == ar_egp(1390)
