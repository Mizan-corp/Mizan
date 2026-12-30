"""A sale a till kept, the server refused, and somebody takes off the device.

The server never had it: all it can know is what the device says of it, its total, the cash in it and its products. That is
written in the audit trail, on the shift it was sold in, and nowhere else. It is never money: no total, report or drawer
counts it. A drawer with that cash in it closes with a surplus, and this row is what explains it.

Deleted for good, it takes a reason, stands under «محتاج مراجعة» and tells who may cancel a sale there. Back in the cart
(«رجّع الأصناف للسلة») it is an ordinary row: it is usually sold again a minute later."""
import uuid
from decimal import Decimal

from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.transfers.messages import who_holds
from app.activities.general.modules.pos.stopped_till import stand_in
from app.core.exceptions import BusinessError
from app.platform.audit.service import log
from app.platform.notifications.write import add_notification, isolated
from app.platform.tenancy.clock import TZ
from app.platform.tenancy.context import bound_tenant_id

DELETED, TO_CART = "kept_sale_deleted", "kept_sale_to_cart"


class KeptLine(BaseModel):
    name: str = Field(max_length=500)
    qty: Decimal = Field(ge=0, lt=10**9)


class LetGo(BaseModel):
    local_id: uuid.UUID
    warehouse_id: uuid.UUID
    cashier_id: uuid.UUID | None = Field(None, description="Whose sale it was, when that isn't who takes it off: a colleague whose access is stopped.")
    shift_id: uuid.UUID | None = None
    sold_at: AwareDatetime
    total: Decimal | None = Field(None, ge=0, lt=10**10)
    cash: Decimal | None = Field(None, ge=0, lt=10**10)
    lines: list[KeptLine] = Field(default_factory=list, max_length=500)
    refused: str | None = Field(None, max_length=1000, description="Why the server refused it.")
    reason: str | None = Field(None, max_length=200)
    to_cart: bool = False


class WasRecorded(BaseModel):
    """Its number, when it had been recorded after all: then nothing was written."""
    recorded: str | None


async def let_go(db: AsyncSession, user, said: LetGo) -> str | None:
    """Writes it once, however often it is sent. The invoice's number when that sale was recorded after all (its answer
    was lost): nothing is written then."""
    reason = (said.reason or "").strip()
    if not said.to_cart and len(reason) < 2:
        raise BusinessError("اكتب سبب الحذف الأول")
    cashier = await stand_in(db, user, said.cashier_id) if said.cashier_id and said.cashier_id != user.id else user
    if number := await _recorded(db, said.local_id):
        return number
    action = TO_CART if said.to_cart else DELETED
    ids = {"t": bound_tenant_id(), "id": str(said.local_id), "a": action, "u": cashier.id, "w": said.warehouse_id, "s": said.shift_id, "at": said.sold_at}
    if await db.scalar(text("SELECT 1 FROM audit_log WHERE tenant_id = :t AND entity_type = 'shift' AND action_type = :a AND CAST(details AS jsonb)->>'local_id' = :id LIMIT 1"), ids):
        return None
    shift = await db.scalar(text("SELECT id FROM shifts WHERE tenant_id = :t AND cashier_id = :u AND warehouse_id = :w AND (id = CAST(:s AS uuid) OR started_at <= :at) "
                                 "ORDER BY id = CAST(:s AS uuid) DESC NULLS LAST, started_at DESC LIMIT 1"), ids)
    sold = said.sold_at.astimezone(TZ)
    await log(db, "shift", action, user.id, user.full_name, shift, {
        "local_id": str(said.local_id), "kept_by": cashier.full_name, "sold_at": f"{sold:%d/%m/%Y %H:%M}",
        **{k: f"{v:.2f}" for k, v in (("kept_total", said.total), ("kept_cash", said.cash)) if v is not None},
        "kept_lines": [f"{x.name} × {x.qty.normalize():f}" for x in said.lines],
        **({"refused": said.refused} if said.refused else {}),
    }, reason or None, branch_id=said.warehouse_id)
    if not said.to_cart:
        await _tell(db, user, cashier, said, reason, sold)
    return None


async def _recorded(db: AsyncSession, local_id: uuid.UUID) -> str | None:
    """The number of the sale a till kept under this id, once a sending of it that is under way has ended: the lock is the one
    recording it takes (`of_request` in sales/services/record.py). Another copy of this request waits here too."""
    ids = {"t": bound_tenant_id(), "id": local_id}
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"sale:{ids['t']}:request:{local_id}"})
    return await db.scalar(text("SELECT invoice_number FROM sales WHERE tenant_id = :t AND local_id = :id"), ids)


async def deleted_of(db: AsyncSession, shift) -> tuple[int, Decimal]:
    """How many were deleted of a shift's, and the cash the device said was in them. The workspace is the shift's own: the nightly auto-close has none bound."""
    row = (await db.execute(text("SELECT COUNT(*) AS n, COALESCE(SUM(CAST(CAST(details AS jsonb)->>'kept_cash' AS numeric)), 0) AS cash FROM audit_log WHERE tenant_id = :t "
                                 "AND created_at >= :since AND entity_type = 'shift' AND action_type = :a AND entity_id = :s"),
                            {"t": shift.tenant_id, "since": shift.started_at, "a": DELETED, "s": shift.id})).one()
    return row.n, row.cash


async def _tell(db: AsyncSession, user, cashier, said: LetGo, reason: str, sold) -> None:
    branch = await db.scalar(text("SELECT name FROM warehouses WHERE tenant_id = :t AND id = :w"), {"t": bound_tenant_id(), "w": said.warehouse_id})
    total, cash = (f"{x or 0:,.2f}" for x in (said.total, said.cash))
    there, bosses = await who_holds(db, said.warehouse_id, user, "sales:cancel")
    for user_id in dict.fromkeys([*bosses, *there]):
        if user_id == user.id:
            continue
        add_notification(
            db, tenant_id=bound_tenant_id(), user_id=user_id, type=DELETED, severity="warning",
            title=("فاتورة اتحذفت من غير ما تتسجّل", "A sale was deleted without being recorded"),
            body=(f"{isolated(user.full_name)} حذف من الجهاز فاتورة بـ {total} ج.م، كاش منها {cash}. باعها {isolated(cashier.full_name)} في {isolated(branch)} "
                  f"يوم {sold:%d/%m} الساعة {sold:%H:%M}. السبب: {isolated(reason)}. لو الكاش في الدرج، هيطلع زيادة في ورديته.",
                  f"{isolated(user.full_name)} deleted a sale of EGP {total} from the device, {cash} of it cash. {isolated(cashier.full_name)} sold it at "
                  f"{isolated(branch)} on {sold:%d/%m} at {sold:%H:%M}. Reason: {isolated(reason)}. If the cash is in the drawer, his shift closes with a surplus."),
            link=f"/audit?kind=look&branch={said.warehouse_id}", data={"local_id": str(said.local_id)})
