"""The till's settings for whoever sells. They are changed on the settings pages (settings.json), by
whoever holds `settings`; a cashier doesn't, and the till has to obey them all the same."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.loader import registry

router = APIRouter(prefix="/pos", tags=["pos"])


class TillValues(BaseModel):
    require_active_shift: bool
    allow_price_override: bool
    enable_quick_numpad: bool
    auto_print_receipt: bool
    fractional_units: str


class TillSettingsOut(BaseModel):
    values: TillValues


@router.get("/settings", response_model=TillSettingsOut)
async def till_settings(db: AsyncSession = Depends(get_db), _=Depends(require_perm("pos", "sales"))):
    return {"values": (await registry.get_settings(db, "pos"))["values"]}
