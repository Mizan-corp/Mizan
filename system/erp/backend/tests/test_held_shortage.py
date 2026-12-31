"""Cash a closing put in somebody's name, who says he never received it, and that the owner made a shortage of the shift
(finance's safes.settle_held): whoever prepares the payroll decides on it like any other, knowing whose name it was in, but not
whoever was named."""
import uuid
from decimal import Decimal as D

import pytest

from app.activities.general.modules.finance.services import safes
from tests.shortage_steps import approved, call, decide, hired, lines, net
from tests.test_cash_with_a_person import _do
from tests.test_payment_never_taken import _ask, _effect, _never, _owing, _paid
from tests.test_payment_never_taken import _shift as _open_with_the_payment
from tests.test_ready_finance import _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_shift_shortage import BEFORE, LAST, MONTH, _books, _employed, _moved, _records, _said, _shop, _shut, _slip, _turns_out


async def _held(env, shift, amount, who: str = "accountant") -> None:
    await _do(env, safes.hold, str(shift), D(amount), env["users"][who])


async def _made_short(env, shift, amount, who: str = "accountant") -> None:
    """The owner says that much of it is the shift's shortage."""
    await _do(env, safes.settle_held, str(shift), env["users"][who], D(amount), "shortage")


async def _is_the_owner(env, who: str = "admin") -> None:
    owner = uuid.uuid4()
    await _sql(env, "INSERT INTO owner_accounts (id, login, full_name, password_hash) VALUES (:o, :e, 'صاحب المحل', 'x')", o=owner, e=f"{owner}@example.com")
    await _sql(env, "UPDATE users SET owner_account_id = :o WHERE id = :u", o=owner, u=env["users"][who])


async def _name(env, who: str = "accountant") -> str:
    return (await _sql(env, "SELECT full_name FROM users WHERE id = :u", u=env["users"][who]))[0].full_name


async def test_it_is_asked_about_once_the_owner_makes_it_a_shortage_and_not_by_whoever_was_named():
    env = await _employed()
    shift = await _shut(env, 0)
    await _held(env, shift, 100)
    assert await lines(env) == [], "with somebody: nothing is short yet"
    await _made_short(env, shift, 60)
    [line] = await lines(env)
    name = await _name(env)
    assert _said([line]) == [("undecided", 60, 0)] and line["named"] and not line["own"]
    assert (line["held"]["within"], [(x["name"], D(x["amount"])) for x in line["held"]["names"]]) == (True, [(name, 60)])

    for amount in (60, 0):  # neither what is deducted nor what is forgiven rests on his own word
        said = await decide(env, shift, amount, 60, status=403)
        assert "مكتوب معاك" in said["detail"] and "written as with you" in said["detail_en"]
    assert await _records(env) == [] and await net(env) == 3000

    await _is_the_owner(env)
    [line] = await lines(env, who="admin")
    assert (line["own"], line["named"]) == (False, False)
    await decide(env, shift, 60, 60, who="admin")
    assert await net(env) == 2940 and name not in await _slip(env) and "60.00" in await _slip(env)
    [advance] = (await call(env, "GET", "/hr/advances"))["items"]
    assert name not in str({k: v for k, v in advance.items() if "by" not in k})
    logged = next(x for x in (await call(env, "GET", "/hr/audit-log", "admin"))["items"] if x["entity_type"] == "shortage")
    assert logged["details"]["held"] == {"names": [{"name": name, "amount": "60.00"}], "within": True}


async def test_the_owner_decides_even_when_it_was_in_his_name():
    env = await _employed()
    shift = await _shut(env, 0)
    await _held(env, shift, 100, "admin")
    await _made_short(env, shift, 100, "admin")
    assert [(x["own"], x["named"]) for x in await lines(env, who="admin")] == [(True, True)]
    assert "ورديتك" in (await decide(env, shift, 0, 100, who="admin", status=403))["detail"]
    await _is_the_owner(env)
    await decide(env, shift, 0, 100, who="admin")
    assert _said(await lines(env)) == [("kept", 100, 0)]


async def test_more_of_it_after_the_decision_asks_again_and_says_it_is_that():
    env = await _employed()
    shift = await _shut(env, 20)
    await _held(env, shift, 100, "cashier")
    await decide(env, shift, 20, (await lines(env))[0]["amount"])
    await _made_short(env, shift, 100, "cashier")
    [line] = await lines(env)
    assert _said([line]) == [("undecided", 120, 0)] and {k: D(v) for k, v in line["was"].items()} == {"amount": 20, "deducted": 20}
    assert line["held"]["new"] and line["held"]["within"] and await net(env) == 3000
    await decide(env, shift, 120, 120)
    await _turns_out(env, shift, 30)
    [line] = await lines(env)
    assert _said([line]) == [("undecided", 130, 0)] and not line["held"]["new"], "a late sale since: that is why it asks again"


