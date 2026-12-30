"""«مين عمل إيه» (activity.py): its page, its filters and its Excel file. All of it is read-only."""
import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.sheets import Cut, download, to_excel
from app.platform.audit import activity
from app.platform.audit.schemas import ActivityOut, FiltersOut

router = APIRouter(prefix="/audit", tags=["audit"])
can_read = require_perm("audit")
Lang = Literal["ar", "en"]
COLUMNS = ["date", "who", "what", "was", "now", "all_details", "warehouse", "reason"]


def asked(who: uuid.UUID | None = None, kind: Annotated[str | None, Query(max_length=40)] = None, branch: uuid.UUID | None = None,
          from_date: date | None = None, to_date: date | None = None) -> activity.Asked:
    return activity.Asked(who, kind, branch, from_date, to_date)


@router.get("/activity", response_model=ActivityOut)
async def list_activity(filters: activity.Asked = Depends(asked), lang: Lang = "ar", page: int = Query(1, ge=1, le=100_000),
                        page_size: int = Query(50, ge=1, le=100), db: AsyncSession = Depends(get_db), user=Depends(can_read)):
    return await activity.page(db, user, filters, lang, page, page_size)


@router.get("/activity/filters", response_model=FiltersOut)
async def activity_filters(lang: Lang = "ar", db: AsyncSession = Depends(get_db), user=Depends(can_read)):
    return await activity.choices(db, user, lang)


@router.get("/activity/export", response_class=StreamingResponse)
async def export_activity(filters: activity.Asked = Depends(asked), cut: Cut = False, db: AsyncSession = Depends(get_db), user=Depends(can_read)):
    rows, note = await activity.sheet(db, user, filters, cut)
    return download(await to_excel(rows, "مين عمل إيه", COLUMNS, note), "who-did-what.xlsx")
