"""«اقفل الموقع»: the owner closes the site for a while from the ERP's website screen, and opens it again there.

Every public address then answers with the plain "closed" page (website_api/site_closed.py), and nothing on the site takes
an order or a message. Pages, orders and what is published stay as they are. Kept as one setting of the workspace, which
the public site reads with the site's own row.
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm

KEY, CLOSED = "site_closed", "true"

closing_router = APIRouter(prefix="/site/closed", tags=["Site pages"])


class ClosedOut(BaseModel):
    closed: bool


class ClosedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    closed: bool


async def is_closed(db: AsyncSession) -> bool:
    from app.platform.settings.models import StoreSetting
    return await db.scalar(select(StoreSetting.value).where(StoreSetting.key == KEY)) == CLOSED


@closing_router.get("", response_model=ClosedOut, dependencies=[Depends(require_perm("site.design", "site.settings"))])
async def read(db: AsyncSession = Depends(get_db)):
    return ClosedOut(closed=await is_closed(db))


@closing_router.put("", response_model=ClosedOut)
async def write(data: ClosedIn, db: AsyncSession = Depends(get_db), user=Depends(require_perm("site.settings"))):
    from app.platform.audit import service as audit
    from app.platform.settings.branding import upsert_setting

    if await is_closed(db) != data.closed:
        await upsert_setting(db, KEY, CLOSED if data.closed else "false")
        await audit.log(db, "site_closed", "close" if data.closed else "open", user.id, getattr(user, "full_name", None),
                        changes={"closed": data.closed})
        await db.commit()
    return ClosedOut(closed=data.closed)
