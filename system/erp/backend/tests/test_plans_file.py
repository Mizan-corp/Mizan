"""One plans file (app/catalog/plans.json): billing enforces it, and the APIs serve it unchanged."""
import json

import pytest

from app.catalog import plans as plan_file
from app.catalog import sectors
from app.platform.billing.plans import PLANS_CONFIG, get_plan_limits


def test_billing_reads_the_file():
    assert list(PLANS_CONFIG) == [p["id"] for p in plan_file.plans()]
    for p in plan_file.plans():
        cfg = PLANS_CONFIG[p["id"]]
        assert get_plan_limits(p["id"]) == p["limits"]
        assert cfg["price_monthly_egp"] == p["price_monthly_egp"]
        by_agreement = p["price_monthly_egp"] is None
        assert cfg["price_annual_egp"] == (None if by_agreement else p["price_monthly_egp"] * 10)
        assert cfg["features"] == p["features"]["ar"] and cfg["features_en"] == p["features"]["en"]
        assert "allowed_module_categories" not in cfg  # every activity on every plan
    assert PLANS_CONFIG["trial"]["trial_days"] == plan_file.TRIAL_DAYS == 14


def test_approved_prices_and_limits():
    assert {k: v["price_monthly_egp"] for k, v in PLANS_CONFIG.items()} == {
        "trial": 0, "starter": 449, "pro": 899, "enterprise": None}
    assert (PLANS_CONFIG["starter"]["price_annual_egp"], PLANS_CONFIG["pro"]["price_annual_egp"]) == (4490, 8990)
    assert plan_file.DATA["setup"]["price_egp"] == 1500
    assert {k: (v["max_users"], v["max_branches"], v["max_monthly_sales"], v["max_storage_mb"])
            for k, v in PLANS_CONFIG.items()} == {
        "trial": (3, 1, 100, 1024),
        "starter": (5, 1, 500, 5120),
        "pro": (15, 3, 5000, 20480),
        "enterprise": (99999, 999, 9999999, 102400),
    }


def test_a_plan_by_agreement_has_no_price_to_charge():
    """Enterprise: no list price, so no invoice amount and no online checkout, whatever the caller."""
    from app.platform.billing.services import subscriptions

    assert subscriptions.PAID_PLANS == ("starter", "pro", "enterprise")
    assert subscriptions.ONLINE_PLANS == ("starter", "pro")
    assert subscriptions.monthly_price("enterprise") is None
    for cycle in ("monthly", "annual"):
        with pytest.raises(ValueError):
            subscriptions.invoice_amount("enterprise", cycle)


def test_the_plan_copy_promises_nothing_unbuilt():
    text = json.dumps(plan_file.DATA["plans"] + plan_file.DATA["comparison"], ensure_ascii=False)
    for word in ("VPS", "Dedicated", "dedicated", "خادم", "Custom", "custom domain", "نطاق", "SSL",
                 "ccount manager", "مدير حساب", ".exe"):
        assert word not in text, word


def test_no_second_plan_list():
    assert not hasattr(sectors, "PLANS") and not hasattr(sectors, "TRIAL_DAYS")

