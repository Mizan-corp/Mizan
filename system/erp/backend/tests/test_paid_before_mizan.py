"""What a customer paid before the shop had Mizan: it comes off his bill and is owed to him until then, and no drawer,
account, shift or cash report here ever took it. Given back, it is real money out."""
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from app.activities.general.modules.accounting.posting import held as posting
from app.activities.general.modules.accounting.services import reports
from app.activities.general.modules.finance.services.accounts import DRAWER, Place
from app.activities.general.modules.sales.services import held
from app.activities.general.modules.sales.services.record import Source
from app.db.base import AsyncSessionLocal
from app.platform.audit import actions
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.test_books_gap import _catch_up, _missing, _on
from tests.test_money_before_bill import (  # noqa: F401
    OTHER,
    TICKET,
    _another_user,
    _back,
    _correct,
    _do,
    _held,
    _key,
    _open_shift,
    _refused,
    _reports,
    _shift,
    _take,
    cleanup_db_connections,
)
from tests.test_own_money import _post
from tests.test_paid_before_on_a_sale import _bill, _paid, _return
from tests.test_ready_finance import _client, _one, _sql, _ws, pytestmark  # noqa: F401
from tests.test_reporting import _token

DAY = clock.today() - timedelta(days=4)


async def _before(env, amount, press="old", record=TICKET, on=DAY, user=None, **kw) -> held.HeldPayment:
    return await _do(env, held.write_before, Source("repairs", record), D(str(amount)), on, request=_key(f"{press}{record}"), branch=env["warehouse_id"],
                     label="مقدم صيانة MNT-1", name="منى علي", phone="01012345678", user=user or env["users"]["admin"], **kw)


async def _fix(env, payment, amount, press="fix", user=None, **kw):
    return await _correct(env, payment.id, press=press, amount=amount and D(amount), method=held.BEFORE, user=user or env["users"]["admin"], **kw)


async def _expected(env) -> D:
    return D(str((await _shift(env))["expected_balance"]))


async def _agree(env, owed) -> None:
    """«المطابقة» of what is owed to customers who paid before a bill."""
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        check = next(i for i in (await reports.reconciliation(s, env["tenant_id"]))["items"] if i["key"] == "customer_deposits")
    assert (D(str(check["operational"])), D(str(check["ledger"])), check["ok"]) == (D(owed), D(owed), True)


async def _equity(env) -> D:
    return await _one(env, "SELECT COALESCE(SUM(l.debit - l.credit), 0) FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id "
                           "JOIN acc_entries e ON e.id = l.entry_id WHERE l.tenant_id = :t AND a.role = 'opening_equity' AND e.source_type = 'held_payment'",
                      t=env["tenant_id"])


