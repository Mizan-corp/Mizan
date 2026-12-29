"""Scanning at the till: GET /pos/scan/{code} (a barcode, or a weighing-scale label in retail); and
GET /pos/offline, what the till keeps to sell without a connection."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm, verify_warehouse_access
from app.activities.general.modules.inventory.schemas.product import ProductOut
from app.activities.general.modules.inventory.services.products import for_viewer
from app.platform.auth.models.user import User
from app.activities.general.modules.pos import offline, service

router = APIRouter(prefix="/pos", tags=["pos"])


@router.get("/scan/{code}")
async def scan(code: str, warehouse_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db),
               current_user: User = Depends(require_perm("pos"))):
    """`available`: the branch's stock of the product, when a branch is given and has counted it (the till
    warns when the cart goes over it); null for a service or a product not counted there."""
    from app.activities.general.modules.inventory.services.stock import get_balance, is_counted

    found = await service.scan(db, code)
    available = None
    if warehouse_id:
        if await is_counted(db, found["product"].id, warehouse_id):
            available = str(await get_balance(db, found["product"].id, warehouse_id))
    # Without costs unless the cashier may see them (INV-8).
    return {"product": for_viewer(ProductOut.model_validate(found["product"]), current_user), "qty": str(found["qty"]), "scale": found["scale"],
            "available": available}


@router.get("/offline")
async def offline_catalogue(warehouse_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                            current_user: User = Depends(require_perm("pos"))):
    """The branch's products, prices and stock for the till to keep on the device (no costs)."""
    await verify_warehouse_access(db, current_user, warehouse_id)
    kept = await offline.catalogue(db, current_user, warehouse_id)
    await offline.till_seen(db, current_user, warehouse_id, kept["at"])
    return kept
