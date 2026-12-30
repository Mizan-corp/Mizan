"""The plan's monthly invoice limit never stops a sale.

At the limit a sale was refused with 403, so a till stopped mid-day with a customer waiting. Every
sale is now accepted: at the till, from the back office, a confirmed draft or quotation, and one synced
later from a till that was offline. Those who run the workspace (`settings`) are told instead, once at
80% of the month's invoices and once at the limit: a notification, the home and plans pages (from
/billing/subscription) and the digest. A cashier sees none of it. A trial or subscription that ended,
and a suspended workspace, still refuse.
"""
import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

from app.db.base import AsyncSessionLocal
from app.platform.automation_worker import runner
from app.platform.automation_worker.runner import run_job
from app.platform.billing.services import plan_gating
from app.platform.tenancy.context import current_tenant_id
from tests.test_ready_sales_pos import _body, _client, _env, _sql, cleanup_db_connections  # noqa: F401
from tests.test_route_security_sweep import _user

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

REAL = plan_gating.get_plan_limits


@pytest.fixture
def limit_of(monkeypatch):
    """Give every plan a monthly invoice limit of `n`."""
    def set_limit(n: int):
        monkeypatch.setattr(plan_gating, "get_plan_limits", lambda plan: {**REAL(plan), "max_monthly_sales": n})
    return set_limit


async def _sell(c, env, who="cashier", **kw):
    r = await c.post("/sales", json=_body(env, **kw), headers=env["h"][who])
    assert r.status_code == 200, r.text
    return r.json()


async def _notices(env, who: str) -> list[dict]:
    """The limit's notifications in this person's bell, oldest first."""
    async with _client() as c:
        r = await c.get("/notifications", headers=env["h"][who])
    assert r.status_code == 200, r.text
    return [n for n in reversed(r.json()["items"]) if (n["data"] or {}).get("invoice_limit")]


async def _confirmed(env) -> int:
    return (await _sql(env, "SELECT count(*) FROM sales WHERE status = 'confirmed'"))[0][0]


async def test_every_way_of_selling_goes_on_past_the_limit(limit_of):
    env = await _env()
    limit_of(1)
    async with _client() as c:
        await _sell(c, env)  # the month's last invoice in the plan
        await _sell(c, env)  # the till
        await c.post("/shifts/open", json={"warehouse_id": str(env["wh"]), "initial_amount": "0"}, headers=env["h"]["manager"])
        await _sell(c, env, "manager", is_credit=True, customer_id=str(env["customer"]))  # the back office
        for make, method, confirm in (("draft", "PUT", "confirm"), ("quotations", "POST", "confirm-quotation")):
            made = await c.post(f"/sales/{make}", json=_body(env), headers=env["h"]["cashier"])
            assert made.status_code == 200, made.text
            done = await c.request(method, f"/sales/{made.json()['id']}/{confirm}", headers=env["h"]["cashier"])
            assert done.status_code == 200, (make, done.text)
        # Rung up while the till was offline, sent when it's back, and once more after a lost answer.
        offline = {"local_id": str(uuid.uuid4()), "is_offline_sync": True}
        first, again = await _sell(c, env, **offline), await _sell(c, env, **offline)
        assert first["id"] == again["id"]
    assert await _confirmed(env) == 6


@pytest.mark.parametrize("why, sql", [
    ("trial", "UPDATE tenants SET plan = 'trial', trial_ends_at = now() - interval '1 day' WHERE id = :t"),
    ("paid", "UPDATE tenants SET plan = 'pro', paid_until = now() - interval '1 day' WHERE id = :t"),
    ("suspended", "UPDATE tenants SET status = 'suspended' WHERE id = :t"),
])
async def test_an_ended_or_suspended_workspace_still_refuses(why, sql):
    env = await _env()
    async with _client() as c:
        draft = (await c.post("/sales/draft", json=_body(env), headers=env["h"]["cashier"])).json()
        await _sql(env, sql, t=env["tid"])
        for call in (c.post("/sales", json=_body(env), headers=env["h"]["cashier"]),
                     c.put(f"/sales/{draft['id']}/confirm", headers=env["h"]["cashier"])):
            assert (await call).status_code == 403, why
    assert await _confirmed(env) == 0


async def test_who_runs_the_workspace_is_told_at_80_percent_and_at_the_limit_once(limit_of):
    env = await _env()
    limit_of(5)
    async with _client() as c:
        for _ in range(3):
            await _sell(c, env)
        assert await _notices(env, "manager") == []
        await _sell(c, env)
        [near] = await _notices(env, "manager")
        assert (near["data"]["invoice_limit"], near["data"]["used"], near["data"]["max"]) == ("near", 4, 5)
        assert (near["severity"], near["type"], near["link"]) == ("warning", "billing_alert", "/settings/plan")
        await _sell(c, env)
        _, reached = await _notices(env, "manager")
        assert (reached["data"]["invoice_limit"], reached["data"]["used"]) == ("reached", 5)
        for _ in range(2):
            await _sell(c, env)
    assert len(await _notices(env, "manager")) == 2
    for n in (near, reached):  # each says how many, and that selling goes on, in both languages
        assert "من 5" in n["title"] and "of 5" in n["title_en"]
        assert "البيع مستمر" in n["body"] and "Sales carry on" in n["body_en"]
    assert reached["title"].startswith("وصلت إلى حد") and "used up" in reached["title_en"]
    assert await _notices(env, "cashier") == []


