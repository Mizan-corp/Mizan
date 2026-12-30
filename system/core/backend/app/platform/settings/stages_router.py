"""Settings › Stages: the owner's changes to the stages their activity ships (ERP-GAPS G3).

The owner renames a stage (Arabic and English), hides one that isn't required, and chooses whether
customers see it on the site; a closed stage (done, cancelled) they always see. The set itself, its order and the moves allowed come with the activity
(app/framework/stages.py); ids never change. Permission: `settings`."""
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework import stages as S
from app.framework.activation import get_active_modules
from app.framework.hooks import workspace_activity

router = APIRouter()


class StageIn(BaseModel):
    name: str = Field("", max_length=64)
    name_en: str = Field("", max_length=64)
    hidden: bool = False
    # None: as the activity says.
    customer_sees: bool | None = None


def _labels(record: str) -> tuple[str, str]:
    return S.RECORD_LABELS.get(record, (record, record))


async def _record(db: AsyncSession, record: str, activity_id: str | None) -> dict:
    stages = [s for s in await S.stages_for(db, record, activity_id) if s["shown"]]
    label, label_en = _labels(record)
    return {"record": record, "label": label, "label_en": label_en, "stages": stages,
            "steps": [{"name": s["name"], "name_en": s["name_en"]} for s in S.rail(stages, None)["steps"]]}


@router.get("/stages")
async def list_stages(db: AsyncSession = Depends(get_db), _=Depends(require_perm("settings"))):
    """Every record of a module that is on that moves through stages: its stages as this workspace runs
    them, and `steps`, what a customer reads of them on the site."""
    activity_id, active = await workspace_activity(db), await get_active_modules(db)
    return {"kinds": list(S.KINDS),
            "records": [await _record(db, r, activity_id) for r in S.records_on(active)]}


def _stage(record: str, stage_id: str, activity_id: str | None) -> dict:
    if record not in S.stage_records():
        raise HTTPException(404, "سجل غير معروف")
    stage = S.by_id(S.declared(record, activity_id), stage_id)
    if stage is None or not stage["shown"]:
        raise HTTPException(404, S.UNKNOWN)
    return stage


@router.put("/stages/{record}/{stage_id}")
async def save_stage(record: str, stage_id: str, data: StageIn, db: AsyncSession = Depends(get_db),
                     _=Depends(require_perm("settings"))):
    """Rename a stage, hide it, or choose whether customers see it. A required stage stays visible, and
    customers always see a closed one."""
    activity_id = await workspace_activity(db)
    stage = _stage(record, stage_id, activity_id)
    if data.hidden and stage["required"]:
        raise HTTPException(422, "المرحلة دي أساسية في نشاطك، ماينفعش تتخفى")
    closed = stage["kind"] in S.CLOSED
    if closed and data.customer_sees is False:
        raise HTTPException(422, S.ALWAYS_SEEN)
    row = (await S.overrides(db, record)).get(stage_id)
    if row is None:
        row = S.WorkspaceStage(record=record, stage_id=stage_id)
        db.add(row)
    name, name_en = data.name.strip(), data.name_en.strip()
    row.name = name if name and name != stage["name"] else None
    row.name_en = name_en if name_en and name_en != (stage["name_en"] or "") else None
    row.hidden = data.hidden
    row.customer_sees = None if closed else data.customer_sees
    await db.commit()
    return S.by_id(await S.stages_for(db, record, activity_id), stage_id)


@router.delete("/stages/{record}/{stage_id}", status_code=204)
async def reset_stage(record: str, stage_id: str, db: AsyncSession = Depends(get_db),
                      _=Depends(require_perm("settings"))):
    """Put a stage back as the activity ships it."""
    _stage(record, stage_id, await workspace_activity(db))
    row = (await S.overrides(db, record)).get(stage_id)
    if row is not None:
        await db.delete(row)
        await db.commit()
    return Response(status_code=204)
