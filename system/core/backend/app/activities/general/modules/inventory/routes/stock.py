import uuid

from fastapi import APIRouter, Body, Depends, Header, Query
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_current_user, require_open_period, require_perm, verify_warehouse_access
from app.framework import idempotency
from app.platform.auth.models.user import User, user_warehouses
from app.platform.permissions.branches import every_branch, in_order, readable
from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.general.modules.inventory.schemas.stock import CountIn, CountOut, StockMovementCreate, StockMovementOut, TransferRequest, UncountedPage
from app.activities.general.modules.inventory.schemas.transfer import SendIn, SendLine
from app.activities.general.modules.inventory.schemas.warehouse import WarehouseCreate, WarehouseOut, WarehouseUpdate
from app.activities.general.modules.inventory.services import counting
from app.activities.general.modules.inventory.services import stock as stock_service
from app.activities.general.modules.inventory.services import warehouses as warehouses_service
from app.activities.general.modules.inventory.services.products import READ_PERMISSIONS
from app.activities.general.modules.inventory.transfers import service as transfers
from app.framework.settings import Refused
from app.platform.settings.pages_router import refused
from app.platform.settings.vat import money
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/stock", tags=["stock"])
# New routes answer under the module's own path (ADR-022 D1); the older ones move there later.
counts = APIRouter(prefix="/inventory/stock", tags=["stock"])


@router.get("/warehouses", response_model=list[dict])
async def list_warehouses(include_inactive: bool = False, db: AsyncSession = Depends(get_db),
                          current_user: User = Depends(get_current_user)):
    """The workspace's active warehouses; with `include_inactive` (who manages them: `settings`) the
    stopped ones too. `mine`: the user works there (assigned, or reaches every branch); `seen`: the lists
    hold its records for them (platform/permissions/branches.py)."""
    from fastapi import HTTPException

    from app.platform.permissions.access import can

    if include_inactive and not can(current_user, "settings"):
        raise HTTPException(403, "عرض المخازن الموقوفة يتطلب صلاحية الإعدادات")
    q = select(Warehouse).order_by(text(in_order("warehouses")))
    if not include_inactive:
        q = q.where(Warehouse.is_active)
    result = await db.execute(q)
    everywhere = every_branch(current_user)
    assigned = set() if everywhere else set((await db.execute(
        select(user_warehouses.c.warehouse_id).where(user_warehouses.c.user_id == current_user.id))).scalars().all())
    return [{"id": str(w.id), "code": w.code, "name": w.name, "warehouse_type": w.warehouse_type, "is_active": w.is_active,
             "is_demo": w.is_demo, "mine": everywhere or w.id in assigned, "seen": everywhere or w.id in assigned}
            for w in result.scalars().all()]


@router.post("/warehouses", response_model=WarehouseOut)
async def create_warehouse(data: WarehouseCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("settings"))):
    try:
        w = await warehouses_service.create(db, **data.model_dump(), user=current_user)
    except Refused as e:
        return refused(e)
    await db.commit()
    await db.refresh(w)
    return WarehouseOut.model_validate(w, from_attributes=True)


@router.put("/warehouses/{wh_id}", response_model=WarehouseOut)
async def update_warehouse(wh_id: uuid.UUID, data: WarehouseUpdate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("settings"))):
    """Edit a warehouse. One that still holds stock (or an open shift) can't be deactivated."""
    try:
        w = await warehouses_service.update(db, wh_id, data, current_user)
    except Refused as e:
        return refused(e)
    await db.commit()
    await db.refresh(w)
    return WarehouseOut.model_validate(w, from_attributes=True)


@router.delete("/warehouses/{wh_id}", status_code=204)
async def delete_warehouse(wh_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("settings"))):
    await warehouses_service.deactivate(db, wh_id, current_user)
    await db.commit()


