"""The payroll rules as a shop says them on its settings page, and as the engine keeps them
(payroll_engine.SETTINGS). Most are the same; three are told in other words:

- `late_hour_costs`: what an hour late costs in all. The engine doesn't pay the hour itself and deducts its
  multiplier's hours on top, so 1.5 here is a multiplier of 0.5 there.
- `default_shift`: one shift, "10:00-18:00"; the engine keeps its two ends.
- `weekend_day`: the day's name; the engine keeps Python's number.
"""
from decimal import Decimal
from typing import Any

from app.activities.general.modules.hr.services.payroll_engine import SETTINGS

WEEK = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
SHIFT = ("default_shift_start_hour", "default_shift_end_hour")
IN_OTHER_WORDS = {"late_penalty_multiplier", "weekend_day", *SHIFT}


def as_said(kept: dict[str, Any]) -> dict[str, Any]:
    """The engine's settings (effective_settings) as the page shows them, without `records_attendance`: what it
    means while the shop hasn't said is payroll.pay_basis's to answer."""
    on_top, ends = kept["late_penalty_multiplier"], [kept[key] for key in SHIFT]
    plain = {key: float(value) if isinstance(value, Decimal) else value for key, value in kept.items()
             if key not in IN_OTHER_WORDS and key != "records_attendance"}
    return {**plain, "late_hour_costs": None if on_top is None else float(1 + on_top),
            "default_shift": "-".join(ends) if all(ends) else "", "weekend_day": WEEK[kept["weekend_day"]]}


def as_kept(said: dict[str, Any]) -> dict[str, Any]:
    """What was changed on the page, for the engine. None is a rule taken away."""
    out = {key: value for key, value in said.items() if key in SETTINGS and key not in IN_OTHER_WORDS}
    if "records_attendance" in said:
        out["records_attendance"] = said["records_attendance"] == "yes"
    if "weekend_day" in said:
        out["weekend_day"] = WEEK.index(said["weekend_day"])
    if "late_hour_costs" in said:
        costs = said["late_hour_costs"]
        out["late_penalty_multiplier"] = None if costs is None else Decimal(str(costs)) - 1
    if "default_shift" in said:
        out |= zip(SHIFT, said["default_shift"].split("-") if said["default_shift"] else (None, None))
    return out
