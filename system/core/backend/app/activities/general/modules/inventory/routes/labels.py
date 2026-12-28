"""Barcode labels (services/labels.py): what can be printed, a barcode for products without one, and the
page that prints itself."""
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.services import labels
from app.db.base import get_db
from app.dependencies import get_print_user, require_perm
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.platform.printing.routes import PRINT_ERRORS, PrintRoute

router = APIRouter(prefix="/inventory/labels", tags=["labels"])
# Whoever keeps the products or receives them labels them.
PERMS = ("inventory", "purchases")

Ids = Annotated[list[uuid.UUID], Field(min_length=1, max_length=labels.MAX_PRODUCTS)]


class ProductsIn(BaseModel):
    product_ids: Ids


@router.post("/products")
async def label_products(data: ProductsIn, db: AsyncSession = Depends(get_db), _: User = Depends(require_perm(*PERMS))):
    """These products' barcodes, and the label sizes each fits. A POST for its list of ids; it changes nothing."""
    return {"items": await labels.label_info(db, data.product_ids)}


@router.post("/barcodes")
async def give_barcodes(data: ProductsIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(*PERMS))):
    """A barcode of the shop's own for each of these products that has none."""
    given = await labels.give_barcodes(db, data.product_ids, user)
    return {"given": given, "items": await labels.label_info(db, data.product_ids)}


documents = APIRouter(prefix="/inventory/labels", tags=["labels"], route_class=PrintRoute)


@documents.get("/print", response_class=HTMLResponse)
async def print_labels(items: Annotated[str, Query(min_length=1, max_length=8000)],
                       size: Annotated[str, Query(pattern=f"^({'|'.join(labels.SIZES)})$")],
                       lang: Literal["ar", "en"] = "ar", price: bool = True, shop: bool = True,
                       start: Annotated[int, Query(ge=1, le=65)] = 1,
                       db: AsyncSession = Depends(get_db), user: User = Depends(get_print_user)):
    """The labels, `items` as `<product id>:<how many>,…`. Opened in a tab with a print token."""
    if not can(user, *PERMS):
        raise HTTPException(403, PRINT_ERRORS[403])
    page = await labels.print_labels(db, labels.parse_items(items), size_key=size, lang=lang, price=price, shop=shop, start=start)
    return HTMLResponse(page, headers={"Cache-Control": "private, no-store"})
