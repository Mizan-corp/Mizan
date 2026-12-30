"""Transfers between branches: sent, on the way, received (rules in transfers/service.py)."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import StockTransfer
from app.activities.general.modules.inventory.schemas.transfer import (
    BranchOut, DecideIn, ReceiveIn, SendIn, StockIn, StockOut, TakeBackIn, TransferOut, TransferPage, WhereOut,
)
from app.activities.general.modules.inventory.transfers import overview, printing, service
from app.activities.general.modules.inventory.transfers.service import DECIDE, RECEIVE, SEND, STOCK
from app.db.base import get_db
from app.dependencies import get_print_user, require_open_period, require_perm
from app.framework import idempotency
from app.platform.auth.models.user import User
from app.platform.permissions.branches import must_read, must_work_in
from app.platform.printing.roll import roll_width
from app.platform.printing.routes import PrintRoute, allow, get_paper_size, guard, not_found
from app.platform.printing.sheet import shop_on_paper

router = APIRouter(prefix="/inventory/transfers", tags=["transfers"])
documents = APIRouter(prefix="/inventory/transfers/print", tags=["transfers"], route_class=PrintRoute)
sees, sends = require_perm(*RECEIVE, STOCK, DECIDE), require_perm(SEND, STOCK)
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


@router.post("/stock", response_model=list[StockOut])
async def get_stock(data: StockIn, db: AsyncSession = Depends(get_db), user: User = Depends(sends)):
    """What the branch can send of these products."""
    await service.place(db, data.warehouse_id)
    await must_work_in(db, user, data.warehouse_id)
    return await overview.sendable(db, data.warehouse_id, data.product_ids)


@router.get("/where/{product_id}", response_model=WhereOut)
async def where_is(product_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(sees)):
    return await overview.where_is(db, product_id, user)


@router.get("/{transfer_id}", response_model=TransferOut)
async def get_transfer(transfer_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(sees)):
    found = await service.find(db, transfer_id)
    await must_read(db, user, found.from_warehouse_id, found.to_warehouse_id, missing=service.NOT_FOUND)
    return await overview.one(db, found, user)


@router.post("", response_model=TransferOut, status_code=201)
async def send(data: SendIn, db: AsyncSession = Depends(get_db), user: User = Depends(sends), key: str | None = Key):
    return await _once(db, "transfers.send", key, data, user, lambda: service.send(db, data, user))


@router.post("/{transfer_id}/receive", response_model=TransferOut)
async def receive(transfer_id: uuid.UUID, data: ReceiveIn, db: AsyncSession = Depends(get_db),
                  user: User = Depends(require_perm(*RECEIVE, STOCK)), key: str | None = Key):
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


@documents.get("/{transfer_id}", response_class=HTMLResponse)
async def print_note(transfer_id: uuid.UUID, lang: Literal["ar", "en"] = "ar", paper: Literal["A4", "80mm"] | None = None,
                     db: AsyncSession = Depends(get_db), user: User = Depends(get_print_user)):
    """The note that goes with the goods, on the paper the shop's documents have (Settings), or `paper`."""
    allow(user, (*RECEIVE, STOCK, DECIDE))
    found = await db.get(StockTransfer, transfer_id)
    if found is None:
        raise not_found("التحويل")
    await guard(db, user, [found.from_warehouse_id, found.to_warehouse_id], "التحويل")
    width = None if (paper or await get_paper_size(db)).upper() == "A4" else await roll_width(db)
    page = printing.note(await shop_on_paper(db, lang, black=width is not None), await overview.one(db, found, user), width)
    return HTMLResponse(page, headers={"Cache-Control": "private, no-store"})
