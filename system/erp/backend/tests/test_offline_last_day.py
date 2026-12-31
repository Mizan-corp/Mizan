"""A medicine sold without a connection on its last day, and sent after midnight, was sold while it was good: the goods
are gone and the money is in the drawer, so the sale is judged by the day it was made. That day is the one the server can
prove (pos/offline.saved_at), never the one the device says. Any other sale is judged by today. One that is proven to have
waited, of a box that had expired all the same, is recorded with no batch for somebody to look at (sales/services/short.py)."""
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.activities.general.modules.pos.offline import _sign
from app.platform.tenancy import clock
from app.platform.tenancy.context import current_tenant_id
from tests.midday import midday  # noqa: F401
from tests.test_order_is_a_sale import _sql
from tests.test_prescription_every_road import _pharmacy, _sold
from tests.test_reporting import _client
from tests.test_site_order_ledger import cleanup_db_connections, pytestmark  # noqa: F401

MINUTE = timedelta(minutes=1)


async def _shelf(**batches: date) -> dict:
    """A pharmacy with 2 boxes in each of these batches, by the last day of each. Its shift opened two days ago."""
    env = await _pharmacy(requires_prescription=False)
    await _sql(env, "DELETE FROM batches_lots WHERE tenant_id = :t", t=env["tenant_id"])
    for name, last_day in batches.items():
        await _sql(env, "INSERT INTO batches_lots (id, tenant_id, product_id, warehouse_id, batch_number, expiry_date, qty, status) "
                        "VALUES (gen_random_uuid(), :t, :p, :w, :b, :e, 2, 'active')",
                   t=env["tenant_id"], p=env["product_id"], w=env["warehouse_id"], b=name, e=last_day)
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '2 days' WHERE tenant_id = :t", t=env["tenant_id"])
    # Counted before that too: a sale from before a count changes no batch.
    await _sql(env, "UPDATE warehouse_product_status SET known_since = now() - interval '3 days', counted_at = now() - interval '3 days' WHERE tenant_id = :t",
               t=env["tenant_id"])
    return env


async def _left(env) -> dict:
    rows = await _sql(env, "SELECT batch_number, qty FROM batches_lots WHERE tenant_id = :t", t=env["tenant_id"])
    return {row["batch_number"]: int(row["qty"]) for row in rows}


def _offer(env, at: datetime) -> dict:
    """The medicine's price as the server signed it at the till's last connection."""
    current_tenant_id.set(env["tenant_id"])
    said = at.astimezone(UTC).isoformat(timespec="seconds")
    return {"at": said, "retail": "114.00", "wholesale": "114.00", "sig": _sign(env["product_id"], Decimal("114"), Decimal("114"), said)}


async def _send(env, offer: dict | None = None, **said) -> tuple:
    body = {**_sold(env), "local_id": str(uuid.uuid4()), **said}
    body["items"][0]["offer"] = offer
    async with _client() as c:
        r = await c.post("/sales", headers=env["h"], json=body)
    return r.status_code, r.json()


def _kept(sold: datetime) -> dict:
    """What the till says of a sale it kept (lib/offline.ts, withAge)."""
    return {"created_at": sold.isoformat(), "saved_seconds_ago": max(0, int((datetime.now(UTC) - sold).total_seconds()))}


async def test_one_sold_on_its_last_day_is_taken_after_midnight_from_its_own_batch():
    midnight = clock.day_start(clock.today())
    env = await _shelf(OLD=clock.today() - timedelta(days=1), NEW=clock.today() + timedelta(days=300))
    synced, sold = midnight - 40 * MINUTE, midnight - 30 * MINUTE

    status, sale = await _send(env, _offer(env, synced), **_kept(sold))
    assert status == 200, sale
    assert await _left(env) == {"OLD": 1, "NEW": 2}
    # The same shelf, sold from now: the box that is still good.
    status, sale = await _send(env)
    assert status == 200, sale
    assert await _left(env) == {"OLD": 1, "NEW": 1}


async def test_one_sold_on_its_last_day_is_taken_when_its_time_is_not():
    """A sale made before the shift it is sent into is dated when it arrives (sold_at.py). Its goods are gone all the same."""
    midnight = clock.day_start(clock.today())
    env = await _shelf(OLD=clock.today() - timedelta(days=1))
    await _sql(env, "UPDATE shifts SET started_at = now() WHERE tenant_id = :t", t=env["tenant_id"])
    status, sale = await _send(env, _offer(env, midnight - 40 * MINUTE), **_kept(midnight - 30 * MINUTE))
    assert status == 200, sale
    assert await _left(env) == {"OLD": 1}


async def test_what_a_device_says_never_sells_one_that_had_expired():
    today, yesterday = clock.today(), clock.today() - timedelta(days=1)
    midnight = clock.day_start(today)
    env = await _shelf(OLD=yesterday)
    before = _offer(env, midnight - 40 * MINUTE)
    evening = _kept(midnight - 30 * MINUTE)
    for why, offer, said in (
        ("sold now", None, {}),
        ("sold now, at a price of before midnight", before, {}),
        ("only a time, and it didn't wait on the till", before, {"created_at": evening["created_at"]}),
        ("nothing the server signed", None, evening),
        ("a signature moved to another day", {**_offer(env, midnight), "at": before["at"]}, evening),
        ("kept on the till, and sold after midnight", before, {"created_at": evening["created_at"], "saved_seconds_ago": 0}),
    ):
        status, refused = await _send(env, offer, **said)
        assert status == 409 and "صلاحيتها منتهية" in refused["detail"], (why, status, refused)

    # It did wait, and what is left had expired: the till had a connection today, or it had expired the day before it was sold.
    looks = "SELECT 1 FROM audit_log WHERE tenant_id = :t AND entity_type = 'sold_short'"
    for n, (offer, last_day) in enumerate(((_offer(env, midnight), yesterday), (before, yesterday - timedelta(days=1))), start=1):
        await _sql(env, "UPDATE batches_lots SET expiry_date = :e WHERE tenant_id = :t", e=last_day, t=env["tenant_id"])
        status, sale = await _send(env, offer, **evening)
        assert status == 200, sale
        assert await _left(env) == {"OLD": 2}  # nothing that has expired leaves its batch
        assert len(await _sql(env, looks, t=env["tenant_id"])) == n
