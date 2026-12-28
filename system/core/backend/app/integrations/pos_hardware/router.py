"""POS Hardware & Thermal Printing: API routes. Routes parse the request, check permissions and call service.py."""
from fastapi import APIRouter, Depends

from app.framework.activation import require_module

router = APIRouter(
    prefix="/pos-hardware",
    tags=["POS Hardware & Thermal Printing"],
    dependencies=[Depends(require_module("pos_hardware"))],
)