@pytest.mark.parametrize("books", ["on", "off", "posted later", "opened before", "opened after"])
async def test_from_the_day_it_is_written_to_the_day_it_goes_back(books):
    """Written wrong and put right, used by a bill, the bill returned, and given back from the drawer with cash taken here."""
    env = await _ws(accounting=books in ("on", "opened before", "posted later"))
    if books in ("opened before", "posted later"):
        await _post(env, "/accounting/opening", who="accountant", date=str(clock.today() - timedelta(days=5)))
    if books == "posted later":
        await _on(env, False)
    kept = books in ("on", "opened before", "opened after")

    async def agree(owed):
        if kept and (books != "opened after" or opened):
            await _agree(env, owed)

    opened, start = False, await _expected(env)
    wrong, never = await _before(env, 500), await _before(env, 40, record=OTHER)
    assert (wrong.shift_id, wrong.safe_id, wrong.wallet_id, wrong.paid_on) == (None, None, None, DAY), "a shift is open, and it isn't its"
    await agree(540)
    if books == "opened after":
        await _on(env, True)
        await _post(env, "/accounting/opening", who="accountant", date=str(clock.today()))
        opened = True
        await agree(540)
    right = await _fix(env, wrong, "300")
    assert (right.method, right.paid_on, right.replaces_id) == ("before", DAY, wrong.id)
    await agree(340)
    await _fix(env, never, None, press="never", record=OTHER)
    assert (await _held(env, OTHER)).payments == []
    await agree(300)
    assert await _expected(env) == start

    await _take(env, 100)
    sale = await _bill(env, price="250", payments=[])
    assert await _paid(env, sale.id) == {"held": D("250")}
    assert [(p.method, p.left) for p in (await _held(env)).payments] == [("before", D("50")), ("cash", D("100"))], "the oldest is used first"
    await agree(150)
    await _return(env, sale.id)
    assert (await _held(env)).total == D("400")
    await agree(400)
    assert await _expected(env) == start + 100, "only the cash taken here"

    uses = await _back(env, before_from=DRAWER)
    assert {(u.amount, u.method) for u in uses} == {(D("100"), None), (D("300"), "cash")}
    assert (await _held(env)).total == 0 and await _expected(env) == start - 300
    await agree(0)
    if books == "posted later":
        await _on(env, True)
        assert await _missing(env)
        await _catch_up(env)
        assert not await _missing(env)
        kept = True
        await agree(0)
    if books in ("on", "opened before", "posted later"):
        assert await _equity(env) == D("300"), "what was handed over before the books were here, and nothing else"
    flow = {ln["key"]: (D(str(ln["in"])), D(str(ln["out"]))) for ln in (await _reports(env))[1]["lines"]}
    assert (flow["held_payment"], flow["held_back"]) == ((D("100"), D("0")), (D("0"), D("400")))


@pytest.mark.parametrize("accounting", [True, False])
async def test_it_is_in_nothing_that_counts_todays_money(accounting):
    env = await _ws(accounting)

    async def today() -> tuple:
        profit, flow = await _reports(env)
        return await _shift(env), profit["net_profit"], [flow[k] for k in ("lines", "total_in", "total_out")]

    was = await today()
    await _before(env, 300)
    assert await today() == was


async def test_who_writes_it_and_which_day():
    env = await _ws()
    desk = await _another_user(env, "repairs:manage", "repairs:bill", "sales:return")
    await _refused(_before(env, 300, user=desk), 403, "صلاحية المالية")
    for day in (clock.today(), clock.today() + timedelta(days=1)):
        await _refused(_before(env, 300, on=day), 400, "قبل النهارده")
    old = await _before(env, 300, user=env["users"]["boss"])  # a manager without `finance`
    await _refused(_fix(env, old, "200", user=desk), 403, "صلاحية المالية")
    await _refused(_fix(env, old, "200", paid_on=clock.today()), 400, "قبل النهارده")
    earlier = DAY - timedelta(days=3)
    right = await _fix(env, old, "200", paid_on=earlier)  # not only by who wrote it: no drawer of his has it
    assert (right.amount, right.paid_on) == (D("200"), earlier)
    assert (await _fix(env, old, "200", paid_on=earlier)).id == right.id, "the same press again"


async def test_the_same_press_twice_writes_it_once():
    env = await _ws()
    first = await _before(env, 300)
    assert (await _before(env, 300)).id == first.id
    for other in ({"amount": 200}, {"amount": 300, "on": DAY - timedelta(days=1)}):
        await _refused(_before(env, **other), 409, "بأرقام مختلفة")
    gone = await _fix(env, first, None)
    assert gone.cancelled_at and (await _fix(env, first, None)).id == first.id and (await _held(env)).total == 0


async def test_money_taken_here_and_paid_before_never_turn_into_each_other():
    env = await _ws()
    old, new = await _before(env, 300), await _take(env, 100)
    await _refused(_correct(env, new.id, method="before", paid_on=DAY, user=env["users"]["admin"]), 409, "مابيتقلبوش")
    await _refused(_correct(env, old.id, method="cash", user=env["users"]["admin"]), 409, "مابيتقلبوش")
    await _refused(_take(env, 50, press="p9", method="before"), 400, "طريقة الدفع")
    assert (await _held(env)).total == D("400")


