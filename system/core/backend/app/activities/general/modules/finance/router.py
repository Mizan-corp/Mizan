"""Finance: API routes. Each area is in routes/; URLs are unchanged from before ADR-006."""
from fastapi import APIRouter

from app.activities.general.modules.finance.routes import expenses, export, finance, ledger, periods, safes, wallets

router = APIRouter()
router.include_router(export.router)  # before an address with an id
router.include_router(ledger.router)
router.include_router(finance.router)
router.include_router(safes.router)
router.include_router(wallets.router)
router.include_router(expenses.router)
router.include_router(periods.router)
