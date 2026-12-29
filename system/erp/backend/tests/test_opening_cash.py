"""What a shift is offered to open with: what the branch's last shift left in its drawer, and who left it."""
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from app.activities.general.modules.pos.left_in_drawer import next_finds
from tests.test_offline_sold_at import _opened, cleanup_db_connections  # noqa: F401  (a fixture)
from tests.test_ready_sales_pos import _client, _env, _sql

SARA, OMAR = uuid.uuid4(), uuid.uuid4()
DAY = datetime(2026, 12, 28, tzinfo=UTC)


def _shift(who, opened: float, closed: float | None, left=None, opened_with=0):
    """`opened`, `closed`: hours since the first day began."""
    return SimpleNamespace(cashier_id=who, started_at=DAY + timedelta(hours=opened), closed_at=closed and DAY + timedelta(hours=closed),
                           next_day_drawer=None if left is None else D(left), initial_amount=D(opened_with))


@pytest.mark.parametrize("shifts,who,left", [
    ([], SARA, None),
    ([_shift(SARA, 9, 17, "419.50")], OMAR, "419.50"),
    # One drawer, two cashiers in turn: Sara's 100 went to Omar's shift, though he wrote no opening cash.
    ([_shift(SARA, 9, 16, "100"), _shift(OMAR, 16, 23, "419.50")], SARA, "419.50"),
    # A drawer each, closed five minutes apart: each finds their own, also once the other has opened.
    ([_shift(SARA, 9, 22, "419.50"), _shift(OMAR, 10, 22.1, "300")], SARA, "419.50"),
    ([_shift(SARA, 9, 22, "419.50"), _shift(OMAR, 10, 22.1, "300"), _shift(SARA, 33, None, opened_with="419.50")], OMAR, "300"),
    ([_shift(SARA, 9, 22, "419.50"), _shift(OMAR, 10, 22.1, "300"), _shift(OMAR, 33, None, opened_with="419.50")], SARA, "300"),
    # It is in the drawer of a shift that is open now.
    ([_shift(SARA, 9, 22, "419.50"), _shift(OMAR, 33, None, opened_with="419.50")], SARA, None),
    # Handed over: closed and opened at one moment.
    ([_shift(OMAR, 1, 8, "50"), _shift(SARA, 9, 15, "250", "50"), _shift(OMAR, 15, 23, "80", "250")], SARA, "80"),
])
def test_who_opens_finds_what_was_left_in_their_drawer(shifts, who, left):
    found = next_finds(shifts, who)
    assert (found and str(found.next_day_drawer)) == left


def test_a_shift_nobody_counted_leaves_nothing_to_offer():
    found = next_finds([_shift(SARA, 9, 22, "419.50"), _shift(SARA, 33, 57)], SARA)
    assert found.next_day_drawer is None  # the last one's, unknown: not what an older one left


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
async def test_the_amount_comes_with_who_left_it_and_a_handover_is_not_offered_again():
    env = await _env()
    await _opened(env, datetime.now(UTC) - timedelta(hours=8))
    cashier, manager = env["h"]["cashier"], env["h"]["manager"]
    async with _client() as c:
        async def left(h) -> dict:
            return (await c.get("/shifts/last-drawer", params={"warehouse_id": str(env["wh"])}, headers=h)).json()

        assert await left(manager) == {"amount": None, "cashier_name": None, "closed_at": None}  # that shift is still open
        me = (await c.get("/auth/me", headers=manager)).json()["id"]
        r = await c.post(f"/shifts/{env['shift']}/transfer", json={"to_user_id": me, "amount": "250.50"}, headers=manager)
        assert r.status_code == 200, r.text
        assert (await left(cashier))["amount"] is None  # it is in the manager's drawer now
        (mine,) = await _sql(env, "SELECT id FROM shifts WHERE cashier_id = :u AND status = 'open'", u=uuid.UUID(me))
        r = await c.post(f"/shifts/{mine[0]}/close", json={"closing_balance": "519.50", "next_day_drawer": "419.50"}, headers=manager)
        assert r.status_code == 200, r.text
        found = await left(cashier)
        assert (found["amount"], bool(found["cashier_name"]), bool(found["closed_at"])) == ("419.50", True, True)
