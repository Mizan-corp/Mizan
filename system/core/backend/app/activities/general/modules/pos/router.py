"""Point of sale: API routes. Each area is in routes/; URLs are unchanged from before ADR-006."""
from fastapi import APIRouter

from app.activities.general.modules.pos.routes import scan, settings, shifts

router = APIRouter()
router.include_router(shifts.router)
router.include_router(scan.router)
router.include_router(settings.router)
