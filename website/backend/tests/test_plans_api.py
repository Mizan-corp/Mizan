"""The website's plans API serves the one plans file (app/catalog/plans.json)."""
import pytest

from app.catalog import plans as plan_file
from app.platform.billing.plans import PLANS_CONFIG


@pytest.mark.asyncio
async def test_the_website_plans_api_serves_the_file():
    from website_api.routers.signup import list_plans

    body = await list_plans()
    assert body["trial_days"] == plan_file.TRIAL_DAYS
    assert [p["id"] for p in body["plans"]] == list(PLANS_CONFIG)
    assert [p["price_annual_egp"] for p in body["plans"]] == [0, 4500, 8500, 19500]
    assert body["invoice_limit"] == plan_file.DATA["invoice_limit"]