@router.post("/balance/bulk")
async def get_balance_bulk(warehouse_id: uuid.UUID, product_ids: list[uuid.UUID] = Body(..., max_length=1000), db: AsyncSession = Depends(get_db),
                           current_user: User = Depends(require_perm(*READ_PERMISSIONS))):
    """POST body: list of product UUIDs. Returns {product_id: qty} of those the branch has counted, plus a
    __tracked__ map (false: not counted there, or a service)."""
    from sqlalchemy import text as sqlt

    from app.activities.general.modules.inventory.models.stock_balance import StockBalance
    await readable(db, current_user, warehouse_id)
    if not product_ids:
        return {}
    result = await db.execute(
        select(StockBalance.product_id, StockBalance.qty)
        .where(StockBalance.warehouse_id == warehouse_id, StockBalance.product_id.in_(product_ids))
    )
    st_rows = (await db.execute(sqlt(
        "SELECT product_id FROM warehouse_product_status WHERE warehouse_id=:wid AND status='tracked' AND product_id = ANY(:ids)"
    ), {"wid": warehouse_id, "ids": list(product_ids)})).fetchall()
    raised = {str(r[0]) for r in st_rows}
    # Counted at zero and never moved: it has no balance row, and its quantity is known.
    out = dict.fromkeys(raised, 0.0) | {str(row.product_id): float(row.qty) for row in result.all() if str(row.product_id) in raised}
    out["__tracked__"] = {str(pid): str(pid) in raised for pid in product_ids}
    return out


@router.post("/balance/total")
async def get_total_balance_bulk(product_ids: list[uuid.UUID] = Body(..., max_length=1000), db: AsyncSession = Depends(get_db),
                                 _=Depends(require_perm(*READ_PERMISSIONS))):
    """Total stock across all the branches that counted each product (left out: counted nowhere). POST
    body: list of product UUIDs."""
    from sqlalchemy import func

    from app.activities.general.modules.inventory.models.stock_balance import StockBalance
    from app.activities.general.modules.inventory.models.warehouse_product_status import WarehouseProductStatus
    if not product_ids:
        return {}
    result = await db.execute(
        select(
            StockBalance.product_id,
            func.coalesce(func.sum(StockBalance.qty), 0).label("qty")
        )
        .join(WarehouseProductStatus, (WarehouseProductStatus.product_id == StockBalance.product_id)
              & (WarehouseProductStatus.warehouse_id == StockBalance.warehouse_id))
        .where(StockBalance.product_id.in_(product_ids), WarehouseProductStatus.status == "tracked")
        .group_by(StockBalance.product_id)
    )
    return {str(row.product_id): float(row.qty) for row in result.all()}


@router.get("/balance/breakdown/{product_id}")
async def get_balance_breakdown(product_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(require_perm(*READ_PERMISSIONS))):
    """Stock per warehouse for a single product, from the maintained balances; `qty` is null where the
    branch hasn't counted it."""
    from sqlalchemy import case, func

    from fastapi import HTTPException

    from app.activities.general.modules.inventory.models.product import Product
    from app.activities.general.modules.inventory.models.stock_balance import StockBalance
    from app.activities.general.modules.inventory.models.warehouse_product_status import WarehouseProductStatus
    if await db.scalar(select(Product.id).where(Product.id == product_id)) is None:
        raise HTTPException(404, "الصنف غير موجود")
    rows = await db.execute(
        select(
            Warehouse.name.label("warehouse_name"),
            Warehouse.warehouse_type,
            case((WarehouseProductStatus.status == "tracked", func.coalesce(StockBalance.qty, 0))).label("qty")
        )
        .outerjoin(StockBalance, (StockBalance.product_id == product_id) & (StockBalance.warehouse_id == Warehouse.id))
        .outerjoin(WarehouseProductStatus, (WarehouseProductStatus.product_id == product_id)
                   & (WarehouseProductStatus.warehouse_id == Warehouse.id))
        .order_by(text(in_order("warehouses")))
    )
    return [dict(r._mapping) for r in rows.fetchall()]


