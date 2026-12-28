"""Messaging: the messages a shop sends its customers about their orders and devices."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_current_user, require_perm
from app.framework.messages import source_of
from app.platform.auth.models.user import User
from app.platform.messaging import queue
from app.platform.messaging.schemas import OpenedIn, SwitchesOut, SwitchIn
from app.platform.permissions.access import can

router = APIRouter(prefix="/customer-messages", tags=["Customer messages"])

NOT_FOUND = "الرسالة غير موجودة"


@router.post("/opened")
async def opened(data: OpenedIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Someone opened WhatsApp with this message written, so it no longer waits. Whoever may send the
    record's messages: the permission is the owning module's (framework/messages.py)."""
    source = await source_of(db, data.record)
    if source is None or not can(user, source.permission):
        raise HTTPException(status_code=403, detail="ليس لديك صلاحية")
    if not await queue.opened(db, source, data.record_id, data.message, data.lang, user):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    await db.commit()
    return {"ok": True}


@router.get("/switches", response_model=SwitchesOut)
async def switches(db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("settings"))):
    """The messages the shop can have made ready for it, and which are on."""
    return {"items": await queue.switches(db)}


@router.put("/switches/{message_id}", response_model=SwitchesOut)
async def switch(message_id: str, data: SwitchIn, db: AsyncSession = Depends(get_db),
                 _: User = Depends(require_perm("settings"))):
    if not await queue.switch(db, message_id, data.on):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    await db.commit()
    return {"items": await queue.switches(db)}
