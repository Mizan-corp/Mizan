"""A sale that the valid batches can't cover (pharmacy batches): the refusal says how much is missing. And the day a batch
stops being valid is the shop's."""
import os
import uuid
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.activities.pharmacy.modules.batches.service import take
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.test_order_is_a_sale import _sql
from tests.test_prescription_every_road import PRESCRIPTION, _pharmacy, _till
from tests.test_print_receipt import cleanup_db_connections  # noqa: F401
from tests.test_reporting import _client, _scenario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.mark.parametrize("qty, said", [("10.000", "10"), ("200", "200"), ("2.500", "2.5")])
async def test_what_is_missing_is_a_plain_number(qty, said):
    env = await _scenario()
    leaving = SimpleNamespace(id=uuid.uuid4(), movement_type="sale", qty=Decimal(qty), product_id=env["product_id"], warehouse_id=env["warehouse2_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        with pytest.raises(HTTPException) as refused:
            await take(s, leaving)
    assert refused.value.status_code == 409 and refused.value.detail.endswith(f"الناقص {said}")


async def test_a_medicine_stops_being_sold_at_midnight_in_cairo(monkeypatch):
    """Its last day is 31 December. The server's own day went on being that until 2 am, and it was sold."""
    env = await _pharmacy()
    await _sql(env, "UPDATE tenants SET active_modules = active_modules || '[\"batches\"]' WHERE id = :t", t=env["tenant_id"])
    await _sql(env, "UPDATE batches_lots SET expiry_date = :e WHERE tenant_id = :t", e=date(2026, 12, 31), t=env["tenant_id"])

    async def said() -> tuple:
        async with _client() as c:
            get = {path: (await c.get(path, headers=env["h"])).json() for path in ("/pharmacy/drugs", "/pharmacy/summary", "/pharmacy/batches", "/modules/batches", "/modules/batches/expiring")}
        drug = next(d for d in get["/pharmacy/drugs"] if d["id"] == str(env["product_id"]))
        left = {row["days_left"] for path in ("/pharmacy/batches", "/modules/batches", "/modules/batches/expiring") for row in get[path]}
        return Decimal(str(drug["sellable_qty"])), drug["nearest_expiry"], get["/pharmacy/summary"]["expired_batches"], left

    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 31, 23, 30, tzinfo=clock.TZ))
    assert (await _till(env, PRESCRIPTION))[0] == 200
    assert await said() == (49, "2026-12-31", 0, {0})

    monkeypatch.setattr(clock, "now", lambda: datetime(2027, 1, 1, 0, 30, tzinfo=clock.TZ))
    status, refused = await _till(env, PRESCRIPTION)
    assert status == 409 and "صلاحيتها منتهية" in refused["detail"], refused
    assert await said() == (0, None, 2, {-1})
