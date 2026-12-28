"""Mizan's plans, read from plans.json: the one place prices, the trial, limits and plan copy live.

Billing enforces the limits (app/platform/billing/plans.py builds PLANS_CONFIG from here), except the
monthly invoices, which never stop a sale and only tell those who run the workspace; the
signup API serves the file, and the frontends import the same JSON (system/core/frontend/src/lib/plans.ts).
"""
import json
from pathlib import Path
from typing import Any

DATA: dict[str, Any] = json.loads(Path(__file__).with_name("plans.json").read_text(encoding="utf-8"))

TRIAL_PLAN: str = DATA["trial"]["plan"]
TRIAL_DAYS: int = DATA["trial"]["days"]
ANNUAL_MONTHS: int = DATA["annual_months_charged"]
UNLIMITED_FROM: dict[str, int | None] = DATA["unlimited_from"]


def plans() -> list[dict[str, Any]]:
    return DATA["plans"]


def annual_price(plan: dict[str, Any]) -> int | None:
    """A year costs `annual_months_charged` months; None for a plan sold by agreement."""
    monthly = plan["price_monthly_egp"]
    return None if monthly is None else monthly * ANNUAL_MONTHS


def invoice_limit_text(lang: str = "ar") -> tuple[str, str]:
    """What the monthly invoice limit counts, and the rule (what doesn't count), in `lang`."""
    rule = DATA["invoice_limit"]
    return rule["counts"][lang], rule["rule"][lang]


def public_plans() -> dict[str, Any]:
    """The file as the website's plans API serves it: every plan with its yearly price."""
    return {
        **{k: v for k, v in DATA.items() if not k.startswith("_")},
        "plans": [{**p, "price_annual_egp": annual_price(p)} for p in plans()],
        "trial_days": TRIAL_DAYS,
    }
