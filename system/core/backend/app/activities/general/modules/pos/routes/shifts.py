import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Refusal
from app.db.base import get_db
from app.framework import idempotency
from app.framework.events import notify
from app.platform.permissions.access import can
from app.platform.permissions.branches import must_change, must_read, readable
from app.dependencies import allowed_after_end, decides_after_end, require_open_period, require_perm, verify_warehouse_access
from app.activities.general.modules.finance.services import accounts
from app.activities.general.modules.pos.models import DrawerTransaction, Shift, ShiftStatus
from app.platform.auth.models.user import User
from app.activities.general.modules.pos.schemas import (
    CloseWithManagerRequest,
    DrawerTxCreate,
    DrawerTxOut,
    LeftInDrawer,
    RevenueDeliveryRequest,
    ShiftClose,
    ShiftCount,
    ShiftOpen,
    ShiftOut,
    ShiftSummary,
    StoppedCashier,
    TransferDrawerRequest,
    UncountedDrawers,
)
from app.activities.general.modules.pos import service as shift_service, stopped_till, uncounted
from app.activities.general.modules.pos.left_in_drawer import left_in_drawer

router = APIRouter(prefix="/shifts", tags=["shifts"])

# Reading a drawer (the current shift, its summary and rows, the last amount left): the shifts
# screen or the POS (POS-10); a shift of someone else only for managers and supervisors.
_read = require_perm("shifts", "shifts:own", "pos")
# `shifts:own`: whoever takes money at a desk opens and closes his own shift, and sees no one else's.
_own = require_perm("shifts", "shifts:own")


async def _shift(db: AsyncSession, shift_id: uuid.UUID, user: User, reach=must_change) -> Shift:
    """The shift, in a branch the user works in (`reach` must_read: one they read)."""
    shift = await db.get(Shift, shift_id)
    if not shift:
        raise HTTPException(status_code=404, detail=shift_service.SHIFT_NOT_FOUND)
    await reach(db, user, shift.warehouse_id, missing=shift_service.SHIFT_NOT_FOUND, what="الوردية دي")
    return shift


async def _named(db: AsyncSession, shift: Shift) -> ShiftOut:
    out = ShiftOut.model_validate(shift)
    out.cashier_name = await db.scalar(text("SELECT full_name FROM users WHERE id=:id"), {"id": shift.cashier_id})
    return out


# ── Open ──────────────────────────────────────────────────────────────────────

@router.post("/open", response_model=ShiftOut)
@decides_after_end
async def open_shift(data: ShiftOpen, db: AsyncSession = Depends(get_db), current_user: User = Depends(_own)):
    from app.activities.general.modules.pos.offline import till_takes
    from app.platform.billing.services.plan_gating import check_tenant_active_and_writable

    # Sent again, it is answered as the first time before anything else is asked.
    if (first := await shift_service.sent_before(db, data.local_id)) is not None:
        seller = data.cashier_id or current_user.id
        if (first.cashier_id, first.warehouse_id) != (seller, data.warehouse_id):
            raise Refusal(409, "رقم الوردية دي متسجّل على وردية لموظف أو فرع تاني، فما اتفتحتش. حدّث الصفحة وافتحها من جديد.",
                          "This shift’s number is on another employee’s or branch’s shift, so it wasn’t opened. Refresh the page and open it again.")
        if seller != current_user.id:
            await stopped_till.stand_in(db, current_user, seller)
        return await _named(db, first)
    # After the plan's end: only while sales saved before it are still taken, which need a shift to go into.
    before = datetime.min.replace(tzinfo=UTC)
    await check_tenant_active_and_writable(db, current_user.tenant_id, made_at=before)
    # While the till is off: one a till opened before that, or one for the sales it saved. Each sale proves its own time.
    await till_takes(db, before if data.for_saved_sales else data.opened_at)
    await verify_warehouse_access(db, current_user, data.warehouse_id)
    cashier, by = current_user, None
    if data.cashier_id and data.cashier_id != current_user.id:
        cashier, by = await stopped_till.stand_in(db, current_user, data.cashier_id), current_user
    name = cashier.full_name
    shift = await shift_service.open_shift(db, cashier.id, data.warehouse_id, data.initial_amount, data.supervisor_id, data.opened_at,
                                           by=by, cashier_opened=data.cashier_opened, local_id=data.local_id)
    out = ShiftOut.model_validate(shift)
    out.cashier_name = name
    return out


