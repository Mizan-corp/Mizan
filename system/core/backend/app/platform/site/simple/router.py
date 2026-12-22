"""The Simple Studio's site endpoints (ADR-017 D4): state, build preview and build.

`GET /site/simple/state` always answers (it carries `enabled`, which the Studio entry uses to
pick its mode). While the workspace is not in SIMPLE_STUDIO_WORKSPACES every other endpoint
answers 404.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User

from . import service
from .schemas import BuildIn

router = APIRouter(prefix="/site/simple", tags=["Site Simple Studio"])


async def require_enabled(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.manage"))) -> User:
    from app.platform.site.simple_flag import simple_studio_enabled
    # The server setting or the workspace's own opt-in (ADR-017 D6).
    if not await simple_studio_enabled(db):
        raise HTTPException(404, "غير متاح")
    return user


@router.get("/state")
async def state(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.manage"))):
    return await service.get_state(db, user)


@router.post("/build/preview")
async def build_preview(data: BuildIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """What a build would write, written nowhere."""
    return await service.preview(db, data, user)


@router.post("/build")
async def build(data: BuildIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """Every page as a draft, the header, footer and colours, and the product and service
    records, in one transaction. Nothing becomes public: publishing stays the owner's step."""
    return await service.build(db, data, user)
