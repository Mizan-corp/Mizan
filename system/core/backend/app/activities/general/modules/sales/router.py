"""Sales: API routes. Each area is in routes/; URLs are unchanged from before ADR-006."""
from fastapi import APIRouter

from app.activities.general.modules.sales.routes import discounts, documents, export, held, invoices, orders, sales

router = APIRouter()
router.include_router(export.router)  # before an address with an id
router.include_router(discounts.router)  # before /sales/{sale_id}
router.include_router(orders.router)
router.include_router(held.router)
router.include_router(sales.router)
router.include_router(invoices.router)
router.include_router(documents.router)
