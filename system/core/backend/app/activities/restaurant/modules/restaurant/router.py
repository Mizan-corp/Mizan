"""The restaurant's routes. `prototypes` serves the old screens until the new ones replace them."""
from fastapi import APIRouter, Depends

from app.activities.restaurant.modules.restaurant.routes import floor, menu, orders, prototypes, stations
from app.framework.activation import require_module

ON = [Depends(require_module("restaurant"))]
router = APIRouter(tags=["Restaurant"], dependencies=ON)
router.include_router(prototypes.router)
for part in (menu, floor, stations, orders):
    router.include_router(part.router, prefix="/restaurant")
