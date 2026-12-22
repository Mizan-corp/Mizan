"""A workspace's own opt-in to the Simple Studio (ADR-017 D6).

`PUT /site/simple/opt-in {"enabled": bool}` records the StoreSetting `site.simple_studio`, which
`simple_flag.simple_studio_enabled` reads beside the server setting. Turning it off returns the
workspace to today's Studio unless the server setting names it. Audited as
`site_simple_studio_opt_in`.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant

from . import simple_flag

router = APIRouter(prefix="/site/simple", tags=["Site Simple Studio"])


class OptInIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


@router.put("/opt-in")
async def put_opt_in(data: OptInIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.manage"))):
    from app.platform.audit.service import log
    from app.platform.settings.models import StoreSetting

    tid = current_tenant_id.get()
    if tid is None:
        raise HTTPException(422, "لازم تكون داخل مساحة عمل")
    await db.execute(select(Tenant.id).where(Tenant.id == tid).with_for_update())
    row = await db.scalar(select(StoreSetting).where(StoreSetting.tenant_id == tid, StoreSetting.key == simple_flag.OPT_IN_KEY))
    before = simple_flag.opted_in(row.value if row is not None else None)
    encoded = json.dumps({"enabled": data.enabled})
    if row is None:
        db.add(StoreSetting(tenant_id=tid, key=simple_flag.OPT_IN_KEY, value=encoded))
    else:
        row.value = encoded
    if before != data.enabled:
        await log(db, "site_simple_studio_opt_in", "enable" if data.enabled else "disable", user.id,
                  getattr(user, "full_name", None), changes={"enabled": data.enabled, "previous": before})
    env = await simple_flag.env_enabled(db, tid)
    await db.commit()
    return {"opted_in": data.enabled, "env": env, "enabled": env or data.enabled}