_DOCUMENT_TYPES = {
    "purchase": "المشتريات تُسجَّل باستلام أمر شراء من شاشة المشتريات",
    "return_out": "مرتجع المشتريات يُسجَّل من شاشة المشتريات (أمر الشراء)",
    "sale": "المبيعات تُسجَّل بفاتورة بيع",
    "return_in": "مرتجع المبيعات يُسجَّل من الفاتورة الأصلية",
    "transfer_in": "التحويل بين المخازن يُسجَّل من شاشة التحويل أو إذن الصرف",
    "transfer_out": "التحويل بين المخازن يُسجَّل من شاشة التحويل أو إذن الصرف",
}


async def _check_hand_movement(db: AsyncSession, user: User, item: StockMovementCreate) -> None:
    """A movement entered by hand: only adjustments and damage (they post to the ledger as
    stock.adjusted); opening stock with its own permission; everything else comes from its document.
    The warehouse must exist, be active and be one the user works in; the product must exist."""
    from fastapi import HTTPException

    from app.core.exceptions import NotFoundError
    from app.platform.permissions.access import can

    kind = str(item.movement_type)
    if kind in _DOCUMENT_TYPES:
        raise HTTPException(400, f"لا تُسجَّل حركة من هذا النوع يدوياً — {_DOCUMENT_TYPES[kind]}")
    if kind == stock_service.OPENING_TYPE and not can(user, "inventory:opening"):
        raise HTTPException(403, "تسجيل الرصيد الافتتاحي يتطلب صلاحية «الرصيد الافتتاحي للمخزون»")
    if kind != stock_service.OPENING_TYPE and kind not in stock_service.HAND_TYPES:
        raise HTTPException(400, "نوع الحركة غير مسموح يدوياً")
    w = (await db.execute(select(Warehouse).where(Warehouse.id == item.warehouse_id))).scalar_one_or_none()
    if not w:
        raise NotFoundError("المخزن غير موجود")
    if not w.is_active:
        raise HTTPException(400, f"المخزن «{w.name}» موقوف")
    await verify_warehouse_access(db, user, item.warehouse_id)
    here = await stock_service.branch_state(db, item.product_id, item.warehouse_id)
    if here is None:
        raise NotFoundError("الصنف غير موجود")
    if kind in ("adjustment_in", "adjustment_out") and here.kind != stock_service.SERVICE and not here.counted:
        # More or less than what? Written up it would be a gain, though the goods were always there.
        raise HTTPException(400, f"«{here.name}» لسه ما اتجردش في «{w.name}»، فمفيش رصيد يتعدّل. اجرده الأول.")


@router.post("/movements", response_model=StockMovementOut)
async def add_movement(data: StockMovementCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory")), _=Depends(require_open_period),
                       idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    """A stock adjustment, damage or (with `inventory:opening`) opening stock, entered by hand."""
    await _check_hand_movement(db, current_user, data)
    key = idempotency.key_of(idempotency_key, data.client_id)
    if (first := await idempotency.claim(db, "stock.movement", key, data.model_dump(exclude={"client_id"}), current_user.id)) is not None:
        return first
    mv = await stock_service.record_movement(db, data, current_user.id)
    await stock_service.record_adjustment(db, current_user, mv, "حركة مخزون يدوية")
    await db.flush()
    await db.refresh(mv)
    result = StockMovementOut.model_validate(mv)
    await idempotency.remember(db, "stock.movement", key, result)
    await db.commit()
    return result


@router.delete("/movements", status_code=204)
async def reset_warehouse_stock(
    warehouse_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("settings")),
):
    """Delete a warehouse's hand-entered stock movements while it is being set up (see
    warehouses_service.reset_stock: refused once documents, transfers or the ledger involve them)."""
    await verify_warehouse_access(db, current_user, warehouse_id)
    await warehouses_service.reset_stock(db, warehouse_id, current_user)
    await db.commit()


