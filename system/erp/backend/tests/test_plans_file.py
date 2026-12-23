"""One plans file (app/catalog/plans.json): billing enforces it, and the APIs serve it unchanged."""
from app.catalog import plans as plan_file
from app.catalog import sectors
from app.platform.billing.plans import PLANS_CONFIG, get_plan_limits


def test_billing_reads_the_file():
    assert list(PLANS_CONFIG) == [p["id"] for p in plan_file.plans()]
    for p in plan_file.plans():
        cfg = PLANS_CONFIG[p["id"]]
        assert get_plan_limits(p["id"]) == p["limits"]
        assert cfg["price_monthly_egp"] == p["price_monthly_egp"]
        assert cfg["price_annual_egp"] == p["price_monthly_egp"] * 10
        assert cfg["features"] == p["features"]["ar"] and cfg["features_en"] == p["features"]["en"]
        assert "allowed_module_categories" not in cfg  # every activity on every plan
    assert PLANS_CONFIG["trial"]["trial_days"] == plan_file.TRIAL_DAYS == 14


def test_prices_and_limits_billing_enforced_before_the_single_file():
    assert {k: v["price_monthly_egp"] for k, v in PLANS_CONFIG.items()} == {
        "trial": 0, "starter": 450, "pro": 850, "enterprise": 1950}
    assert {k: (v["max_users"], v["max_branches"], v["max_monthly_sales"], v["max_storage_mb"])
            for k, v in PLANS_CONFIG.items()} == {
        "trial": (3, 1, 100, 1024),
        "starter": (5, 1, 500, 5120),
        "pro": (15, 3, 5000, 20480),
        "enterprise": (99999, 999, 9999999, 102400),
    }


def test_no_second_plan_list():
    assert not hasattr(sectors, "PLANS") and not hasattr(sectors, "TRIAL_DAYS")

