"""Transfers between branches: sent, on the way, received (rules in transfers/service.py)."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.schemas.transfer import BranchOut, DecideIn, ReceiveIn, SendIn, TakeBackIn, TransferOut, TransferPage
from app.activities.general.modules.inventory.transfers import overview, service
from app.activities.general.modules.inventory.transfers.service import DECIDE, RECEIVE, SEND
from app.core.exceptions import ForbiddenError, NotFoundError
from app.db.base import get_db
from app.dependencies import require_open_period, require_perm
from app.framework import idempotency
from app.platform.auth.models.user import User
from app.platform.permissions.access import can

router = APIRouter(prefix="/inventory/transfers", tags=["transfers"])
sees, sends = require_perm(SEND, RECEIVE, DECIDE), require_perm(SEND)
Key = Header(None, alias="Idempotency-Key")


async def _once(db: AsyncSession, scope: str, header: str | None, data, user: User, work) -> dict:
    """The same attempt sent twice gets the first one's answer, before the transfer's version is looked at."""
    key = idempotency.key_of(header, data.client_id)
    replay = await idempotency.claim(db, scope, key, data.model_dump(mode="json"), user.id)
    if replay is not None:
        return replay
    answer = TransferOut.model_validate(await overview.one(db, await work(), user)).model_dump(mode="json")
    await idempotency.remember(db, scope, key, answer)
    await db.commit()
    return answer


@router.get("", response_model=TransferPage)
async def list_transfers(state: Literal["open", "past"] | None = None, warehouse_id: uuid.UUID | None = None,
                         page: int = Query(1, ge=1, le=100000), page_size: int = Query(50, ge=1, le=200),
                         db: AsyncSession = Depends(get_db), user: User = Depends(sees)):
    return await overview.page(db, user, state=state, warehouse_id=warehouse_id, number=page, size=page_size)


@router.get("/branches", response_model=list[BranchOut])
async def list_branches(db: AsyncSession = Depends(get_db), user: User = Depends(sees)):
    return await overview.branches(db, user)


@router.get("/{transfer_id}", response_model=TransferOut)
async def get_transfer(transfer_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(sees)):
    found = await service.find(db, transfer_id)
    if not overview.may_see(found, await overview.reach(db, user)):
        raise NotFoundError("التحويل ده مش موجود")
    return await overview.one(db, found, user)


@router.post("", response_model=TransferOut, status_code=201)
async def send(data: SendIn, db: AsyncSession = Depends(get_db), user: User = Depends(sends), key: str | None = Key):
    if data.arrived and not can(user, RECEIVE):
        raise ForbiddenError("استلام البضاعة محتاج صلاحية الاستلام")
    return await _once(db, "transfers.send", key, data, user, lambda: service.send(db, data, user))


@router.post("/{transfer_id}/receive", response_model=TransferOut)
async def receive(transfer_id: uuid.UUID, data: ReceiveIn, db: AsyncSession = Depends(get_db),
                  user: User = Depends(require_perm(RECEIVE)), key: str | None = Key):
    """409 when it changed since he opened it, or when he must say whether a count had these goods."""
    return await _once(db, f"transfers.receive:{transfer_id}", key, data, user, lambda: service.receive(db, transfer_id, data, user))


@router.post("/{transfer_id}/take-back", response_model=TransferOut)
async def take_back(transfer_id: uuid.UUID, data: TakeBackIn, db: AsyncSession = Depends(get_db), user: User = Depends(sends),
                    key: str | None = Key):
    """Cancels a transfer, or what hasn't arrived of it."""
    return await _once(db, f"transfers.back:{transfer_id}", key, data, user, lambda: service.take_back(db, transfer_id, data, user))


@router.post("/{transfer_id}/decide", response_model=TransferOut)
async def decide(transfer_id: uuid.UUID, data: DecideIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(DECIDE)),
                 _=Depends(require_open_period), key: str | None = Key):
    return await _once(db, f"transfers.decide:{transfer_id}", key, data, user, lambda: service.decide(db, transfer_id, data, user))
