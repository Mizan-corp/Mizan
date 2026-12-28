"""The settings pages (framework/settings.py): what this person may see of them, and one save for all."""
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_current_user
from app.framework import settings
from app.platform.auth.models.user import User

router = APIRouter()


class BothLanguages(BaseModel):
    ar: str
    en: str


Value = bool | int | float | str | BothLanguages | None


class GroupOut(BaseModel):
    id: str
    order: int
    title: str
    title_en: str
    folded: bool | None = None


class PageOut(BaseModel):
    """`view`: a screen of its owner's, inside Settings. `to`: one that is elsewhere for now."""
    id: str
    group: str
    order: int
    icon: str
    title: str
    title_en: str
    intro: str
    intro_en: str
    words: str | None = None
    view: str | None = None
    to: str | None = None


class OptionOut(BaseModel):
    value: str
    label: str
    label_en: str
    help: str | None = None
    help_en: str | None = None


class SettingOut(BaseModel):
    name: str
    key: str
    type: Literal["boolean", "choice", "text", "long_text", "number", "fact", "link"]
    order: int
    label: str
    label_en: str
    help: str | None = None
    help_en: str | None = None
    words: str
    default: Value = None
    options: list[OptionOut] | None = None
    min: int | float | None = None
    max: int | float | None = None
    unit: str | None = None
    unit_en: str | None = None
    placeholder: str | None = None
    ltr: bool | None = None
    to: str | None = None
    also_on: list[str] | None = None


class SectionOut(BaseModel):
    page: str
    id: str
    order: int
    title: str | None = None
    title_en: str | None = None
    note: str | None = None
    note_en: str | None = None
    words: str | None = None
    advanced: bool | None = None
    view: str | None = None
    settings: list[SettingOut]


class ValuesOut(BaseModel):
    """Each setting this person may see, by its full name, as it is now."""
    values: dict[str, Value]


class PagesOut(ValuesOut):
    groups: list[GroupOut]
    pages: list[PageOut]
    sections: list[SectionOut]


class CheckOut(BaseModel):
    """Something the shop has to finish: `title` says what while it isn't done, `name` once it is."""
    page: str
    done: bool
    name: str
    name_en: str
    title: str
    title_en: str
    help: str
    help_en: str


class SettingsOut(PagesOut):
    """`now`: how each page is set, in one line, by the page's id."""
    now: dict[str, BothLanguages]
    checks: list[CheckOut]


class ValuesIn(BaseModel):
    """Only what changed: {"<owner>.<key>": value}; null puts a setting back to its default."""
    values: dict[str, Any]


@router.get("/pages", response_model=SettingsOut, response_model_exclude_unset=True)
async def get_pages(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """The settings pages, their sections and the present values: those of the modules that are on, as
    far as one's permissions reach. With them, how each is set now and what is still to finish."""
    seen = await settings.pages(db, user)
    return {**seen, **await settings.home(db, seen)}


@router.put("/values", response_model=ValuesOut)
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
