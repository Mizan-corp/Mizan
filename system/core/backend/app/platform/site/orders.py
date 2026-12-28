"""Website orders: the Website tab's admin surface for site-origin orders.

The Website module is the rebuild of the suspended storefront module (user decision
2026-11-25 17:33: orders placed on the site are managed from the Website tab). The
records stay in the storefront module's models.py. A completed order also becomes a
sale, through the event below (sales/services/orders.py, ADR-022 D4). The storefront
module's public commerce routes stay suspended; this is the authenticated back-office
surface only, every route guarded by site.orders and filtered by the caller's
workspace.

Orders move through the stages their activity ships (ERP-GAPS G3, app/framework/stages.py): the
standard set keeps the old status ids, the owner renames and hides stages in Settings, and a move
the rules refuse (two stages back, out of a cancelled order, into a hidden stage) is a 409.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.storefront.models import StorefrontOrder
from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.general.modules.storefront.service import (
    NEEDS_WAREHOUSE,
    apply_order_status_transition,
    apply_order_stock_effect,
    order_stock_change,
)
from app.core.language import customer_lang
from app.db.base import get_db
from app.dependencies import require_perm, verify_warehouse_access
from app.framework import stages as S
from app.platform.auth.models.user import User
from app.platform.messaging import consent
from app.platform.settings import countries
from app.platform.tenancy.context import current_tenant_id
from app.platform.settings.countries import money
from app.platform.settings.countries.phone import wa_digits
from app.platform.settings.shop_name import shop_of
from app.platform.site.order_names import english_today, line_arabic, line_english, zone_english

orders_router = APIRouter(prefix="/site/orders", tags=["Site orders"])

# The shop's first warehouse when it has none: the one tap on the first confirm makes it.
FIRST_WAREHOUSE_NAME = "المحل"
FIRST_WAREHOUSE_CODE = "SHOP"


RECORD = "website_order"


class OrderStatusIn(BaseModel):
    """The stage to move to (one of the workspace's, ORDER_STATUSES in the standard set), with a
    note for the customer and one for the team; moving back a stage needs one of them."""
    status: str = Field(pattern=r"^[a-z][a-z0-9_]{1,31}$")
    note: str | None = Field(None, max_length=1000)
    internal_note: str | None = Field(None, max_length=1000)


async def _stages(db: AsyncSession) -> list[dict]:
    """The website orders' stages as this workspace runs them (hidden ones too)."""
    return await S.stages_for(db, RECORD)


class StockWarehouseIn(BaseModel):
    """Either pick one of the workspace's warehouses, or (none yet) make the first one."""
    warehouse_id: uuid.UUID | None = None
    create: bool = False
    name: str = Field(default=FIRST_WAREHOUSE_NAME, min_length=1, max_length=128)


async def _active_warehouses(db: AsyncSession, tid: uuid.UUID) -> list[Warehouse]:
    return list((await db.execute(
        select(Warehouse)
        .where(Warehouse.tenant_id == tid, Warehouse.is_active.is_(True))
        .order_by(Warehouse.created_at, Warehouse.name)
    )).scalars().all())


async def _stock_warehouse_id(db: AsyncSession, tid: uuid.UUID, user: User) -> uuid.UUID | None:
    """Which warehouse a website order's stock moves in: the merchant's own default when
    they have one (and it is still active), else the workspace's only active warehouse.
    None means there is none, or the choice is ambiguous; the caller refuses rather than
    writing stock to a guessed warehouse, and the screens offer to make or pick one."""
    active = await _active_warehouses(db, tid)
    default = getattr(user, "default_warehouse_id", None)
    if default and any(w.id == default for w in active):
        return default
    return active[0].id if len(active) == 1 else None


async def _pickable(db: AsyncSession, user: User, active: list[Warehouse]) -> list[Warehouse]:
    """The active warehouses this account may move stock in: all of them for a manager or a
    role that supervises every branch, otherwise the branches assigned to the account."""
    from app.platform.auth.models.user import user_warehouses
    from app.platform.permissions.access import can

    if getattr(user, "is_manager", False) or can(user, "supervise"):
        return active
    mine = set((await db.execute(
        select(user_warehouses.c.warehouse_id).where(user_warehouses.c.user_id == user.id)
    )).scalars().all())
    return [w for w in active if w.id in mine]


async def _stock_warehouse_state(db: AsyncSession, tid: uuid.UUID, user: User) -> dict:
    from app.platform.permissions.access import can

    active = await _active_warehouses(db, tid)
    current = await _stock_warehouse_id(db, tid, user)
    named = {w.id: w.name for w in active}
    return {
        "warehouse": {"id": str(current), "name": named.get(current, "")} if current else None,
        "warehouses": [{"id": str(w.id), "name": w.name} for w in await _pickable(db, user, active)],
        "any_warehouse": bool(active),
        "can_create": not active and can(user, "settings"),
        "suggested_name": FIRST_WAREHOUSE_NAME,
    }


def _tenant_id(user: User) -> uuid.UUID:
    tid = current_tenant_id.get() or user.tenant_id
    if not tid:
        raise HTTPException(status_code=400, detail="لا توجد مساحة عمل مرتبطة")
    return tid


def _wa(phone: str | None, country: str | None) -> str | None:
    """The number wa.me takes, or None when it can't be a whole one."""
    digits = wa_digits(phone, country)
    return digits if digits and 8 <= len(digits) <= 15 else None


def _order(o: StorefrontOrder, stages: list[dict] | None = None, english=({}, {}, {}), country: str | None = None,
           consents: dict | None = None) -> dict:
    return {
        "id": str(o.id),
        "order_number": o.order_number,
        "customer_name": o.customer_name,
        "customer_phone": o.customer_phone,
        # For the ready WhatsApp message: the number wa.me takes, and the language they wrote in.
        "wa": _wa(o.customer_phone, country),
        "lang": customer_lang(o.customer_name, o.delivery_address, o.notes),
        "customer_email": o.customer_email,
        # What they answered to being messaged (platform/messaging); null: nobody asked.
        "consent": (consents or {}).get(o.customer_phone),
        "delivery_type": o.delivery_type,
        "delivery_address": o.delivery_address,
        # The delivery zone chosen at checkout and its name then (ADR-020 P2-D4).
        "zone_name": getattr(o, "zone_name", None),
        # Its English name (E1-06): the order's, else the zone's today for an order from before.
        "zone_name_en": zone_english(o, english[1]),
        "table_number": o.table_number,
        "notes": o.notes,
        # Money as its exact decimal text ("265.00"), never a JSON number (sf5).
        "subtotal": money.exact(o.subtotal),
        "delivery_fee": money.exact(o.delivery_fee),
        "discount_amount": money.exact(o.discount_amount),
        "coupon_code": o.coupon_code,
        "total_amount": money.exact(o.total_amount),
        "status": o.status,
        "moves": S.moves_from(stages, o.status) if stages is not None else [],
        "payment_method": o.payment_method,
        "payment_status": o.payment_status,
        "created_at": o.created_at.isoformat() if o.created_at else None,
        "items": [
            {
                "product_name": line_arabic(itm, english),
                "product_name_en": line_english(itm, english[0]),
                "unit_price": money.exact(itm.unit_price),
                "quantity": itm.quantity,
                "total_price": money.exact(itm.total_price),
                "notes": itm.notes,
            }
            for itm in o.items
        ],
    }


@orders_router.get("")
async def list_orders(
    status_filter: str | None = None,
    search: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.orders")),
):
    """List the workspace's website orders, newest first, with the workspace's stages (hidden
    ones too, flagged, since an order may still sit in one) and where each order may move."""
    stages = await _stages(db)
    stmt = select(StorefrontOrder).where(StorefrontOrder.tenant_id == _tenant_id(user))
    if status_filter and status_filter != "all":
        if S.by_id(stages, status_filter) is None:
            raise HTTPException(status_code=422, detail="حالة الطلب غير معروفة")
        stmt = stmt.where(StorefrontOrder.status == status_filter)
    if search:
        like = f"%{search}%"
        stmt = stmt.where(or_(
            StorefrontOrder.order_number.ilike(like),
            StorefrontOrder.customer_name.ilike(like),
            StorefrontOrder.customer_phone.ilike(like),
        ))
    stmt = stmt.order_by(StorefrontOrder.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    orders = (await db.execute(stmt)).scalars().all()
    english = await english_today(db, orders)
    country = await countries.workspace_country(db)
    consents = await consent.of(db, [o.customer_phone for o in orders])
    return {"items": [_order(o, stages, english, country, consents) for o in orders], "page": page, "page_size": page_size,
            # The shop as its ready WhatsApp messages name it, in each language.
            "shop": {lang: (await shop_of(db, lang))["name"] for lang in ("ar", "en")},
            "statuses": [st["id"] for st in stages if not st["hidden"]],
            "stages": [S.stage_out(st) for st in stages]}


@orders_router.post("/{order_id}/status")
async def update_order_status(
    order_id: uuid.UUID,
    payload: OrderStatusIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.orders")),
):
    """Move a website order to another of its stages. The stage rules (app/framework/stages.py)
    refuse an illegal move before anything else; the stock and payment effects live in the
    storefront module's domain service; every move writes a stage event with its notes. This
    controller owns only routing, permission and tenant scoping."""
    stages = await _stages(db)
    # Locked, so two people moving one order take its stock, and make its invoice, once.
    stmt = select(StorefrontOrder).where(
        StorefrontOrder.id == order_id,
        StorefrontOrder.tenant_id == _tenant_id(user),
    ).with_for_update()
    order = (await db.execute(stmt)).scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="الطلب غير موجود")
    S.check_move(stages, order.status, payload.status, note=(payload.note or "") + (payload.internal_note or ""))
    # D5: stock moves when the merchant takes the order on, not on anonymous placement -
    # and comes back when it is cancelled after that. The effect runs before the status
    # flips, in the same transaction, so Inventory's insufficient-stock refusal leaves the
    # order where it was. Moving along the steps after confirm moves no stock.
    change = order_stock_change(order, payload.status, stages)
    warehouse_id = await _stock_warehouse_id(db, order.tenant_id, user)
    if change:
        if warehouse_id is None and change == "out":
            # 409: the screens answer by offering to make the first warehouse or pick one
            # (GET/POST /site/orders/stock-warehouse), then send the same change again.
            raise HTTPException(status_code=409, detail=NEEDS_WAREHOUSE)
        await apply_order_stock_effect(
            db, order, payload.status, warehouse_id=warehouse_id, user_id=user.id, stages=stages
        )
    # Taking an order on may leave a product below zero (an uncounted product, or a workspace
    # that allows negative stock): the owner is told which, in one line («اللي وصلك»).
    below_zero = []
    if change == "out":
        from app.activities.general.modules.inventory.storefront.stock import below_zero as _below_zero
        await db.flush()
        below_zero = await _below_zero(db, order.tenant_id, [i.product_id for i in order.items if i.product_id])
    was = order.status
    stage = await S.move(db, RECORD, order.id, was, payload.status, user=user, public_note=payload.note,
                         internal_note=payload.internal_note, stages=stages)
    apply_order_status_transition(order, payload.status, stages)
    # An order reaching a done stage becomes a sale; taken back from it (a step back with a note), the
    # sale is cancelled. Sales listens, and the books follow the sale, in this transaction: a refusal
    # leaves the order where it was.
    from app.framework.events import notify
    was_done = (S.by_id(stages, was) or {}).get("kind") == "done"
    if stage["kind"] == "done" and not was_done:
        await notify("site_order.completed", db, order=order, user_id=getattr(user, "id", None), warehouse_id=warehouse_id)
    elif was_done and stage["kind"] != "done":
        await notify("site_order.reopened", db, order=order, user_id=getattr(user, "id", None))
    await db.commit()
    if stage["kind"] == "done" and not was_done:
        from app.platform.billing.services.invoice_notice import after_sale
        await after_sale(db, _tenant_id(user))
    return {"ok": True, "status": order.status, "payment_status": order.payment_status, "below_zero": below_zero,
            "moves": S.moves_from(stages, order.status)}


@orders_router.put("/{order_id}/consent", response_model=consent.ConsentOut)
async def set_order_consent(
    order_id: uuid.UUID,
    payload: consent.ConsentIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.orders")),
):
    """Write down what the customer told the team since: message them about their orders, or stop."""
    phone = (await db.execute(select(StorefrontOrder.customer_phone).where(
        StorefrontOrder.id == order_id, StorefrontOrder.tenant_id == _tenant_id(user)))).scalar_one_or_none()
    if phone is None:
        raise HTTPException(status_code=404, detail="الطلب غير موجود")
    if not await consent.record(db, phone, payload.agreed, source="team", on=(RECORD, order_id), user=user):
        raise HTTPException(status_code=422, detail=consent.NO_NUMBER)
    await db.commit()
    return (await consent.of(db, [phone]))[phone]


@orders_router.get("/{order_id}/history")
async def order_history(
    order_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.orders")),
):
    """The order's moves between stages, newest first: who, when, and both notes. `since`: when this
    database began recording moves; `older`: the order is older than that, so its moves before it
    aren't in the list (an order placed before #497 has none); `time_zone`: the workspace's, which the
    screen reads `since` in."""
    found = (await db.execute(select(StorefrontOrder.id, StorefrontOrder.created_at).where(
        StorefrontOrder.id == order_id, StorefrontOrder.tenant_id == _tenant_id(user)))).first()
    if found is None:
        raise HTTPException(status_code=404, detail="الطلب غير موجود")
    since = await S.history_start(db, RECORD)
    return {"items": await S.history(db, RECORD, order_id, stages=await _stages(db)),
            "since": since.isoformat() if since else None,
            "older": bool(since and found.created_at and found.created_at < since),
            "time_zone": await countries.workspace_time_zone(db)}


@orders_router.get("/stock-warehouse")
async def stock_warehouse(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.orders")),
):
    """The warehouse this account's website orders take stock from (or null), the ones it
    may pick from, and whether it may make the workspace's first one (`settings`, and only
    while there is none)."""
    return await _stock_warehouse_state(db, _tenant_id(user), user)


@orders_router.post("/stock-warehouse")
async def set_stock_warehouse(
    payload: StockWarehouseIn,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.orders")),
):
    """Settle where website orders take stock from, as this account's default warehouse:
    one of the warehouses it may use, or - when the workspace has none yet - a new first
    one, made through Inventory's own service under Inventory's own permission (`settings`)
    and plan limit. Then the same order change is simply sent again."""
    from app.activities.general.modules.inventory.services import warehouses as warehouses_service
    from app.platform.audit.service import log as audit_log
    from app.platform.permissions.access import can

    tid = _tenant_id(user)
    if payload.create:
        if not can(user, "settings"):
            raise HTTPException(status_code=403, detail="إضافة مخزن محتاجة صلاحية الإعدادات. اطلب من صاحب المحل.")
        if await _active_warehouses(db, tid):
            raise HTTPException(status_code=409, detail="في مخزن بالفعل. اختاره من القائمة.")
        code = await warehouses_service.free_code(db, FIRST_WAREHOUSE_CODE)
        w = await warehouses_service.create(db, code=code, name=payload.name.strip() or FIRST_WAREHOUSE_NAME,
                                            warehouse_type="showroom", user=user)
        chosen = w.id
    elif payload.warehouse_id:
        active = await _active_warehouses(db, tid)
        if not any(w.id == payload.warehouse_id for w in active):
            raise HTTPException(status_code=404, detail="المخزن غير موجود")
        chosen = await verify_warehouse_access(db, user, payload.warehouse_id)
    else:
        raise HTTPException(status_code=422, detail="اختار مخزن أو اعمل واحد")
    user.default_warehouse_id = chosen
    await audit_log(db, "user", "default_warehouse", user.id, user.full_name, user.id,
                    {"default_warehouse_id": str(chosen)}, "المخزن اللي طلبات الموقع بتطلع منه")
    await db.commit()
    return await _stock_warehouse_state(db, tid, user)
