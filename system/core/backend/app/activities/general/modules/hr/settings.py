"""The payroll rules on the settings pages (settings.json). They are kept in `hr_settings`, where the engine reads
them, and are said here as a shop says them (services/shop_rules.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.hr.services import payroll
from app.activities.general.modules.hr.services.payroll_engine import ANSWERS, SETTINGS, effective_settings
from app.activities.general.modules.hr.services.shop_rules import as_kept, as_said
from app.framework.settings import Refused


async def values(db: AsyncSession) -> dict[str, Any]:
    """Whether attendance is recorded is shown as the months are really paid: from it, whole, or not said yet (null)."""
    stored = await payroll.load_hr_settings(db)
    basis = await payroll.pay_basis(db, stored)
    return {**as_said(effective_settings(stored)), "records_attendance": {"attendance": "yes", "full": "no"}.get(basis)}


async def save(db: AsyncSession, changes: dict[str, Any], user) -> None:
    if problems := {key: ("اكتب رقم صحيح من غير كسور.", "Write a whole number.") for key, value in changes.items()
                    if key in SETTINGS and SETTINGS[key]["type"] is int and isinstance(value, float) and value != int(value)}:
        raise Refused(problems)
    new = {**await values(db), **changes}
    if new["apply_missing_checkout_penalty"] and new["missing_checkout_penalty_hours"] is None:
        raise Refused({"missing_checkout_penalty_hours": ("اكتب بيتخصم كام ساعة.", "Write how many hours are deducted.")})
    # An answer is changed, never taken back. One not given yet is asked before the first month it decides (payroll.unanswered).
    if emptied := {key: ("اختار أيوه أو لأ.", "Choose yes or no.") if key == "records_attendance"
                   else ("اكتب رقم. المرتبات بتتحسب بيه.", "Write a number. Salaries are worked out with it.")
                   for key in ANSWERS if changes.get(key, "") is None}:
        raise Refused(emptied)
    await payroll.save_rules(db, as_kept(changes), user)


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    said = await values(db)
    days = said["days_in_month"]
    by_days = (f"{days} يوم في الشهر", f"{days} days a month") if days else ("المرتب بيتقسم على كام يوم؟", "How many days is a salary divided by?")
    return {"payroll": {"yes": by_days, "no": ("المرتب كامل من غير حضور", "Full salary, no attendance")}
            .get(said["records_attendance"], ("المحل بيسجّل حضور؟", "Do you record attendance?"))}
