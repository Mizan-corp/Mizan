"""What people are told of a transfer: that goods are coming, to who receives them there; that something didn't
arrive as sent, to who decides. One message for each event, opening the transfer. Callers commit."""
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import StockTransfer, StockTransferLine, Warehouse
from app.framework.settings import counted
from app.platform.auth.models.user import User, user_warehouses
from app.platform.notifications.write import add_notification, count, isolated, people
from app.platform.tenancy.context import bound_tenant_id

COMING, DIFFERENCE = "transfer_coming", "transfer_difference"


async def who_holds(db: AsyncSession, warehouse_id: uuid.UUID, user, *permissions: str) -> tuple[list, list]:
    """Who holds one of `permissions`, other than `user` if given: those put on the branch, and those who reach
    every branch."""
    held = await people(db, bound_tenant_id(), *permissions)
    there = set((await db.execute(select(user_warehouses.c.user_id).where(user_warehouses.c.warehouse_id == warehouse_id))).scalars())
    bosses = set((await db.execute(select(User.id).where(User.id.in_(held), User.is_manager.is_(True)))).scalars())
    bosses |= set(await people(db, bound_tenant_id(), "supervise"))
    others = [p for p in held if user is None or p != user.id]
    return [p for p in others if p in there], [p for p in others if p in bosses]


async def _places(db: AsyncSession, t: StockTransfer) -> tuple[str, str]:
    names = dict((await db.execute(select(Warehouse.id, Warehouse.name).where(
        Warehouse.id.in_((t.from_warehouse_id, t.to_warehouse_id))))).tuples().all())
    return isolated(names[t.from_warehouse_id]), isolated(names[t.to_warehouse_id])


async def coming(db: AsyncSession, t: StockTransfer, user, *permissions: str) -> None:
    """To who receives in that branch; when nobody works there, to who reaches every branch."""
    there, bosses = await who_holds(db, t.to_warehouse_id, user, *permissions)
    source, _ = await _places(db, t)
    n = await db.scalar(select(func.count(StockTransferLine.product_id.distinct())).where(StockTransferLine.transfer_id == t.id)) or 0
    who = isolated(t.carrier) if t.carrier else None
    for user_id in there or bosses:
        add_notification(
            db, tenant_id=bound_tenant_id(), user_id=user_id, type=COMING,
            title=(f"بضاعة جاية لك من {source}", f"Goods are coming to you from {source}"),
            body=(f"{counted(n, 'صنف واحد', 'صنفين', 'أصناف', 'صنف')}{f' مع {who}' if who else ''}. استلمها لما توصل.",
                  f"{count(n, 'product')}{f' with {who}' if who else ''}. Receive them when they arrive."),
            link=f"/inventory/transfers/{t.id}", data={"transfer": str(t.id)})


async def difference(db: AsyncSession, t: StockTransfer, user, permission: str) -> None:
    """To who may decide it: whoever reaches both branches."""
    there, bosses = await who_holds(db, t.to_warehouse_id, user, permission)
    at_source = set((await db.execute(select(user_warehouses.c.user_id).where(user_warehouses.c.warehouse_id == t.from_warehouse_id))).scalars())
    source, destination = await _places(db, t)
    for user_id in dict.fromkeys(bosses + [p for p in there if p in at_source]):
        add_notification(
            db, tenant_id=bound_tenant_id(), user_id=user_id, type=DIFFERENCE, severity="warning",
            title=(f"فيه فرق في التحويل {isolated(t.number)} محتاج قرارك", f"Transfer {isolated(t.number)} has a difference that needs your decision"),
            body=(f"من {source} إلى {destination}.", f"From {source} to {destination}."),
            link=f"/inventory/transfers/{t.id}", data={"transfer": str(t.id)})