@router.get("/stopped-cashiers", response_model=list[StoppedCashier])
async def stopped_cashiers(ids: list[uuid.UUID] = Query(max_length=50), db: AsyncSession = Depends(get_db),
                           current_user: User = Depends(require_perm("shifts", "supervise"))):
    """Of the colleagues whose sales this device holds, those who can't sign in to send them, for whoever may
    send them instead (stopped_till.py)."""
    return await stopped_till.stopped_among(db, current_user, ids)


# ── Last drawer amount ─────────────────────────────────────────────────────────

@router.get("/last-drawer", response_model=LeftInDrawer)
async def last_drawer_amount(warehouse_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(_read)):
    await verify_warehouse_access(db, current_user, warehouse_id)
    return await left_in_drawer(db, warehouse_id, current_user.id)


# ── Current shift ──────────────────────────────────────────────────────────────

@router.get("/current", response_model=ShiftOut | None)
async def get_current_shift(warehouse_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(_read)):
    await verify_warehouse_access(db, current_user, warehouse_id)
    result = await db.execute(
        select(Shift)
        .where(Shift.warehouse_id == warehouse_id,
               Shift.cashier_id == current_user.id,
               Shift.status == ShiftStatus.open)
        .order_by(Shift.started_at.desc()).limit(1)
    )
    shift = result.scalar_one_or_none()
    if not shift:
        return None  # no open shift — 200 null (the UI treats it as "مغلقة")
    return await _named(db, shift)


# ── Close ──────────────────────────────────────────────────────────────────────
# Also after the plan's end: the last day's cash is counted and handed over. Handing the drawer to a
# colleague (transfer) opens a shift, so it waits for the renewal.

@router.post("/{shift_id}/close")
@allowed_after_end
async def close_shift(shift_id: uuid.UUID, data: ShiftClose, db: AsyncSession = Depends(get_db), current_user: User = Depends(_own)):
    await _shift(db, shift_id, current_user)
    return await shift_service.close_shift(db, shift_id, data.closing_balance, data.next_day_drawer, data.notes, current_user.id, data.rest)


@router.post("/{shift_id}/count", response_model=ShiftOut)
async def count_shift(shift_id: uuid.UUID, data: ShiftCount, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("shifts", "supervise"))):
    """The count of a shift that closed without one, entered by a manager."""
    await _shift(db, shift_id, current_user)
    return await uncounted.enter_count(db, shift_id, data.closing_balance, current_user)


@router.post("/{shift_id}/close-with-manager")
@allowed_after_end
async def close_with_manager(shift_id: uuid.UUID, data: CloseWithManagerRequest, db: AsyncSession = Depends(get_db), current_user: User = Depends(_own)):
    shift = await _shift(db, shift_id, current_user)
    if shift.cashier_id != current_user.id and not can(current_user, "shifts"):
        raise HTTPException(status_code=403, detail="الوردية دي بتاعة موظف آخر")
    return await shift_service.close_shift_with_manager(db, shift_id, data, current_user)


# ── Revenue delivery ───────────────────────────────────────────────────────────

@router.post("/{shift_id}/revenue-delivery")
async def revenue_delivery(shift_id: uuid.UUID, data: RevenueDeliveryRequest, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("shifts")),
                           idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    return await shift_service.revenue_delivery(db, shift_id, data, current_user, idempotency.key_of(idempotency_key, data.client_id))


# ── Transfer ───────────────────────────────────────────────────────────────────

@router.post("/{shift_id}/transfer", response_model=ShiftOut)
async def transfer_drawer(shift_id: uuid.UUID, data: TransferDrawerRequest, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("shifts"))):
    await _shift(db, shift_id, current_user)
    is_privileged = current_user.is_manager or can(current_user, "supervise")
    # Pass None as from_user_id so service skips ownership check for privileged users
    ownership_id = None if is_privileged else current_user.id
    new_shift = await shift_service.transfer_drawer(db, shift_id, data.to_user_id, data.amount, ownership_id, data.notes, closed_by=current_user.id)
    out = ShiftOut.model_validate(new_shift)
    name = (await db.execute(text("SELECT full_name FROM users WHERE id=:id"), {"id": new_shift.cashier_id})).scalar()
    out.cashier_name = name
    return out


# ── Summary ────────────────────────────────────────────────────────────────────