async def test_it_goes_back_only_from_a_place_somebody_names():
    env = await _ws(accounting=True)
    await _before(env, 300)
    for named in ({}, {"before_from": Place("bank")}, {"before_from": Place("card", env["safe_id"])}):
        await _refused(_back(env, 100, **named), 400, "اختار هترجع منين")
    with pytest.raises(ValueError):
        await posting.on_held_given_back(None, use=SimpleNamespace(id=1, tenant_id=env["tenant_id"], method=None), payment=SimpleNamespace(method="before"))
    await _agree(env, 300)

    safe = Place("cash", env["safe_id"])
    had = await _one(env, "SELECT balance FROM safes WHERE id = :i", i=env["safe_id"])
    use, = await _back(env, 120, before_from=safe)
    assert (use.method, use.safe_id) == ("cash", env["safe_id"])
    assert await _one(env, "SELECT balance FROM safes WHERE id = :i", i=env["safe_id"]) == had - 120
    assert [u.id for u in await _back(env, 120, before_from=safe)] == [use.id]
    await _refused(_back(env, 120, before_from=DRAWER), 409, "بأرقام مختلفة")
    await _agree(env, 180)


async def test_who_makes_returns_gives_it_back_and_a_drawer_pays_only_what_it_has():
    env = await _ws(accounting=True)
    till, desk = await _another_user(env, "sales:return"), await _another_user(env, "repairs:manage", "repairs:bill")
    for who in (till, desk):
        await _open_shift(env, who, "200")
    await _before(env, 300)
    await _refused(_back(env, 100, user=desk, before_from=DRAWER), 403, "صلاحية المرتجعات")
    await _refused(_back(env, 300, user=till, before_from=DRAWER), 400, "اختار مكان تاني")
    await _back(env, 200, user=till, before_from=DRAWER)  # no choice of another place, so it takes no `finance`
    said, = await _sql(env, "SELECT details FROM audit_log WHERE action_type = 'give_back' AND tenant_id = :t", t=env["tenant_id"])
    assert "paid_into" not in said.details, "it came into no drawer here"
    await _agree(env, 100)


async def test_it_can_stay_on_his_account():
    env = await _ws(accounting=True)
    await _before(env, 300)
    await _do(env, held.put_on_account, Source("repairs", TICKET), None, request=_key("acc"), customer=env["customer_id"])
    await _agree(env, 0)
    assert await _one(env, "SELECT balance FROM customers WHERE id = :i", i=env["customer_id"]) == D("-300")


async def test_what_the_owner_and_the_customer_read():
    env = await _ws()
    old = await _before(env, 300)
    row, = await _sql(env, "SELECT entity_type, action_type, details FROM audit_log WHERE entity_id = :i", i=old.id)
    said = actions.action_of(row.entity_type, row.action_type)
    assert said.look and not said.routine and DAY.isoformat() in row.details
    never = await _before(env, 40, record=OTHER)
    await _fix(env, never, None, record=OTHER, reason="ماكانش دافع")
    _, off = await _sql(env, "SELECT action_type, reason FROM audit_log WHERE entity_id = :i ORDER BY created_at", i=never.id)
    said = actions.action_of("held_payment", off.action_type)
    assert (off.action_type, off.reason) == ("before_off", "ماكانش دافع") and said.look and not said.routine
    async with _client() as c:
        r = await c.get(f"/sales/held/{old.id}/receipt", params={"token": _token(env["users"]["admin"], env["tenant_id"], scope="print")})
    assert r.status_code == 200, r.text
    paper = r.text.split("</style>")[-1]
    assert f"{DAY:%d/%m/%Y}" in paper and "المدفوع" in paper and not any(word in paper for word in ("before", "ميزان", "مدفوع كاش"))
