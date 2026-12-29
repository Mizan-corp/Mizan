"""Inventory: API routes. Each area is in routes/; URLs are unchanged from before ADR-006."""
from fastapi import APIRouter

from app.activities.general.modules.inventory.routes import (
    branches,
    catalog,
    collections,
    export,
    importing,
    labels,
    products,
    stock,
    stocktakes,
    transfers,
)

router = APIRouter()
router.include_router(export.router)  # before an address with an id
# Before products: /products/import/... must not be read as /products/{product_id}/...
router.include_router(importing.router)
router.include_router(catalog.router)
router.include_router(products.router)
router.include_router(stock.router)
router.include_router(stock.counts)
router.include_router(collections.router)
router.include_router(branches.router)
router.include_router(labels.router)
router.include_router(labels.documents)
router.include_router(stocktakes.router)
router.include_router(stocktakes.documents)
router.include_router(transfers.documents)  # before an address with an id
router.include_router(transfers.router)