async def test_two_tills_crossing_the_limit_together_write_one_notice(limit_of):
    limit_of(5)
    for _ in range(3):
        env = await _env()
        async with _client() as c:
            for _ in range(3):
                await _sell(c, env)
            await asyncio.gather(_sell(c, env), _sell(c, env, "cashier2"))
        kinds = [n["data"]["invoice_limit"] for n in await _notices(env, "manager")]
        assert kinds.count("near") <= 1 and kinds.count("reached") == 1, kinds


async def test_a_bigger_plan_starts_again_and_an_unlimited_one_never_says(limit_of):
    env = await _env()
    limit_of(1)
    async with _client() as c:
        await _sell(c, env)
        limit_of(3)
        await _sell(c, env)          # 2 of 3: 66%
        assert len(await _notices(env, "manager")) == 1
        await _sell(c, env)          # 3 of 3
        assert [n["data"]["max"] for n in await _notices(env, "manager")] == [1, 3]
        free = await _env()
        limit_of(REAL("enterprise")["max_monthly_sales"])
        await _sell(c, free)
    assert await _notices(free, "manager") == []


async def test_a_notice_that_fails_doesnt_fail_the_sale(limit_of, monkeypatch):
    env = await _env()
    limit_of(1)

    async def broken(*a, **k):
        raise RuntimeError("no count")

    monkeypatch.setattr(plan_gating, "monthly_invoice_count", broken)
    async with _client() as c:
        sale = await _sell(c, env)
    assert sale["invoice_number"] and await _confirmed(env) == 1


async def test_a_workspace_already_past_it_hears_when_the_erp_opens(limit_of):
    env = await _env()
    async with _client() as c:
        for _ in range(2):
            await _sell(c, env)
        limit_of(1)  # invoices made without the sales screens (a clinic's), or before this release
        for who in ("cashier", "manager"):
            assert (await c.post("/notifications/generate-system-alerts", headers=env["h"][who])).status_code == 200
    [n] = await _notices(env, "manager")
    assert n["title"] == "تجاوزت حد فواتير الباقة: 2 من 1 هذا الشهر" and n["title_en"] == "Past your plan's invoices for this month: 2 of 1"
    assert await _notices(env, "cashier") == []


async def test_the_plans_page_and_home_read_it_from_the_subscription(limit_of):
    env = await _env()
    limit_of(5)
    async with _client() as c:
        for used, notice in ((3, None), (4, "near"), (5, "reached"), (6, "reached")):
            while await _confirmed(env) < used:
                await _sell(c, env)
            sub = (await c.get("/billing/subscription", headers=env["h"]["manager"])).json()
            quota = sub["quotas"]["monthly_sales"]
            assert (quota["used"], quota["max"], quota["notice"]) == (used, 5, notice)
        assert (await c.get("/billing/subscription", headers=env["h"]["cashier"])).status_code == 403


NIGHTLY = datetime(2026, 12, 31, 22, 0, 5, tzinfo=UTC)  # Cairo's midnight: January there already


async def _digests(env) -> dict[str, list[str]]:
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        with patch.object(runner, "_now", lambda: NIGHTLY):
            assert (await run_job("generate_daily_metrics_digest", s))["status"] == "success"
    out = {}
    async with _client() as c:
        for who in ("manager", "accountant", "cashier"):
            items = (await c.get("/notifications", headers=env["h"][who])).json()["items"]
            out[who] = [(n["body"], n["body_en"]) for n in items if n["type"] == "system"]
    return out


async def _in_december(env, n: int) -> None:
    """`n` sales in the month of NIGHTLY, and an accountant: they read reports and don't run the workspace."""
    env["h"]["accountant"] = await _user(env["tid"], "accountant")
    async with _client() as c:
        for _ in range(n):
            await _sell(c, env)
    await _sql(env, "UPDATE sales SET created_at = :at WHERE tenant_id = :t", t=env["tid"], at=NIGHTLY - timedelta(hours=10))


async def test_the_digest_says_it_to_those_who_run_the_workspace_only(limit_of):
    env = await _env()
    await _in_december(env, 4)
    limit_of(5)
    got = await _digests(env)
    # One digest each, the same but for the line; the month is the one of the day it tells about. It has the
    # day's sales in it, so a cashier gets none.
    [(ar, en)], [(ar_accountant, en_accountant)] = got["manager"], got["accountant"]
    assert ar == ar_accountant + " فواتير الشهر في الباقة: 4 من 5، والبيع مكمّل بعد الحد. تقدر تكبّر الباقة من صفحة الباقات."
    assert en == en_accountant + " The month's invoices in your plan: 4 of 5. Sales carry on past the limit; upgrade from the plans page."
    assert got["cashier"] == []


async def test_the_digest_doesnt_mention_it_under_80_percent(limit_of):
    env = await _env()
    await _in_december(env, 3)
    limit_of(5)
    got = await _digests(env)
    assert got["manager"] == got["accountant"] and len(got["manager"]) == 1 and got["cashier"] == []
    assert "الباقة" not in got["manager"][0][0]
