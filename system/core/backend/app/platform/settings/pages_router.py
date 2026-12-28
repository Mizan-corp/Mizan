"""The settings pages (framework/settings.py): what this person may see of them, and one save for all."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_current_user
from app.framework import settings
from app.platform.auth.models.user import User

router = APIRouter()


class ValuesIn(BaseModel):
    """Only what changed: {"<owner>.<key>": value}; null puts a setting back to its default."""
    values: dict[str, Any]


@router.get("/pages")
async def get_pages(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """The settings pages, their sections and the present values: those of the modules that are on, as
    far as one's permissions reach."""
    return await settings.pages(db, user)


@router.put("/values")
async def put_values(data: ValuesIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Save what changed on any of the pages, all or none. A refused value is a 422 that names the
    setting, so the message goes beside its field."""
    try:
        values = await settings.save(db, user, data.values)
    except KeyError:
        await db.rollback()
        raise HTTPException(403, "الإعداد ده مش متاح ليك.") from None
    except settings.Refused as e:
        await db.rollback()
        return JSONResponse(status_code=422, content={
            "detail": str(e), "problems": {name: {"ar": ar, "en": en} for name, (ar, en) in e.problems.items()}})
    await db.commit()
    return {"values": values}
