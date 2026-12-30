"""The boxes of a shift's window, and the cash lines of its printed report, add up to the cash expected in its drawer: whoever
counts the drawer adds them (pos/service.py `compute_summary`, platform/printing/routes/shift.py)."""
import re
import uuid
from decimal import Decimal as D

from app.activities.general.modules.pos import service as pos_service
from app.activities.general.modules.pos.models import DrawerTxType
from app.activities.general.modules.sales.services.record import Payment, Source, undo_sale
from tests.test_money_before_bill import _back, _close, _correct, _do, _open_shift, _shift, _take
from tests.test_named_accounts import _bill, _in, _shop
from tests.test_own_money import _post
from tests.test_ready_finance import _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401

BOXES = {"initial_amount": 1, "sales_total": 1, "held_cash": 1, "deposits_total": 1, "returns_total": -1, "expenses_total": -1,
         "withdrawals_total": -1, "revenue_delivery_total": -1}


def _boxes(shift: dict) -> dict:
    """The boxes that aren't empty, each as it counts."""
    return {k: sign * D(shift[k]) for k, sign in BOXES.items() if shift[k] is not None and D(shift[k])}


async def _paper(env) -> tuple[dict, D]:
    """The lines under «ملخص النقدي» on the printed report, and the figure under them."""
    async with _client() as c:
        token = (await c.post("/auth/print-token", json={}, headers=env["h"]["admin"])).json()["token"]
        page = (await c.get(f"/print/shift/{env['shift_id']}", params={"token": token})).text
    table = page[page.index("ملخص النقدي"):]
    rows = re.findall(r"<td[^>]*>([^<]*)</td>\s*<td[^>]*>(\(?)(-?[\d,]+\.\d\d)[^<]*</td>", table[:table.index("</table>")])
    lines = {name: D(figure.replace(",", "")) * (-1 if out else 1) for name, out, figure in rows}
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
