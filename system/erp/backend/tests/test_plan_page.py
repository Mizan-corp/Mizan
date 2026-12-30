"""The settings' page of the plan: until when it is paid, what is used of it, and Mizan's receipts, for who runs the
workspace alone, and each workspace its own."""
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from tests.test_plan_end import _ends
from tests.test_ready_sales_pos import _client, _env, _sql
from tests.test_till_offline import cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _pay(env, *, amount: float, status="paid", months=3, days_ago=1) -> str:
    ref = f"T-{uuid.uuid4().hex[:8]}"
    await _sql(env, "INSERT INTO tenant_billing_invoices (id, tenant_id, invoice_ref, plan, billing_cycle, amount_egp, payment_method, status, paid_at, months) "
                    "VALUES (gen_random_uuid(), :t, :ref, 'pro', 'monthly', :a, 'instapay', :s, :at, :m)",
               t=env["tid"], ref=ref, a=amount, s=status, at=datetime.now(UTC) - timedelta(days=days_ago), m=months)
    return ref


async def test_the_page_says_until_when_and_what_was_paid():
    env = await _env()
    await _ends(env, -timedelta(days=47, hours=12))
    old, new = await _pay(env, amount=1500, months=0, days_ago=90), await _pay(env, amount=2697)
    await _pay(env, amount=0)               # a free period
    await _pay(env, amount=899, status="void")
    await _sql(env, "INSERT INTO storage_usage (tenant_id, measured_at, total_bytes, by_module) VALUES (:t, now(), 5452595, '{}')", t=env["tid"])
    async with _client() as c:
        h = env["h"]["manager"]
        page = (await c.get("/billing/plan", headers=h)).json()
        assert (page["plan"], page["ended"], page["limits"]["max_users"]) == ("pro", None, 15)
        assert page["days_left"] in (48, 49) and page["used"]["max_users"] >= 1 and page["used"]["max_storage_mb"] == 5.2
        assert [(p["ref"], p["months"], p["amount_egp"]) for p in page["paid"]] == [(new, 3, 2697), (old, 0, 1500)]
        settings = (await c.get("/settings/pages", headers=h)).json()
        assert settings["now"]["plan"]["ar"].startswith("المحترفين · لحد ")
        await _ends(env, timedelta(days=1))
        assert (await c.get("/settings/pages", headers=h)).json()["now"]["plan"]["en"] == "Ended: the system is view only"


async def test_receipts_are_the_shops_own_and_for_who_runs_it():
    env, other = await _env(), await _env()
    ref, theirs = await _pay(env, amount=2697), await _pay(other, amount=899)
    async with _client() as c:
        h = env["h"]["manager"]
        got = await c.get(f"/billing/invoices/{ref}/receipt.pdf", headers=h)
        assert got.status_code == 200 and ref in got.headers["content-disposition"] and got.content
        assert (await c.get(f"/billing/invoices/{theirs}/receipt.pdf", headers=h)).status_code == 404
        for path in ("/billing/plan", f"/billing/invoices/{ref}/receipt.pdf"):
            assert (await c.get(path, headers=env["h"]["cashier"])).status_code == 403