@router.get("/movements")
async def list_movements(
    product_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("inventory")),
):
    """The movements of the branches the user reads (or of `warehouse_id`), newest first."""
    from math import ceil

    from sqlalchemy import text as sqlt
    conditions = ["1=1"]
    params: dict = {"tid": bound_tenant_id()}
    if product_id:
        conditions.append("sm.product_id = :product_id")
        params["product_id"] = product_id
    where_sql = " AND ".join(conditions) + (await readable(db, current_user, warehouse_id)).sql("sm.warehouse_id", params)

    count_result = await db.execute(sqlt(f"SELECT COUNT(*) FROM stock_movements sm WHERE sm.tenant_id = :tid AND {where_sql}"), params)
    total = count_result.scalar_one() or 0
    pages = max(1, ceil(total / page_size))
    offset = (page - 1) * page_size

    params["limit"] = page_size
    params["offset"] = offset
    rows = await db.execute(sqlt(f"""
        SELECT sm.*, p.name as product_name, p.name_en as product_name_en, w.name as warehouse_name,
               {stock_service.STOCKTAKE_NUMBER}, {stock_service.TRANSFER_NUMBER}
        FROM stock_movements sm
        LEFT JOIN products p ON p.id = sm.product_id
        LEFT JOIN warehouses w ON w.id = sm.warehouse_id
        WHERE sm.tenant_id = :tid AND {where_sql}
        ORDER BY sm.created_at DESC, sm.id LIMIT :limit OFFSET :offset
    """), params)
    items = [dict(r._mapping) for r in rows.fetchall()]
    return {"items": items, "total": total, "page": page, "size": page_size, "pages": pages}


