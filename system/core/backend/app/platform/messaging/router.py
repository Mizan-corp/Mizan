"""Messaging: the messages a shop sends its customers about their orders and devices."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_current_user, require_perm
from app.framework.messages import Messages, source_of, sources
from app.platform.auth.models.user import User
from app.platform.messaging import queue
from app.platform.messaging.models import CustomerMessage
from app.platform.messaging.schemas import OpenedIn, SwitchesOut, SwitchIn, WaitingCount, WaitingOut
from app.platform.permissions.access import can
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/customer-messages", tags=["Customer messages"])

NOT_FOUND = "الرسالة غير موجودة"
FORBIDDEN = "ليس لديك صلاحية"


async def _allowed(db: AsyncSession, user: User) -> list[Messages]:
    """The records this user may message customers about; refused when there are none."""
    allowed = [s for s in await sources(db) if can(user, s.permission)]
    if not allowed:
        raise HTTPException(status_code=403, detail=FORBIDDEN)
    return allowed


@router.get("/waiting", response_model=WaitingOut)
async def waiting(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """The messages ready for someone of the team to send, about the records they may open."""
    return {"items": await queue.waiting(db, await _allowed(db, user), user)}


@router.get("/waiting/count", response_model=WaitingCount)
async def waiting_count(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """How many `GET /waiting` lists, for the menu."""
    return {"n": len(await queue.waiting(db, await _allowed(db, user), user))}


@router.post("/waiting/{message_id}/drop")
async def drop(message_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """This one won't be sent."""
    row = await db.scalar(select(CustomerMessage).where(
        CustomerMessage.tenant_id == bound_tenant_id(), CustomerMessage.id == message_id))
    source = row and next((s for s in await _allowed(db, user) if s.record == row.record), None)
    if not source or not await queue.open_to(db, source, user, [row.record_id]):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    await queue.drop(db, row, user)
    await db.commit()
    return {"ok": True}


@router.post("/opened")
async def opened(data: OpenedIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Someone opened WhatsApp with this message written, so it no longer waits. Whoever may send the
    record's messages: the permission is the owning module's (framework/messages.py)."""
    source = await source_of(db, data.record)
    if source is None or not can(user, source.permission):
        raise HTTPException(status_code=403, detail=FORBIDDEN)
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
                 user: User = Depends(require_perm("settings"))):
    if not await queue.switch(db, message_id, data.on, user):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    await db.commit()
    return {"items": await queue.switches(db)}
