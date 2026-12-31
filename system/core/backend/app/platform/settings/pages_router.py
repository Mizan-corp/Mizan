"""The settings pages (framework/settings.py): what this person may see of them, and one save for all."""
from dataclasses import asdict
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


class PreviewBox(BaseModel):
    """Beside a page: what its settings make. `open` is the button that shows it on a phone; the line under
    it ends with a link to the page `source`, where the rest of it comes from."""
    title: str
    title_en: str
    open: str
    open_en: str
    note: str
    note_en: str
    source: str


class PreviewTab(BaseModel):
    """What one section makes: its name in the box, and what isn't real in it. `view` draws it in the app; without one
    `POST /settings/preview` does."""
    title: str
    title_en: str
    note: str
    note_en: str
    view: str | None = None


class PageOut(BaseModel):
    """`view`: a screen of its owner's, inside Settings. `to`: one that is elsewhere for now. `each`: the things it
    lists that others may ask something about, and where under it: {"role": "roles"}."""
    id: str
    group: str | None = None
    order: int
    icon: str
    title: str
    title_en: str
    intro: str
    intro_en: str
    words: str | None = None
    view: str | None = None
    to: str | None = None
    preview: PreviewBox | None = None
    each: dict[str, str] | None = None


class OptionOut(BaseModel):
    """`mm`: the width of a paper roll, drawn beside its name."""
    value: str
    label: str
    label_en: str
    help: str | None = None
    help_en: str | None = None
    mm: int | None = None


class SettingOut(BaseModel):
    """`max` of a text is its longest. `suggest`: words to put in an empty text with a tap, never by themselves.
    `beside`: the full name of the setting this switch is drawn next to. `needs`: that of the switch it does
    nothing without. `grant`: the permission a setting asked about each thing is about, and `not_granted` what is
    said where it isn't given. `missing`: said by the field while a check of the first page names it. `told`: the
    names of whoever a notice, or what a switch is about, goes to.
    `view`: drawn by its owner, under its name."""
    name: str
    key: str
    type: Literal["boolean", "choice", "many", "text", "long_text", "number", "hours", "image", "fact", "notice", "link"]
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
    whole: bool | None = None
    unit: str | None = None
    unit_en: str | None = None
    placeholder: str | None = None
    suggest: str | None = None
    ltr: bool | None = None
    beside: str | None = None
    needs: str | None = None
    grant: str | None = None
    not_granted: str | None = None
    not_granted_en: str | None = None
    missing: str | None = None
    missing_en: str | None = None
    told: BothLanguages | None = None
    view: str | None = None
    to: str | None = None
    also_on: list[str] | None = None


class BesideOut(BaseModel):
    """The column of switches next to a section's fields: its heading, its name on a phone, and each state."""
    title: str
    title_en: str
    label: str
    label_en: str
    on: str
    on_en: str
    off: str
    off_en: str


class SectionOut(BaseModel):
    """`each`: which of the things its page lists its settings are asked about, once for each.
    `needs`: as a setting's, for all of it."""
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
    preview: PreviewTab | None = None
    beside: BesideOut | None = None
    each: str | None = None
    needs: str | None = None
    settings: list[SettingOut]


class ValuesOut(BaseModel):
    """Each setting this person may see, by its full name, as it is now."""
    values: dict[str, Value]


class PagesOut(ValuesOut):
    groups: list[GroupOut]
    pages: list[PageOut]
    sections: list[SectionOut]


class CheckOut(BaseModel):
    """Something the shop has to finish: `title` says what while it isn't done, `name` once it is. `none`:
    what to tap for a shop that has none ("" when it isn't offered). `missing`: the settings still to write."""
    page: str
    done: bool
    name: str
    name_en: str
    title: str
    title_en: str
    help: str
    help_en: str
    none: str
    none_en: str
    missing: list[str]


class SettingsOut(PagesOut):
    """`now`: how each page is set, in one line, by the page's id."""
    now: dict[str, BothLanguages]
    checks: list[CheckOut]


class ValuesIn(BaseModel):
    """Only what changed: {"<owner>.<key>": value}; null puts a setting back to its default."""
    values: dict[str, Any]


class PreviewIn(ValuesIn):
    """`section`: "<page>/<section>"; `values`: what is typed on the page and not saved."""
    section: str
    lang: Literal["ar", "en"] = "ar"


class PreviewOut(BaseModel):
    """A page to show in a frame, without scripts. Its paper in millimetres; a roll has no height."""
    html: str
    width: int
    height: int | None


class NoneIn(BaseModel):
    page: str
    none: bool


class DoneOut(BaseModel):
    ok: bool = True


def refused(e: settings.Refused) -> JSONResponse:
    """A 422 that names each setting, so the message goes beside its field."""
    return JSONResponse(status_code=422, content={
        "detail": str(e), "problems": {name: {"ar": ar, "en": en} for name, (ar, en) in e.problems.items()}})


NOT_YOURS = "الإعداد ده مش متاح ليك."


@router.get("/pages", response_model=SettingsOut, response_model_exclude_unset=True)
async def get_pages(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """The settings pages, their sections and the present values: those of the modules that are on, as
    far as one's permissions reach. With them, how each is set now and what is still to finish."""
    seen = await settings.pages(db, user)
    return {**seen, **await settings.home(db, seen)}


@router.put("/values", response_model=ValuesOut)
async def put_values(data: ValuesIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Save what changed on any of the pages, all or none."""
    try:
        values = await settings.save(db, user, data.values)
    except KeyError:
        await db.rollback()
        raise HTTPException(403, NOT_YOURS) from None
    except settings.Refused as e:
        await db.rollback()
        return refused(e)
    await db.commit()
    return {"values": values}


@router.post("/preview", response_model=PreviewOut)
async def post_preview(data: PreviewIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """What a section's settings would make with what is typed on its page. Saves nothing."""
    try:
        return asdict(await settings.preview(db, user, data.section, data.values, data.lang))
    except KeyError:
        raise HTTPException(403, NOT_YOURS) from None
    except settings.Refused as e:
        return refused(e)


@router.put("/none", response_model=DoneOut)
async def put_none(data: NoneIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """"The shop has none": answers what the first page asks to finish, once for the whole shop."""
    try:
        await settings.none(db, user, data.page, data.none)
    except KeyError:
        raise HTTPException(403, NOT_YOURS) from None
    await db.commit()
    return DoneOut()
