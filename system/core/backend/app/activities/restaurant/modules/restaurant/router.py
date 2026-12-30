"""The restaurant's routes. `prototypes` serves the old screens until the new ones replace them."""
from fastapi import APIRouter, Depends

from app.activities.restaurant.modules.restaurant.routes import bill, floor, menu, orders, prototypes, stations
from app.framework.activation import require_module

ON = [Depends(require_module("restaurant"))]
router = APIRouter(tags=["Restaurant"])
router.include_router(prototypes.router, dependencies=ON)
for part in (menu, floor, stations, orders, bill):
    router.include_router(part.router, prefix="/restaurant", dependencies=ON)
router.include_router(bill.documents, prefix="/restaurant")
