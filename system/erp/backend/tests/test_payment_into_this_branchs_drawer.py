"""A customer's cash goes into the drawer of the branch it was taken in. The owner had one open in two branches and collected in
Maadi: the main branch's drawer got it, and Maadi closed with money nobody could explain (QA, r702)."""
import asyncio
import uuid
from decimal import Decimal as D

import pytest

from app.activities.general.modules.contacts import service as contacts
from app.activities.general.modules.pos import service as pos
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bind_tenant
from tests.test_ready_finance import _client, _one, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _call, _shop
from tests.test_sale_lock_order import _cross, _until_it_waits

BRANCHES = ("warehouse_id", "warehouse2_id")


async def _open(env, branch: str, who: str = "admin") -> str:
    async with _client() as c:
        r = await c.post("/shifts/open", headers=env["h"][who], json={"warehouse_id": str(env[branch]), "initial_amount": "0"})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


async def _two_drawers(accounting: bool = False) -> tuple[dict, dict[str, str]]:
    """The admin with a drawer open in each branch, and a customer who owes 300."""
    env = await _shop(accounting)
    first = await _one(env, "SELECT id FROM shifts WHERE warehouse_id = :w AND cashier_id = :u AND status = 'open'", w=env["warehouse_id"], u=env["users"]["admin"])
    r = await _call(env, "PUT", f"/customers/{env['customer_id']}/balance", json={"balance": "300"})
    assert r.status_code == 200, r.text
    return env, {"warehouse_id": str(first), "warehouse2_id": await _open(env, "warehouse2_id")}


async def _cash(env, drawers: dict[str, str]) -> list[D]:
    return [D(str((await _call(env, "GET", f"/shifts/{shift}/summary")).json()["expected_balance"])) for shift in drawers.values()]


async def _collect(env, **body):
    return await _call(env, "POST", f"/customers/{env['customer_id']}/payments", json={"amount": "50", **body})


async def _nothing_moved(env, drawers) -> bool:
    return (await _cash(env, drawers) == [0] * len(drawers) and await _one(env, "SELECT count(*) FROM customer_payments WHERE tenant_id = :t", t=env["tenant_id"]) == 0
            and await _one(env, "SELECT balance FROM customers WHERE id = :c", c=env["customer_id"]) == 300)


@pytest.mark.parametrize("accounting", [True, False])
async def test_it_goes_into_the_drawer_of_the_branch_it_was_taken_in(accounting):
    env, drawers = await _two_drawers(accounting)
    held = [D("0"), D("0")]
    for i, branch in enumerate(BRANCHES):  # each in turn: whichever was opened first, or comes first
        r = await _collect(env, warehouse_id=str(env[branch]))
        assert r.status_code == 200, r.text
        held[i] += 50
        assert await _cash(env, drawers) == held
        paid = uuid.UUID(r.json()["id"])
        assert str(await _one(env, "SELECT shift_id FROM customer_payments WHERE id = :p", p=paid)) == drawers[branch]
        assert await _one(env, "SELECT branch_id FROM audit_log WHERE entity_id = :p AND action_type = 'create'", p=paid) == env[branch]
        if accounting:
            assert await _one(env, "SELECT warehouse_id FROM acc_entries WHERE source_id = :p", p=paid) == env[branch]
    # Cancelled, it leaves the drawer it went into.
    r = await _call(env, "POST", f"/customers/payments/{paid}/reverse", json={"reason": "اتسجلت غلط"})
    assert r.status_code == 200, r.text
    assert await _cash(env, drawers) == [50, 0]


async def test_an_invoice_of_another_branch_is_paid_where_the_customer_stands():
    env, drawers = await _two_drawers()
    r = await _call(env, "POST", "/sales", json={"warehouse_id": str(env["warehouse_id"]), "customer_id": str(env["customer_id"]), "is_credit": True,
                                                 "items": [{"product_id": str(env["product_id"]), "qty": 1, "unit_price": "100"}]})
    assert r.status_code == 200, r.text
    sale = r.json()["id"]
    r = await _collect(env, warehouse_id=str(env["warehouse2_id"]), sale_id=sale)
    assert r.status_code == 200, r.text
    assert await _cash(env, drawers) == [0, 50]
    assert await _one(env, "SELECT paid_amount FROM sales WHERE id = :s", s=uuid.UUID(sale)) == 50


