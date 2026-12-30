"""None: the modules that book people have their own routes and call service.py."""
from fastapi import APIRouter, Depends

from app.framework.activation import require_module

router = APIRouter(
    prefix="/scheduling",
    tags=["Appointments"],
    dependencies=[Depends(require_module("scheduling"))],
)
