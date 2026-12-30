"""What was counted in a drawer and isn't left in it when its shift closes: where it went.

The closing asks, and never waits for an answer: still in the drawer (then it is what is left), in a safe, or with the
owner or a manager of the branch, by name. Whoever closes says it, so they needn't be able to see the finances: they
read the names of the safes and nothing else. With no answer the shift says that nobody said.

Its money is a deposit of the shift's: into the safe, or into the person's own (finance's `safes.hold`). The one made at the
closing is told from a revenue delivery's by that one's drawer row, written with it. `shifts.deposit_received_by` stays the
manager who approved the closing with a password: a name somebody picked isn't that."""
import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, model_validator
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessError
from app.framework.events import notify
from app.platform.notifications.write import add_notification, isolated
from app.platform.tenancy.context import bound_tenant_id

NOTICE = "shift_rest"
# Cash safes: not a bank, nor what somebody holds.
SAFES = "SELECT id, name FROM safes WHERE tenant_id = :t AND is_active AND COALESCE(safe_type, 'cash') NOT IN ('bank', 'person')"


class RestTo(BaseModel):
    to: Literal["drawer", "safe", "person"]
    id: uuid.UUID | None = None  # the safe's or the person's

    @model_validator(mode="after")
    def _named(self):
        if (self.id is None) != (self.to == "drawer"):
            raise ValueError("a safe or a person is named by its id")
        return self


async def safes(db: AsyncSession) -> list[dict]:
    return [{"id": str(r.id), "name": r.name} for r in (await db.execute(text(f"{SAFES} ORDER BY created_at, id"), {"t": bound_tenant_id()})).all()]  # noqa: S608


async def takers(db: AsyncSession, shift) -> list:
    """The owner and whoever approves closings in the shift's branch."""
    from app.activities.general.modules.pos.service import can_approve
    from app.platform.auth.models.user import User, user_warehouses
    from app.platform.permissions.access import load_acting

    of: dict = {}
    for user_id, branch in (await db.execute(select(user_warehouses.c.user_id, user_warehouses.c.warehouse_id))).all():
        of.setdefault(user_id, set()).add(branch)
    out = []
    for user in (await db.execute(select(User).where(User.tenant_id == shift.tenant_id, User.is_active.is_(True)).order_by(User.full_name).limit(500))).scalars().all():
        await load_acting(db, user)
        # A supervisor put on other branches only isn't this one's, though he reaches it.
        if can_approve(user) and (user.is_manager or shift.warehouse_id in of.get(user.id, {shift.warehouse_id})):
            out.append(user)
    return out


async def put(db: AsyncSession, shift, amount: Decimal, rest: RestTo | None, user, manager=None) -> dict:
    """Once the shift is closed: `amount`, what isn't left in the drawer, goes where it was said. What the audit trail says of it."""
    from app.activities.general.modules.finance.services import safes as finance

    if amount <= 0:
        return {}
    if rest is None and manager is not None:  # not said: the shop's one safe, or else with the manager, as `went` says it
        found = await safes(db)
        if len(found) != 1:
            return {"rest": str(amount), "rest_to": manager.full_name}
        rest = RestTo(to="safe", id=found[0]["id"])
    if rest is None:
        return {"rest_unsaid": str(amount)}
    if rest.to == "person":
        holder = next((p for p in await takers(db, shift) if p.id == rest.id), None)
        if holder is None:
            raise BusinessError("اختار المالك أو مدير من الفرع ده، أو اقفل من غير ما تختار")
        await finance.hold(db, shift, amount, holder.id, user, "باقي الدرج عند قفل الوردية")
        if holder.id not in (user.id, manager and manager.id):
            await _tell_holder(db, shift, holder, user, amount)
        return {"rest": str(amount), "rest_to": holder.full_name}
    safe = (await db.execute(text(f"{SAFES} AND id = :id"), {"t": bound_tenant_id(), "id": rest.id})).one_or_none()  # noqa: S608
    if safe is None:
        raise BusinessError("الخزنة دي مش متاحة دلوقتي. اختار غيرها، أو اقفل من غير ما تختار")
    note = "إيداع نقدية وردية عند الإغلاق بحضور المدير" if manager else "باقي الدرج عند قفل الوردية"
    await finance.deposit(db, safe.id, amount, user, shift_id=shift.id, warehouse_id=shift.warehouse_id, received_by_id=manager.id if manager else None, notes=note)
    await notify("safe.deposited", db, movement_id=uuid.uuid4(), safe_id=safe.id, amount=amount, shift_id=shift.id, note=note, user_id=user.id)
    if manager is None:
        from app.activities.general.modules.inventory.transfers.messages import who_holds

        there, bosses = await who_holds(db, shift.warehouse_id, user, "supervise")
        await _tell_managers(db, shift, [*bosses, *there], user, amount, safe.name)
    return {"rest": str(amount), "rest_to": safe.name}


