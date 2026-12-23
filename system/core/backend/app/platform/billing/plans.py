"""The plans as billing reads them: built from app/catalog/plans.json, never typed here."""
from __future__ import annotations

from typing import Any, Dict

from app.catalog.plans import TRIAL_DAYS, TRIAL_PLAN, annual_price, plans

PLANS_CONFIG: Dict[str, Dict[str, Any]] = {
    p["id"]: {
        "id": p["id"],
        "name": p["name"]["ar"],
        "name_en": p["name"]["en"],
        "price_monthly_egp": p["price_monthly_egp"],
        "price_annual_egp": annual_price(p),
        **p["limits"],
        "trial_days": TRIAL_DAYS if p["id"] == TRIAL_PLAN else 0,
        "popular": p["popular"],
        "tagline": p["tagline"]["ar"],
        "tagline_en": p["tagline"]["en"],
        "features": p["features"]["ar"],
        "features_en": p["features"]["en"],
    }
    for p in plans()
}


def get_plan(plan_id: str) -> Dict[str, Any]:
    """Retrieve plan configuration or default to trial."""
    return PLANS_CONFIG.get(plan_id.lower(), PLANS_CONFIG[TRIAL_PLAN])


def get_plan_limits(plan_id: str) -> Dict[str, Any]:
    """Return dictionary of numerical quotas for a plan."""
    plan = get_plan(plan_id)
    return {
        "max_users": plan["max_users"],
        "max_branches": plan["max_branches"],
        "max_monthly_sales": plan["max_monthly_sales"],
        "max_storage_mb": plan["max_storage_mb"],
    }
