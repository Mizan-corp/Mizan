"""The plan's monthly invoice limit counts confirmed sales invoices only (app/catalog/plans.json).

Quotations, drafts, returns, cancelled invoices, the sample data and last month's invoices never
count; a sale partly or fully returned still does. The limit is checked whenever a sale becomes a
confirmed invoice (a new sale, a confirmed draft, a confirmed quotation), never for drafts or
quotations, and its message says what counts.
"""
import os
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import insert, select

from app.activities.general.modules.sales.models.sale import Sale, SaleStatus
from app.activities.general.modules.sales.routes import sales as sale_routes
from app.activities.general.modules.sales.services import sales as sales_service
from app.catalog.plans import invoice_limit_text
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User, user_warehouses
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
async def test_the_limit_refuses_the_next_invoice_and_says_what_counts(limit_of):
    env = await _env()
    limit_of(2)
    async with AsyncSessionLocal() as s:
        await sales_service.create_quotation(s, _sale(env), env["cashier_id"])
        await sales_service.create_draft_sale(s, _sale(env), env["cashier_id"])
    cancelled = await _sale_now(env)
    async with AsyncSessionLocal() as s:
        await sales_service.cancel_sale(s, cancelled.id, env["cashier_id"])
    returned = await _sale_now(env)
    async with AsyncSessionLocal() as s:
        await sales_service.return_sale(s, returned.id, env["cashier_id"])
    async with AsyncSessionLocal() as s:  # one confirmed invoice so far (the returned one): room for one more
        await plan_gating.check_sales_volume_limit(s, env["tenant_id"])
    await _sale_now(env)
    async with AsyncSessionLocal() as s:
        with pytest.raises(HTTPException) as refused:
            await plan_gating.check_sales_volume_limit(s, env["tenant_id"])
    assert refused.value.status_code == 403
    counts, rule = invoice_limit_text("ar")
    assert "(2/2)" in refused.value.detail and counts in refused.value.detail and rule in refused.value.detail

    async with AsyncSessionLocal() as s:  # what the owner panel and the ERP show
        usage = await plan_gating.get_tenant_limits_and_usage(s, env["tenant_id"])
    assert usage["usage"]["current_monthly_sales"] == 2
    assert usage["quotas"]["monthly_sales"] == {"used": 2, "max": 2, "percentage": 100.0}


@pytest.mark.asyncio
async def test_confirming_a_draft_or_quotation_is_held_to_the_limit(limit_of):
    env = await _env()
    async with AsyncSessionLocal() as s:
        await s.execute(insert(user_warehouses).values(user_id=env["cashier_id"], warehouse_id=env["warehouse_id"]))
        await s.commit()
    await _sale_now(env)
    limit_of(1)
    async with AsyncSessionLocal() as s:  # saving drafts and quotations is never limited
        q = await sales_service.create_quotation(s, _sale(env), env["cashier_id"])
        d = await sales_service.create_draft_sale(s, _sale(env), env["cashier_id"])
    for confirm in (lambda s, u: sale_routes.confirm_draft(d.id, db=s, current_user=u),
                    lambda s, u: sale_routes.confirm_quotation(q.id, None, db=s, current_user=u)):
        async with AsyncSessionLocal() as s:
            user = (await s.execute(select(User).where(User.id == env["cashier_id"]))).scalar_one()
            with pytest.raises(HTTPException) as refused:
                await confirm(s, user)
            assert refused.value.status_code == 403
    assert await _count(env) == 1