async def _tell_holder(db: AsyncSession, shift, holder, user, amount: Decimal) -> None:
    """The one named, that he was."""
    by, at, sum_ = isolated(user.full_name), isolated(await _branch(db, shift)), f"{amount:,.2f}"
    _tell(db, shift, [holder.id], user, ("فلوس من الدرج باسمك", "Drawer cash in your name"),
          (f"{by} قفل ورديته في {at} وقال إن {sum_} ج.م من الدرج معاك.", f"{by} closed a shift at {at} and said you have EGP {sum_} of its drawer."))


async def _tell_managers(db: AsyncSession, shift, who: list, user, amount: Decimal, safe: str) -> None:
    """Who manages there, of cash somebody put in a safe alone."""
    by, at, sum_, into = isolated(user.full_name), isolated(await _branch(db, shift)), f"{amount:,.2f}", isolated(safe)
    _tell(db, shift, who, user, ("باقي الدرج اتحط في الخزنة", "The rest of the drawer went to a safe"),
          (f"{by} قفل ورديته في {at} لوحده وقال إنه حط {sum_} ج.م في {into}.", f"{by} closed a shift at {at} alone and said EGP {sum_} went to {into}."))


async def _branch(db: AsyncSession, shift) -> str | None:
    return await db.scalar(text("SELECT name FROM warehouses WHERE tenant_id = :t AND id = :w"), {"t": shift.tenant_id, "w": shift.warehouse_id})


def _tell(db: AsyncSession, shift, who: list, user, title: tuple[str, str], body: tuple[str, str]) -> None:
    for user_id in dict.fromkeys(who):
        if user_id != user.id:
            add_notification(db, tenant_id=shift.tenant_id, user_id=user_id, type=NOTICE, severity="info", title=title, body=body, link="/shifts",
                             data={"shift_id": str(shift.id)})


async def went(db: AsyncSession, shift) -> dict | None:
    """Of a closed shift: what was left in the drawer, the rest, and where that went. None for one closed before it was asked."""
    if shift.deposit_amount is None or shift.closing_balance is None:
        return None
    out = {"left": shift.next_day_drawer, "amount": shift.deposit_amount, "to": None, "name": None}
    if shift.deposit_amount <= 0:
        return out
    row = (await db.execute(text("""
        SELECT s.name, s.safe_type FROM safe_deposits d JOIN safes s ON s.id = d.safe_id
         WHERE d.tenant_id = :t AND d.shift_id = :s AND NOT EXISTS (
               SELECT 1 FROM drawer_transactions x WHERE x.tenant_id = :t AND x.shift_id = :s AND x.type = 'revenue_delivery' AND x.created_at = d.created_at)
         ORDER BY d.created_at DESC LIMIT 1"""), {"t": shift.tenant_id, "s": shift.id})).one_or_none()
    if row:
        return {**out, "to": "person" if row.safe_type == "person" else "safe", "name": row.name}
    if shift.deposit_received_by:
        return {**out, "to": "person", "name": await db.scalar(text("SELECT full_name FROM users WHERE id = :u"), {"u": shift.deposit_received_by})}
    return out