async def test_with_none_open_there_it_is_refused_and_the_other_drawer_is_left_alone():
    env, drawers = await _two_drawers()
    r = await _call(env, "POST", f"/shifts/{drawers.pop('warehouse2_id')}/close", json={"closing_balance": "0"})
    assert r.status_code == 200, r.text
    await _open(env, "warehouse2_id", who="boss")  # a colleague's drawer there isn't his either
    r = await _collect(env, warehouse_id=str(env["warehouse2_id"]))
    assert r.status_code == 400 and "فرع ٢" in r.json()["detail"], r.text
    r = await _collect(env)  # a page from before the branch was sent
    assert r.status_code == 400 and "حدّث الصفحة" in r.json()["detail"], r.text
    assert await _nothing_moved(env, drawers)
    r = await _collect(env, warehouse_id=str(env["warehouse2_id"]), safe_id=str(env["safe_id"]))
    assert r.status_code == 200, r.text
    assert await _cash(env, drawers) == [0]


async def test_a_shift_being_closed_is_given_no_cash_after_it_was_counted(monkeypatch):
    env, drawers = await _two_drawers()
    said = {}

    async def ask(name: str, request) -> None:
        said[name] = await request

    await _cross(monkeypatch, pos, "compute_summary",  # stopped once the drawer is counted, before the shift is closed
                 ask("close", _call(env, "POST", f"/shifts/{drawers['warehouse2_id']}/close", json={"closing_balance": "0"})),
                 ask("pay", _collect(env, warehouse_id=str(env["warehouse2_id"]))))
    assert said["close"].status_code == 200, said["close"].text
    assert said["pay"].status_code == 400 and "مفيش وردية مفتوحة" in said["pay"].json()["detail"], said["pay"].text
    assert await _nothing_moved(env, drawers)


async def test_a_payment_already_being_recorded_is_counted_in_the_closing():
    env, drawers = await _two_drawers()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await contacts.receive_payment(s, env["customer_id"], D("50"), await s.get(User, env["users"]["admin"]), warehouse_id=env["warehouse2_id"])
        closing = asyncio.ensure_future(_call(env, "POST", f"/shifts/{drawers['warehouse2_id']}/close", json={"closing_balance": "50"}))
        await _until_it_waits(closing)
        assert not closing.done()
        await s.commit()
    r = await closing
    assert r.status_code == 200, r.text
    assert await _one(env, "SELECT expected_balance FROM shifts WHERE id = :s", s=uuid.UUID(drawers["warehouse2_id"])) == 50
    assert await _one(env, "SELECT difference FROM shifts WHERE id = :s", s=uuid.UUID(drawers["warehouse2_id"])) == 0


async def test_a_sale_its_return_and_a_quotation_keep_to_their_branch():
    """The other ways cash reaches a drawer, with one open in each branch."""
    env, drawers = await _two_drawers()
    items = [{"product_id": str(env["product_id"]), "qty": 1, "unit_price": "100"}]
    here = {"warehouse_id": str(env["warehouse2_id"]), "items": items}
    r = await _call(env, "POST", "/sales", json={**here, "payment_method": "cash"})
    assert r.status_code == 200, r.text
    sale = r.json()["id"]
    assert await _cash(env, drawers) == [0, 100]
    r = await _call(env, "POST", f"/sales/{sale}/return", json={})
    assert r.status_code == 200, r.text
    assert await _cash(env, drawers) == [0, 0]
    r = await _call(env, "POST", "/sales", json={**here, "payment_method": "cash"})
    assert r.status_code == 200 and (await _call(env, "PUT", f"/sales/{r.json()['id']}/cancel")).status_code == 200, r.text
    assert await _cash(env, drawers) == [0, 0]
    r = await _call(env, "POST", "/sales/quotations", json=here)
    assert r.status_code in (200, 201), r.text
    r = await _call(env, "POST", f"/sales/{r.json()['id']}/confirm-quotation", json={"destination": "drawer"})
    assert r.status_code == 200, r.text
    assert await _cash(env, drawers) == [0, 100]
