"""What turning Accounting on or off does, said before it is saved (framework/shape.py)."""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import bound_tenant_id


async def says(db: AsyncSession, part: str, on: bool) -> tuple[str, str] | None:
    # Until #794: nothing catches up what is missed.
    if not on:
        return "اللي هيحصل وهي مقفولة مش هينزل في الدفاتر لوحده.", "What happens while it's off won't go into the books by itself."
    if await db.scalar(text("SELECT EXISTS (SELECT 1 FROM acc_entries WHERE tenant_id = :t)"), {"t": bound_tenant_id()}):
        return ("اللي حصل وهي مقفولة مش في الدفاتر. من دلوقتي كل حاجة بتتسجل هتنزل لوحدها.",
                "What happened while it was off isn't in the books. From now on, what you record goes in by itself.")
    return None  # the first time
