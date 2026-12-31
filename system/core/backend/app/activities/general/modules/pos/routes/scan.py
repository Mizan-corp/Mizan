"""Scanning at the till: GET /pos/scan/{code} (a barcode, or a weighing-scale label in retail); and
GET /pos/offline, what the till keeps to sell without a connection. POST /pos/offline/let-go: a refused sale leaves it."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm, verify_warehouse_access
from app.activities.general.modules.inventory.schemas.product import ProductOutWithBalance
from app.activities.general.modules.inventory.services.products import for_viewer
from app.platform.auth.models.user import User
from app.activities.general.modules.pos import let_go, offline, service

router = APIRouter(prefix="/pos", tags=["pos"])


@router.get("/scan/{code}")
async def scan(code: str, warehouse_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db),
               current_user: User = Depends(require_perm("pos"))):
    """`available`: what the branch can sell of the product, when a branch is given and has counted it (the till
    warns when the cart goes over it); null for a service or a product not counted there. The product's
    `expired_qty`, `held_qty` and `needs_date_qty`: what the branch has beside that and can't sell. `undated_qty`: how
    much of what it can sell has no expiry date."""
    from app.activities.general.modules.inventory.services.stock import get_balance, is_counted, not_for_sale, sold_undated

    found = await service.scan(db, code)
    # Without costs unless the cashier may see them (INV-8).
    product = for_viewer(ProductOutWithBalance.model_validate(found["product"]), current_user)
    available = None
    if warehouse_id:
        if await is_counted(db, product.id, warehouse_id):
            cut = (await not_for_sale(db, [product.id], warehouse_id) or {}).get((product.id, warehouse_id), {})
            product.expired_qty, product.held_qty, product.needs_date_qty = (cut.get(why, 0) for why in ("expired", "held", "needs_date"))
            product.undated_qty = (await sold_undated(db, [product.id], warehouse_id)).get((product.id, warehouse_id), 0)
            available = str(await get_balance(db, product.id, warehouse_id) - sum(cut.values()))
    return {"product": product, "qty": str(found["qty"]), "scale": found["scale"],
            "available": available}


@router.get("/offline")
async def offline_catalogue(warehouse_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                            current_user: User = Depends(require_perm("pos"))):
    """The branch's products, prices and stock for the till to keep on the device (no costs)."""
    await verify_warehouse_access(db, current_user, warehouse_id)
    kept = await offline.catalogue(db, current_user, warehouse_id)
    await offline.till_seen(db, current_user, warehouse_id, kept["at"])
    return kept


@router.post("/offline/let-go", response_model=let_go.WasRecorded)
async def let_go_of_a_kept_sale(data: let_go.LetGo, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("pos"))):
    """Before a refused sale leaves the device: written in the audit trail, once."""
    await verify_warehouse_access(db, current_user, data.warehouse_id)
    number = await let_go.let_go(db, current_user, data)
    await db.commit()
    return {"recorded": number}
