"""Settings › Fields: the owner's field editor (ERP-GAPS G4). The fields a record's form shows
beyond its built-in ones: the activity's (from its variants) and the workspace's own. The owner
adds fields, renames them, hides them, and marks them required, sensitive, searchable or shown
on the site; a variant's field keeps its type and stays sensitive when the variant says so.
Removing a field of the workspace keeps the values already saved on records.

Records are offered once a module declares their form (manifest "forms"), so a field added here
always shows somewhere. Permission: `settings`."""
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework import fields as F
from app.framework.activation import get_active_modules
from app.framework.hooks import workspace_activity
from app.framework.screens import installed

router = APIRouter()


class FieldIn(BaseModel):
    label: str = Field("", max_length=128)
    label_en: str = Field("", max_length=128)
    type: str = "text"
    options: list[str] | None = Field(None, max_length=100)
    required: bool = False
    searchable: bool = False
    sensitive: bool = False
    public: bool = False
    hidden: bool = False
    position: int = Field(0, ge=0, le=10_000)


def _records() -> dict[str, dict]:
    from app.framework.layouts import forms

    declared = forms()
    return {r: declared[r] for r in F.RECORDS if r in declared}


def _record(record: str) -> dict:
    form = _records().get(record)
    if form is None:
        raise HTTPException(404, "سجل غير معروف")
    return form


async def _row(db: AsyncSession, record: str, key: str) -> F.WorkspaceField | None:
    return (await db.execute(select(F.WorkspaceField).where(F.WorkspaceField.record == record,
                                                            F.WorkspaceField.key == key))).scalar_one_or_none()


async def _out(db: AsyncSession, record: str, activity_id: str | None) -> dict:
    form = _record(record)
    own = {k for k, in (await db.execute(select(F.WorkspaceField.key).where(F.WorkspaceField.record == record))).all()}
    label, label_en = F.RECORD_LABELS.get(record, (form["label"], record))
    return {"record": record, "label": label, "label_en": label_en,
            "builtin": [{"key": f["key"], "label": f.get("label") or f["key"], "label_en": f.get("label_en")} for f in form["fields"]],
            "fields": [{**f, "own": f.get("source") == "workspace", "changed": f["key"] in own}
                       for f in await F.fields_for(db, record, activity_id, include_hidden=True)]}


@router.get("/fields")
async def list_records(db: AsyncSession = Depends(get_db), _=Depends(require_perm("settings"))):
    """Every record of a module that is on, with its fields (hidden ones too), and the owner's types."""
    activity_id, active = await workspace_activity(db), await get_active_modules(db)
    return {"types": list(F.OWNER_TYPES), "records": [await _out(db, r, activity_id) for r, form in _records().items() if installed(form["module"], active)]}


def _new_key(data: FieldIn, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", data.label_en.lower()).strip("_")[:40]
    if not base or not base[0].isalpha():
        base = "field"
    key = base
    while key in taken:
        key = f"{base}_{secrets.token_hex(2)}"
    return key


@router.post("/fields/{record}", status_code=201)
async def add_field(record: str, data: FieldIn, db: AsyncSession = Depends(get_db), _=Depends(require_perm("settings"))):
    """A new field of the workspace's own; its key comes from the English name."""
    form = _record(record)
    if not data.label.strip():
        raise HTTPException(422, "اسم الحقل مطلوب")
    activity_id = await workspace_activity(db)
    taken = {f["key"] for f in form["fields"]} | {f["key"] for f in await F.fields_for(db, record, activity_id, include_hidden=True)}
    taken |= {k for k, in (await db.execute(select(F.WorkspaceField.key).where(F.WorkspaceField.record == record))).all()}
    key = _new_key(data, taken)
    db.add(F.WorkspaceField(record=record, key=key, definition=F.check_definition(data.model_dump()),
                            hidden=data.hidden, position=data.position))
    await db.commit()
    return next(f for f in (await _out(db, record, activity_id))["fields"] if f["key"] == key)


@router.put("/fields/{record}/{key}")
async def save_field(record: str, key: str, data: FieldIn, db: AsyncSession = Depends(get_db),
                     _=Depends(require_perm("settings"))):
    """Change a field: the workspace's own, or the activity's (labels, flags, choices, hidden)."""
    _record(record)
    activity_id = await workspace_activity(db)
    base = {f["key"]: f for f in F.variant_fields(record, activity_id)}.get(key)
    row = await _row(db, record, key)
    if base is None and row is None:
        raise HTTPException(404, "الحقل غير موجود")
    if base is None and not data.label.strip():
        raise HTTPException(422, "اسم الحقل مطلوب")
    if base is None and F.type_of(row.definition or {}) != F.type_of({"type": data.type}):
        raise HTTPException(422, "نوع الحقل لا يتغير بعد إضافته؛ أضف حقلًا جديدًا")
    definition = F.check_definition(data.model_dump(), base)
    if row is None:
        row = F.WorkspaceField(record=record, key=key)
        db.add(row)
    row.definition, row.hidden, row.position = definition, data.hidden, data.position
    await db.commit()
    return next(f for f in (await _out(db, record, activity_id))["fields"] if f["key"] == key)


@router.delete("/fields/{record}/{key}", status_code=204)
async def remove_field(record: str, key: str, db: AsyncSession = Depends(get_db), _=Depends(require_perm("settings"))):
    """Remove the workspace's own field (values already saved stay on the records), or put the
    activity's field back as the activity defines it."""
    _record(record)
    row = await _row(db, record, key)
    if row is None:
        raise HTTPException(404, "الحقل غير موجود")
    await db.delete(row)
    await db.commit()
