"""«شكل الشغل» for the app: what is on, what a press would change, and saving it (framework/shape.py)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework import shape
from app.platform.auth.models.user import User

router = APIRouter(prefix="/shape")


class Pressed(BaseModel):
    name: str = Field(max_length=80)
    on: bool


class Presses(BaseModel):
    presses: list[Pressed] = Field(default_factory=list, max_length=200)

    def played(self) -> list[shape.Press]:
        return [shape.Press(p.name, p.on) for p in self.presses]


class Saving(Presses):
    expects: list[str] = Field(max_length=500)  # what the page said would change, by name


class Said(BaseModel):
    ar: str
    en: str


class BecauseOut(BaseModel):
    kind: str
    name: Said


class WorkOut(BaseModel):
    names: list[str] = []  # whose it is, and in which branch
    text: str
    text_en: str
    at: str | None = None
    to: str | None = None
    open: str | None = None
    open_en: str | None = None


class UnfinishedOut(BaseModel):
    name: str
    of: Said | None  # whose work it is, when it is another's that would go along
    work: list[WorkOut]


class SwitchOut(BaseModel):
    name: str
    label: Said
    about: Said
    intro: Said | None
    icon: str
    on: bool
    was: bool
    may_close: bool
    because: BecauseOut | None
    says: Said | None
    inside: list[SwitchOut]


class ChangeOut(BaseModel):
    name: str
    label: Said | None  # none for what only goes along with another
    on: bool


class ShapeOut(BaseModel):
    lines: list[SwitchOut]
    always: list[Said]
    presses: list[Pressed]
    changes: list[ChangeOut]
    unfinished: UnfinishedOut | None


def _said(words: shape.Words) -> Said:
    return Said(ar=words[0], en=words[1])


def _switch(s: shape.Switch) -> SwitchOut:
    return SwitchOut(name=s.name, label=_said(s.label), about=_said(s.about), intro=_said(s.intro) if s.intro[0] else None, icon=s.icon, on=s.on, was=s.was, may_close=s.may_close,
                     because=BecauseOut(kind=s.because[0], name=_said(s.because[1])) if s.because else None,
                     says=_said(s.says) if s.says else None, inside=[_switch(i) for i in s.inside])


async def _page(db: AsyncSession, draft: shape.Draft) -> ShapeOut:
    lines, always = await shape.drawn(db, draft)
    names = {s.name: s.label for line in lines for s in (line, *line.inside)}
    names |= {i.name: i.label for line in lines for i in line.inside}
    un = draft.unfinished
    return ShapeOut(
        lines=[_switch(s) for s in lines], always=[_said(s.label) for s in always],
        presses=[Pressed(name=p.name, on=p.on) for p in draft.presses],
        changes=[ChangeOut(name=name, label=_said(names[name]) if name in names else None, on=on) for name, on in draft.changed()],
        unfinished=UnfinishedOut(name=un.name, of=_said(shape.called(un.module, draft.activity)) if un.module else None,
                                 work=[WorkOut(**{k: w[k] for k in WorkOut.model_fields if k in w}) for w in un.work]) if un else None)


@router.get("", response_model=ShapeOut)
async def the_shape(db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("settings"))):
    return await _page(db, await shape.play(db))


@router.post("/look", response_model=ShapeOut)
async def look(sent: Presses, db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("settings"))):
    """What these presses would change. Nothing is written."""
    return await _page(db, await shape.play(db, sent.played()))


@router.put("", response_model=ShapeOut)
async def save_the_shape(sent: Saving, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("settings"))):
    await shape.save(db, user, sent.played(), set(sent.expects))
    await db.commit()
    return await _page(db, await shape.play(db))
