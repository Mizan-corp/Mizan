"""The till's settings for whoever sells. They are changed on the settings pages (settings.json), by
whoever holds `settings`; a cashier doesn't, and the till has to obey them all the same."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.loader import registry

router = APIRouter(prefix="/pos", tags=["pos"])


@router.get("/settings")
async def till_settings(db: AsyncSession = Depends(get_db), _=Depends(require_perm("pos", "sales"))):
    return {"values": (await registry.get_settings(db, "pos"))["values"]}
