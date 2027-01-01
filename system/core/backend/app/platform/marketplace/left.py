"""What the modules that are off left behind, for «بياناتك»: deleted only when the shop says so, after a copy is taken."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import canonical_module
from app.core.exceptions import Refusal
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework import composition, shape
from app.framework.activation import get_active_modules
from app.framework.hooks import workspace_activity
from app.framework.loader import manifest_index
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bound_tenant_id
from app.platform.tenancy.models import Tenant

router = APIRouter(prefix="/left")
DELETE_WORDS = ("delete", "مسح")  # what is typed, on an English or an Arabic screen


class Records(BaseModel):
    name: str
    name_en: str
    many: int


class Said(BaseModel):
    ar: str
    en: str


class Left(BaseModel):
    id: uuid.UUID
    module: str
    name: str
    name_en: str
    deleted: bool  # with a copy to download; else it is still there
    records: list[Records] = []  # what deleting it deletes, by kind
    not_in_the_copy: Said | None = None  # its files, deleted too, when it has any


class Deleting(BaseModel):
    confirm: str = ""


async def _left(db: AsyncSession) -> list[Left]:
    """Only what can be deleted: what a general module recorded always stays, and nobody is asked about it."""
    active, activity = await get_active_modules(db), await workspace_activity(db)
    rows = (await db.execute(select(composition.ModuleRetention.id, composition.ModuleRetention.module_id, composition.ModuleRetention.mode,
                                    composition.ModuleRetention.export.is_not(None).label("copy"))
                             .where(composition.ModuleRetention.tenant_id == bound_tenant_id(), composition.ModuleRetention.mode.in_(("kept", "deleted")))
                             .order_by(composition.ModuleRetention.removed_at.desc()))).all()
    out = []
    for r in rows:
        module = canonical_module(r.module_id)
        if module not in manifest_index() or composition.keeps_data(module):
            continue
        if r.copy if r.mode == "deleted" else module not in active and await composition.has_left(db, module):
            name = shape.called(module, activity)
            kinds = {} if r.mode == "deleted" else await shape.records(db, module, bound_tenant_id())
            files = None if r.mode == "deleted" else await shape.not_in_the_copy(db, module, bound_tenant_id())
            out.append(Left(id=r.id, module=module, name=name[0], name_en=name[1], deleted=r.mode == "deleted",
                            records=[Records(name=said[0], name_en=said[1], many=many) for key, many in kinds.items() if (said := shape.kind_named(key))],
                            not_in_the_copy=Said(ar=files[0], en=files[1]) if files else None))
    return out


@router.get("", response_model=list[Left])
async def what_is_left(db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("settings"))):
    return await _left(db)


@router.get("/{left_id}/copy", response_class=Response)
async def copy_of_it(left_id: uuid.UUID, db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("settings"))):
    """The copy taken before it was deleted (gzip JSON)."""
    kept = composition.ModuleRetention
    row = (await db.execute(select(kept.module_id, kept.export).where(kept.tenant_id == bound_tenant_id(), kept.id == left_id))).first()
    if row is None or row.export is None:
        raise Refusal(404, "مفيش نسخة", "There is no copy")
    return Response(content=row.export, media_type="application/gzip",
                    headers={"Content-Disposition": f'attachment; filename="{canonical_module(row.module_id)}-data.json.gz"'})


@router.post("/{module_id}/delete", response_model=list[Left])
async def delete_it(module_id: str, sent: Deleting, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("settings"))):
    if sent.confirm.strip().lower() not in DELETE_WORDS:
        raise Refusal(422, "اكتب «مسح» للتأكيد", "Type “delete” to confirm", field="confirm")
    module = canonical_module(module_id)
    if module not in {left.module for left in await _left(db) if not left.deleted}:
        raise Refusal(404, "مفيش بيانات تتمسح", "There is nothing to delete")
    tenant = (await db.execute(select(Tenant).where(Tenant.id == user.tenant_id).with_for_update())).scalar_one()
    await composition.delete_left(db, tenant, module, user.id)
    await db.commit()
    return await _left(db)
