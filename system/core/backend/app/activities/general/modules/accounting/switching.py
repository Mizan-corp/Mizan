"""What turning Accounting on or off does, said before it is saved (framework/shape.py)."""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import opening_entry
from app.platform.tenancy.context import bound_tenant_id


async def says(db: AsyncSession, part: str, on: bool) -> tuple[str, str] | None:
    opened = await opening_entry(db, bound_tenant_id()) is not None  # without one there are no missing days to offer (services/gap.py)
    if not on:
        ar, en = "اللي هيحصل وهي مقفولة مش هينزل في الدفاتر.", "What happens while it's off won't go into the books."
        return (f"{ar} لما تشغّلها تاني هنعرض عليك تسجّله بتاريخه.", f"{en} When you turn it on again, you can post it on its own dates.") if opened else (ar, en)
    if not opened and await db.scalar(text("SELECT EXISTS (SELECT 1 FROM acc_entries WHERE tenant_id = :t)"), {"t": bound_tenant_id()}):
        return ("اللي حصل وهي مقفولة مش في الدفاتر. من دلوقتي كل حاجة بتتسجل هتنزل لوحدها.",
                "What happened while it was off isn't in the books. From now on, what you record goes in by itself.")
    return None  # the first time; or the screen shows the missing days themselves, once it is on
