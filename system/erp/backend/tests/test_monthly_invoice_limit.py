"""The plan's monthly invoice limit counts confirmed sales invoices only (app/catalog/plans.json).

Quotations, drafts, returns, cancelled invoices, the sample data and last month's invoices never
count; a sale partly or fully returned still does. Reaching it never refuses a sale:
test_invoice_limit_sells_on.py.
"""
import os
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import insert, select

from app.activities.general.modules.sales.models.sale import Sale, SaleStatus
from app.activities.general.modules.sales.services import sales as sales_service
from app.catalog.plans import invoice_limit_text
from app.db.base import AsyncSessionLocal
from app.platform.billing.services import plan_gating

from tests.test_money_flows_sales import _env, _sale

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()


async def _count(env) -> int:
    async with AsyncSessionLocal() as s:
        return await plan_gating.monthly_invoice_count(s, env["tenant_id"])


async def _sale_now(env, qty="1"):
    async with AsyncSessionLocal() as s:
        return await sales_service.create_sale(s, _sale(env, qty=qty), env["cashier_id"])


@pytest.fixture
def limit_of(monkeypatch):
    """Give the workspace's plan a monthly invoice limit of `n`."""
    def set_limit(n: int):
        real = plan_gating.get_plan_limits
        monkeypatch.setattr(plan_gating, "get_plan_limits", lambda plan: {**real(plan), "max_monthly_sales": n})
    return set_limit


@pytest.mark.asyncio
async def test_a_confirmed_sale_counts():
    env = await _env()
    assert await _count(env) == 0
    await _sale_now(env)
    assert await _count(env) == 1


@pytest.mark.asyncio
async def test_a_quotation_does_not_count_until_it_is_confirmed():
    env = await _env()
    async with AsyncSessionLocal() as s:
        q = await sales_service.create_quotation(s, _sale(env), env["cashier_id"])
    assert await _count(env) == 0
    async with AsyncSessionLocal() as s:
        await sales_service.confirm_quotation(s, q.id, env["cashier_id"])
    assert await _count(env) == 1


@pytest.mark.asyncio
async def test_a_draft_does_not_count_until_it_is_confirmed():
    env = await _env()
    async with AsyncSessionLocal() as s:
        d = await sales_service.create_draft_sale(s, _sale(env), env["cashier_id"])
    assert await _count(env) == 0
    async with AsyncSessionLocal() as s:
        await sales_service.confirm_draft_sale(s, d.id, env["cashier_id"])
    assert await _count(env) == 1


@pytest.mark.asyncio
async def test_a_return_never_counts_and_the_returned_sale_still_does():
    env = await _env()
    full = await _sale_now(env, qty="2")
    partial = await _sale_now(env, qty="2")
    async with AsyncSessionLocal() as s:
        await sales_service.return_sale(s, full.id, env["cashier_id"])
    async with AsyncSessionLocal() as s:
        await sales_service.partial_return_sale(s, partial.id, {"items": [{"product_id": str(env["product_id"]), "qty": "1"}]},
                                                env["cashier_id"])
    async with AsyncSessionLocal() as s:
        returns = (await s.execute(select(Sale).where(Sale.status == SaleStatus.returned))).scalars().all()
    assert len(returns) == 2
    assert await _count(env) == 2


@pytest.mark.asyncio
async def test_a_cancelled_invoice_does_not_count():
    env = await _env()
    sale = await _sale_now(env)
    assert await _count(env) == 1
    async with AsyncSessionLocal() as s:
        await sales_service.cancel_sale(s, sale.id, env["cashier_id"])
    assert await _count(env) == 0


@pytest.mark.asyncio
async def test_sample_data_and_last_months_invoices_do_not_count():
    env = await _env()
    async with AsyncSessionLocal() as s:
        base = {"tenant_id": env["tenant_id"], "warehouse_id": env["warehouse_id"], "cashier_id": env["cashier_id"],
                "status": SaleStatus.confirmed, "total": Decimal("10"), "net_total": Decimal("10")}
        await s.execute(insert(Sale), [
            {**base, "id": uuid.uuid4(), "invoice_number": f"DEMO-{uuid.uuid4().hex[:8]}", "is_demo": True},
            {**base, "id": uuid.uuid4(), "invoice_number": f"OLD-{uuid.uuid4().hex[:8]}",
             "created_at": plan_gating.month_start() - timedelta(minutes=1)},
            {**base, "id": uuid.uuid4(), "invoice_number": f"NEW-{uuid.uuid4().hex[:8]}",
             "created_at": plan_gating.month_start()},
        ])
        await s.commit()
    assert await _count(env) == 1  # only the one made since the month began (Cairo time)


@pytest.mark.asyncio
async def test_what_the_owner_panel_and_the_erp_show_goes_past_the_limit(limit_of):
    env = await _env()
    limit_of(2)
    returned = await _sale_now(env)
    async with AsyncSessionLocal() as s:
        await sales_service.return_sale(s, returned.id, env["cashier_id"])
    for used, notice in ((2, "reached"), (3, "reached")):
        await _sale_now(env)
        async with AsyncSessionLocal() as s:
            usage = await plan_gating.get_tenant_limits_and_usage(s, env["tenant_id"])
        assert usage["usage"]["current_monthly_sales"] == used
        assert usage["quotas"]["monthly_sales"] == {"used": used, "max": 2, "percentage": 100.0, "notice": notice}


@pytest.mark.parametrize("used, limit, level", [
    (0, 500, None), (399, 500, None), (400, 500, "near"), (499, 500, "near"), (500, 500, "reached"), (900, 500, "reached"),
    (79, 100, None), (80, 100, "near"), (9_000_000, 9_999_999, None), (0, 0, None),
])
def test_when_it_is_near_or_reached(used, limit, level):
    assert plan_gating.invoice_limit_level(used, limit) == level


def test_the_rule_says_selling_goes_on():
    """Every page that prints the plans prints this rule (plans.json)."""
    assert "لا يتوقف البيع" in invoice_limit_text("ar")[1]
    assert "never stop a sale" in invoice_limit_text("en")[1]
