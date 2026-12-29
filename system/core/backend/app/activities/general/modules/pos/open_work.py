"""What is unfinished at the tills, for whoever turns the module off (framework/composition.py): open shifts, whose drawers
nobody has counted, and tills not heard from for a while, which may hold sales the server never got."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.general.modules.pos.models import Shift, ShiftStatus
from app.activities.general.modules.pos.offline import away_since
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bound_tenant_id


async def open_work(db: AsyncSession) -> list[dict]:
    """`{at}` in a text is its `at`, which the screen writes in its own way."""
    rows = (await db.execute(
        select(Shift, User.full_name, Warehouse.name).outerjoin(User, User.id == Shift.cashier_id)
        .outerjoin(Warehouse, Warehouse.id == Shift.warehouse_id)
        .where(Shift.tenant_id == bound_tenant_id(), Shift.status == ShiftStatus.open).order_by(Shift.started_at))).all()
    out = []
    for shift, name, branch in rows:
        name, branch = name or "؟", branch or "؟"
        out.append({"text": f"وردية {name} لسه مفتوحة ({branch}، من {{at}})", "text_en": f"{name}'s shift is still open ({branch}, since {{at}})",
                    "at": shift.started_at.isoformat()})
        if seen := away_since(shift):
            out.append({"text": f"جهاز {name} ما اتصلش من {{at}}، وممكن يكون عليه فواتير لسه ما اتبعتتش",
                        "text_en": f"{name}'s device was last connected at {{at}}, and may hold sales it hasn't sent yet", "at": seen.isoformat()})
    return out