@router.post("/adjustment/bulk")
async def bulk_adjustment(data: list[StockMovementCreate], db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory")), _=Depends(require_open_period)):
    """Several hand-entered movements at once (adjustments, damage, opening stock with its permission),
    all or none. Body: [{"product_id", "warehouse_id", "movement_type": "adjustment_in", "qty": 10, "note"}]"""
    from fastapi import HTTPException
    if len(data) > 500:
        raise HTTPException(400, "عدد البنود كبير جداً (الحد الأقصى 500)")
    for item in data:
        await _check_hand_movement(db, current_user, item)
    for warehouse_id in sorted({i.warehouse_id for i in data}, key=str):
        await stock_service.lock_many(db, warehouse_id, [i.product_id for i in data if i.warehouse_id == warehouse_id], values=False)
    await stock_service.lock_values(db, {i.product_id for i in data})
    for item in data:
        mv = await stock_service.record_movement(db, item, current_user.id)
        await stock_service.record_adjustment(db, current_user, mv, "تسوية مخزون")
    await db.commit()
    return {"detail": f"تم تسجيل {len(data)} حركة"}


@router.post("/transfer")
async def transfer(data: TransferRequest, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory")),
                   idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    """Move stock between two different warehouses, both of which the user works in."""
    from fastapi import HTTPException
    if data.from_warehouse_id == data.to_warehouse_id:
        raise HTTPException(400, "لا يمكن التحويل من المخزن إلى نفسه — اختر مخزناً آخر للوجهة")
    await verify_warehouse_access(db, current_user, data.from_warehouse_id)
    await verify_warehouse_access(db, current_user, data.to_warehouse_id)
    key = idempotency.key_of(idempotency_key, data.client_id)
    if (first := await idempotency.claim(db, "stock.transfer", key, data.model_dump(exclude={"client_id"}), current_user.id)) is not None:
        return first
    moved = await transfers.send(db, SendIn(from_warehouse_id=data.from_warehouse_id, to_warehouse_id=data.to_warehouse_id, note=data.note,
                                            items=[SendLine(product_id=data.product_id, qty=data.qty)], arrived=True), current_user)
    result = {"detail": "تم التحويل", "ref_id": str(moved.id)}
    await idempotency.remember(db, "stock.transfer", key, result)
    await db.commit()
    return result


@router.get("/low-stock")
async def low_stock(warehouse_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory", "purchases"))):
    """The products that are low by the one rule (`state` "low": all branches together against the
    reorder point), then those at zero in this branch while others have them ("out_here") and those at their
    point in it while all have enough ("low_here"), each with this branch's quantity (`current_qty`, null where it hasn't counted the product) and the total."""
    await readable(db, current_user, warehouse_id)
    return [{"product_id": str(r.id), "product_name": r.name, "name_en": r.name_en, "current_qty": r.here, "total_qty": r.qty,
             "reorder_point": r.reorder_point, "unit": r.unit, "state": r.state, "is_demo": r.is_demo}
            for r in await stock_service.branch_low_stock(db, warehouse_id)]


class ShortBranch(BaseModel):
    id: uuid.UUID
    name: str
    products: int


class ShortOut(BaseModel):
    """`products`: how many need goods, bought or moved, in one of the branches at least; `low`: those of them to buy.
    `branches`: where a shelf is short, the most first."""
    products: int
    low: int
    is_demo: bool
    branches: list[ShortBranch]


@router.get("/low-stock/summary", response_model=ShortOut)
async def low_stock_summary(warehouse_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db),
                            current_user: User = Depends(require_perm("inventory", "purchases"))):
    """How much is short in a branch, or in every branch the user reads."""
    short = await stock_service.short_of(db, (await readable(db, current_user, warehouse_id)).warehouses)
    return {"products": short.products, "low": short.low, "is_demo": short.sample, "branches": [{"id": i, "name": n, "products": p} for i, n, p in short.branches]}


@router.get("/valuation")
async def valuation(warehouse_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("inventory", "reports"))):
    """The branch's stock at average cost and at retail price. Of the products it hasn't counted (`uncounted`, how
    many), only what is recorded is in it: there may be more. `on_the_way`: what it sent and hasn't arrived, at cost,
    which is in no branch's stock."""
    await readable(db, current_user, warehouse_id)
    row = await stock_service.get_valuation(db, warehouse_id)
    _, on_the_way = (await stock_service.on_the_way_from(db)).get(warehouse_id, (0, 0))
    return {"on_the_way": on_the_way, "total_cost_value": money(row.cost_value), "total_retail_value": money(row.retail_value), "product_count": row.product_count or 0,
            "uncounted": (await stock_service.uncounted_products(db)).get(warehouse_id, 0)}


@counts.get("/uncounted", response_model=UncountedPage)
async def uncounted(warehouse_id: uuid.UUID, search: str = Query("", max_length=200), page: int = Query(1, ge=1),
                    page_size: int = Query(50, ge=1, le=200), db: AsyncSession = Depends(get_db),
                    current_user: User = Depends(require_perm("inventory", counting.APPROVE))):
    """The products this branch hasn't counted yet, the most sold first; `total` is how many."""
    await readable(db, current_user, warehouse_id)
    return await counting.uncounted(db, warehouse_id, search=search, page=page, page_size=page_size)


@counts.post("/counts", response_model=CountOut)
async def count(data: CountIn, db: AsyncSession = Depends(get_db),
                current_user: User = Depends(require_perm("inventory", counting.APPROVE)),
                _=Depends(require_open_period)):
    """What was found on the shelf, line by line. Each line answers with a `status`: `saved`;
    `needs_approval` (it changes a balance the books hold and the user lacks `inventory:approve_count`:
    not saved, kept in the audit log); or `already_counted` (`first_only`, left as it was)."""
    await verify_warehouse_access(db, current_user, data.warehouse_id)
    items = await counting.count(db, data, current_user)
    await db.commit()
    return {"items": items}
