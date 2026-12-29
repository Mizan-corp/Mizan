"""What the settings' first page says of the shop's people (settings.json)."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.settings import Check, counted
from app.platform.auth.models.user import User
from app.platform.auth.services.branches import branches_of_users
from app.platform.tenancy.context import bound_tenant_id


async def _people(db: AsyncSession) -> tuple[int, tuple[str, str] | None]:
    """How many work here (not who was stopped), and who of them can't sell for want of a branch."""
    people = await db.scalar(select(func.count(User.id)).where(User.tenant_id == bound_tenant_id(), User.is_active.is_(True)))
    without = [uid for uid, u in (await branches_of_users(db)).items() if u["needs_branch"]]
    if not without:
        return people, None
    first = await db.scalar(select(User.full_name).where(User.id.in_(without)).order_by(User.full_name).limit(1))
    more = len(without) - 1
    return people, ((f"{first} و{counted(more, 'واحد كمان', 'اتنين كمان', 'كمان', 'كمان')} من غير فرع", f"{first} and {more} more have no branch")
                       if more else (f"{first} من غير فرع", f"{first} has no branch"))


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    people, without = await _people(db)
    line = counted(people, "واحد شغال", "اتنين شغالين", "شغالين", "شغال"), f"{people} active"
    return {"staff": (f"{line[0]} · {without[0]}", f"{line[1]} · {without[1]}") if without else line}


async def checks(db: AsyncSession) -> list[Check]:
    _, without = await _people(db)
    title, title_en = without or ("", "")
    return [Check("staff", not without, "فروع الموظفين", "Staff branches", title, title_en,
                  "الموظف من غير فرع مايقدرش يبيع ولا يفتح وردية.", "Without a branch, a person can't sell or open a shift.")]