@router.get("/{shift_id}/summary", response_model=ShiftSummary)
async def shift_summary(shift_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(_read)):
    shift = await _shift(db, shift_id, current_user, must_read)
    is_own = shift.cashier_id == current_user.id
    is_privileged = current_user.is_manager or can(current_user, "supervise")
    if not is_own and not is_privileged:
        raise HTTPException(status_code=403, detail="لا يمكنك الاطلاع على وردية موظف آخر")
    owed: list[dict] = []
    if shift.closed_at is None and shift.warehouse_id:  # what other modules' work in this branch still waits to be paid
        await notify("shift.before_closing", db, branch_id=shift.warehouse_id, found=owed)
    return {**await shift_service.compute_summary(db, shift_id), "still_owed": owed}


# ── People ─────────────────────────────────────────────────────────────────────

@router.get("/{shift_id}/people")
async def shift_people(shift_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(_read)):
    """The managers who can approve at the counter and the colleagues the drawer can be handed to."""
    shift = await _shift(db, shift_id, current_user, must_read)
    if shift.cashier_id != current_user.id and not (current_user.is_manager or can(current_user, "supervise")):
        raise HTTPException(status_code=403, detail="لا يمكنك الاطلاع على وردية موظف آخر")
    return await shift_service.shift_people(db, shift)


# ── Transactions ───────────────────────────────────────────────────────────────

@router.post("/{shift_id}/transactions", response_model=DrawerTxOut)
async def add_transaction(shift_id: uuid.UUID, data: DrawerTxCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("shifts")),
                          idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    await _shift(db, shift_id, current_user)
    await accounts.must_reach(db, current_user, data.wallet_id)
    return await shift_service.add_transaction(
        db, shift_id, data.type, data.amount, current_user.id,
        note=data.note, category_id=data.category_id,
        payment_method=data.payment_method, wallet_id=data.wallet_id,
        customer_id=data.customer_id, income=data.income, key=idempotency.key_of(idempotency_key, data.client_id),
    )


@router.get("/{shift_id}/transactions", response_model=list[DrawerTxOut])
async def list_transactions(shift_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(_read)):
    shift = await _shift(db, shift_id, current_user, must_read)
    is_own = shift.cashier_id == current_user.id
    is_privileged = current_user.is_manager or can(current_user, "supervise")
    if not is_own and not is_privileged:
        raise HTTPException(status_code=403, detail="لا يمكنك الاطلاع على وردية موظف آخر")
    result = await db.execute(
        select(DrawerTransaction).where(DrawerTransaction.shift_id == shift_id).order_by(DrawerTransaction.created_at)
    )
    return result.scalars().all()


# ── List shifts ────────────────────────────────────────────────────────────────

@router.get("", response_model=list[ShiftOut])
async def list_shifts(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    warehouse_id: uuid.UUID | None = None,
    cashier_id: uuid.UUID | None = None,
    open_only: bool = False,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(_own),
):
    """The shifts of the branches the user reads (or of `warehouse_id`), newest first."""
    branches = await readable(db, current_user, warehouse_id)
    # One query: the cashier's name comes with each shift (was one query per shift, #20).
    q = select(Shift, User.full_name).outerjoin(User, User.id == Shift.cashier_id)
    q = branches.limit(q, Shift.warehouse_id)
    if cashier_id:
        q = q.where(Shift.cashier_id == cashier_id)
    if open_only:
        q = q.where(Shift.status == ShiftStatus.open)
    if not can(current_user, "shifts"):
        q = q.where(Shift.cashier_id == current_user.id)
    q = q.order_by(Shift.started_at.desc()).limit(limit).offset(offset)
    out = []
    for shift, cashier_name in (await db.execute(q)).all():
        o = ShiftOut.model_validate(shift)
        o.cashier_name = cashier_name
        out.append(o)
    return out


@router.get("/uncounted", response_model=UncountedDrawers)
async def uncounted_drawers(warehouse_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db),
                            current_user: User = Depends(require_perm("shifts", "supervise", "finance", "reports:finance"))):
    """What sits in drawers closed without a count, in the branches the user reads (or in `warehouse_id`): said beside the cash totals."""
    return await uncounted.waiting(db, await readable(db, current_user, warehouse_id))


# ── Delete transaction ─────────────────────────────────────────────────────────

@router.delete("/transactions/{tx_id}", status_code=204)
async def delete_drawer_transaction(tx_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                                    current_user: User = Depends(require_perm("shifts", "supervise")), _=Depends(require_open_period)):
    """Cancel a drawer row entered by hand: those who approve at the counter (`supervise`, or a
    manager with `shifts`: can_approve), in a branch they reach. Refused in a closed month."""
    await shift_service.cancel_movement(db, tx_id, current_user)