async def test_sent_for_review_what_waits_still_waits_and_nothing_of_it_is_deducted():
    env = await _employed()
    await _sql(env, "UPDATE hr_employees SET drawer_from = :d WHERE tenant_id = :t", d=LAST, t=env["tenant_id"])
    decided, later, held = [await _shut(env, short, LAST, hour=hour) for short, hour in ((40, 9), (30, 11), (0, 13))]
    await _held(env, held, 100, "cashier")
    await _made_short(env, held, 100, "cashier")
    await lines(env, BEFORE)
    await decide(env, decided, 40, 40, month=BEFORE)

    async def now() -> tuple:
        page = await call(env, "GET", "/hr/payroll/period", "accountant", params={"month": BEFORE})
        return page["status"], _said(page["shortages"]), await net(env, BEFORE), await _records(env)

    waits = [("deducted", 40, 40), ("undecided", 30, 0), ("undecided", 100, 0)]
    assert await now() == ("draft", waits, 2960, [("خصم", 40)])
    await call(env, "POST", "/hr/payroll/period/submit", params={"month": BEFORE})
    assert await now() == ("review", waits, 2960, [("خصم", 40)]), "asked about still, and in nobody's pay"

    # Decided while it is reviewed; the one still waiting is the next month's, whole.
    await decide(env, later, 30, 30, month=BEFORE)
    await call(env, "POST", "/hr/payroll/period/approve", params={"month": BEFORE})
    assert await net(env, BEFORE) == 2930 and await _records(env) == [("خصم", 40), ("خصم", 30)]
    [line] = await lines(env)
    assert _said([line]) == [("undecided", 100, 0)] and line["shift_id"] == str(held) and line["held"]["within"] and await net(env) == 3000


async def test_after_an_approved_month_the_next_one_asks_about_it():
    env = await _employed()
    await _sql(env, "UPDATE hr_employees SET drawer_from = :d WHERE tenant_id = :t", d=LAST, t=env["tenant_id"])
    shift = await _shut(env, 120, LAST)
    await _held(env, shift, 50, "cashier")
    await lines(env, BEFORE)
    await decide(env, shift, 70, 120, month=BEFORE)
    await approved(env, BEFORE)
    await _made_short(env, shift, 50, "cashier")
    [line] = await lines(env)
    assert _said([line]) == [("undecided", 50, 0)] and line["added"] and line["held"]["new"] and line["held"]["within"]
    await decide(env, shift, 0, 50)
    await approved(env)
    assert (await net(env, BEFORE), await net(env)) == (2930, 3000)


@pytest.mark.parametrize("over,left", [(30, 70), (130, None)])
async def test_a_shift_that_was_over_is_short_of_that_much_less(over, left):
    env = await _employed()
    shift = await _shut(env, -over)
    await _held(env, shift, 100, "cashier")
    await _made_short(env, shift, 100, "cashier")
    rows = await lines(env)
    assert [D(x["amount"]) for x in rows] == ([left] if left else [])
    assert not rows or not rows[0]["held"]["within"], "100 of a shortage of 70 would be wrong to say"


async def test_a_payment_never_taken_gives_back_no_more_than_was_not_short():
    """What it says before it is done used to count the shift's own counting only, and promised all of it back."""
    env, customer = await _owing()
    env["employee"] = await hired(env)
    shift, payment = await _open_with_the_payment(env), await _paid(env, customer)
    await call(env, "POST", f"/shifts/{shift}/close", json={"closing_balance": "0"})
    await _held(env, shift, 50, "cashier")
    await _made_short(env, shift, 50, "cashier")
    [line] = await lines(env)
    await decide(env, shift, 150, line["amount"])
    assert _effect(await _ask(env, payment))[1:3] == (0, 150), "taken off until it is decided again"
    await approved(env)
    assert _effect(await _ask(env, payment))[:3] == (100, 100, 0), "50 of the 150 are short all the same"
    assert (await _never(env, payment)).status_code == 200
    assert [(r.record_type, r.amount) for r in await _sql(
        env, "SELECT record_type, amount FROM hr_advances WHERE tenant_id = :t AND status <> 'cancelled' ORDER BY created_at", t=env["tenant_id"])] == [("خصم", 150), ("مكافأة", 100)]


async def test_what_is_deducted_of_it_is_no_longer_the_shops_loss():
    env = await _shop(True)
    env["employee"] = await hired(env)
    shift = await _shut(env, 0)
    before = await _books(env)
    await _held(env, shift, 100, "cashier")
    await _made_short(env, shift, 100, "cashier")
    assert (await _moved(env, before))["cash_shortage"] == 100
    await lines(env)
    await decide(env, shift, 80, 100)
    await approved(env)
    assert (await _moved(env, before))["cash_shortage"] == 20 and await net(env, MONTH) == 2920
