"""Purchases: API routes. Each area is in routes/; URLs are unchanged from before ADR-006."""
from fastapi import APIRouter

from app.activities.general.modules.purchases.routes import documents, export, importing, purchases, suppliers

router = APIRouter()
router.include_router(export.router)  # before an address with an id
router.include_router(purchases.router)
router.include_router(documents.router)
# Before suppliers: /suppliers/import/... must not be read as /suppliers/{sid}/...
router.include_router(importing.router)
router.include_router(suppliers.router)
