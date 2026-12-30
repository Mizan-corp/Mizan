"""Batches and expiry (FEFO): API routes. Routes parse the request, check permissions and call service.py."""
import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.activities.general.modules.inventory.services.stock import lock_balances
from app.framework.activation import require_module
from app.activities.pharmacy.modules.batches import service
from app.activities.pharmacy.modules.batches.models import Lot
from app.platform.audit.service import log as audit_log
from app.platform.permissions.branches import must_change, must_read, readable
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(
    prefix="/modules/batches",
    tags=["Batches and expiry (FEFO)"],
    dependencies=[Depends(require_module("batches"))],
)

LOT_NOT_FOUND = "التشغيلة غير موجودة"


class LotStatus(BaseModel):
    status: Literal["active", "quarantined"]


class LotDate(BaseModel):
    """`qty`: how many of them are of this batch, all when left out. `seen`: how many the screen showed."""
    batch_number: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    expiry_date: date
    qty: Decimal | None = Field(None, gt=0, max_digits=14, decimal_places=3)
    seen: Decimal


@router.get("")
async def list_lots(product_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None,
                    include_empty: bool = False, db: AsyncSession = Depends(get_db), user=Depends(require_perm("inventory", "pos"))):
    """A product's batches (or all) in the branches the user reads, soonest expiry first: what FEFO will sell next."""
    params = {"p": str(product_id) if product_id else None, "tid": bound_tenant_id(), "all": include_empty, "today": clock.today()}
    theirs = (await readable(db, user, warehouse_id)).sql("l.warehouse_id", params)
    rows = (await db.execute(text(f"""
        SELECT l.id, l.product_id, p.name AS product_name, l.warehouse_id, w.name AS warehouse_name, l.batch_number,
               l.expiry_date, l.qty, l.unit_cost, l.status, l.received_at, (l.expiry_date - CAST(:today AS date)) AS days_left
        FROM batches_lots l JOIN products p ON p.id = l.product_id JOIN warehouses w ON w.id = l.warehouse_id
        WHERE l.tenant_id = :tid AND (CAST(:p AS uuid) IS NULL OR l.product_id = CAST(:p AS uuid))
          AND (:all OR l.qty > 0){theirs}
        ORDER BY p.name, l.expiry_date NULLS LAST, l.received_at
        LIMIT 500
    """), params)).mappings().all()
    return [dict(r) for r in rows]


@router.get("/expiring")
async def expiring(days: int = Query(90, ge=0, le=730), warehouse_id: uuid.UUID | None = None,
                   db: AsyncSession = Depends(get_db), user=Depends(require_perm("inventory", "pos"))):
    """Expired batches, then those expiring within `days`, in the branches the user reads."""
    return await service.expiring(db, days, await readable(db, user, warehouse_id))


@router.get("/undated")
async def undated(search: str = Query("", max_length=100), page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                  warehouse_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user=Depends(require_perm("inventory", "pos"))):
    """The medicines in stock with no expiry date (a count finds them so), in the branches the user reads."""
    return await service.undated(db, await readable(db, user, warehouse_id), search, page, page_size)


@router.post("/{lot_id}/date")
async def write_date(lot_id: uuid.UUID, data: LotDate, db: AsyncSession = Depends(get_db), user=Depends(require_perm("inventory"))):
    """Writes the batch number and the expiry date of goods that have none, all of them or some."""
    found = (await db.execute(text("SELECT l.warehouse_id, l.product_id, p.name FROM batches_lots l JOIN products p ON p.id = l.product_id "
                                   "WHERE l.id = :l AND l.tenant_id = :t"), {"l": lot_id, "t": bound_tenant_id()})).one_or_none()
    if found is None:
        raise HTTPException(404, LOT_NOT_FOUND)
    await must_change(db, user, found.warehouse_id, missing=LOT_NOT_FOUND, what="التشغيلة دي")
    await lock_balances(db, found.warehouse_id, [found.product_id])  # as a sale does before it takes from the batches
    lot = await service.locked(db, lot_id)
    if lot is None:
        raise HTTPException(404, LOT_NOT_FOUND)
    into, left = await service.write_date(db, lot, data.batch_number, data.expiry_date, data.qty, data.seen)
    await audit_log(db, "batch", "date", user.id, user.full_name, found.product_id,
                    {"product": found.name, "batch_number": into.batch_number, "expiry_date": data.expiry_date.isoformat(), "qty": str(data.seen - left)},
                    branch_id=found.warehouse_id)
    await db.commit()
    return {"id": str(into.id), "batch_number": into.batch_number, "expiry_date": data.expiry_date, "left": left}


@router.post("/{lot_id}/status")
async def set_status(lot_id: uuid.UUID, data: LotStatus, db: AsyncSession = Depends(get_db),
                     user=Depends(require_perm("inventory"))):
    """Quarantine a batch (it isn't sold) or release it."""
    lot = await db.get(Lot, lot_id)
    if not lot:
        raise HTTPException(404, LOT_NOT_FOUND)
    await must_change(db, user, lot.warehouse_id, missing=LOT_NOT_FOUND, what="التشغيلة دي")
    lot.status = data.status
    await db.commit()
    return {"id": str(lot.id), "status": lot.status}


@router.get("/{lot_id}/trace")
async def trace(lot_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(require_perm("inventory"))):
    """Where a batch went: every movement in and out (for recalls)."""
    branch = await db.scalar(text("SELECT warehouse_id FROM batches_lots WHERE id = :l"), {"l": lot_id})
    if branch is None:
        raise HTTPException(404, LOT_NOT_FOUND)
    await must_read(db, user, branch, missing=LOT_NOT_FOUND)
    rows = (await db.execute(text("""
        SELECT lm.qty, lm.created_at, m.movement_type::text AS movement_type, m.ref_type, m.ref_id,
               s.invoice_number, c.name AS customer_name
        FROM batches_lot_movements lm JOIN stock_movements m ON m.id = lm.movement_id
        LEFT JOIN sales s ON s.id = m.sale_id LEFT JOIN customers c ON c.id = s.customer_id
        WHERE lm.tenant_id = :tid AND lm.lot_id = :l ORDER BY lm.created_at
    """), {"tid": bound_tenant_id(), "l": lot_id})).mappings().all()
    return [dict(r) for r in rows]
