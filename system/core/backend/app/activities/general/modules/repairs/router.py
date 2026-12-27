"""Repairs: API routes. Routes parse the request, check permissions and call service.py."""
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import service
from app.activities.general.modules.repairs.schemas import (
    CancelIn,
    HistoryOut,
    StageMoveIn,
    TicketDetailOut,
    TicketIn,
    TicketListOut,
    TicketWriteOut,
)
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.activation import require_module
from app.platform.auth.models.user import User

VIEW, MANAGE = "repairs:view", "repairs:manage"

tickets = APIRouter()


@tickets.get("", response_model=TicketListOut)
async def list_tickets(stage: Annotated[str | None, Query(max_length=32)] = None,
                       search: Annotated[str | None, Query(max_length=128)] = None,
                       page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=200)] = 50,
                       db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(VIEW, MANAGE))):
    return await service.list_tickets(db, user, stage=stage, search=search, page=page, page_size=page_size)


@tickets.post("", response_model=TicketWriteOut)
async def create_ticket(data: TicketIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(MANAGE))):
    return await service.create_ticket(db, data, user)


@tickets.get("/{ticket_id}", response_model=TicketDetailOut)
async def get_ticket(ticket_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_perm(VIEW, MANAGE))):
    return await service.ticket_detail(db, ticket_id, user)


@tickets.post("/{ticket_id}/stage", response_model=TicketWriteOut)
async def move_ticket(ticket_id: uuid.UUID, data: StageMoveIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm(MANAGE))):
    return await service.move_ticket(db, ticket_id, data, user)


@tickets.post("/{ticket_id}/cancel", response_model=TicketWriteOut)
async def cancel_ticket(ticket_id: uuid.UUID, data: CancelIn | None = None, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_perm(MANAGE))):
    return await service.cancel_ticket(db, ticket_id, data, user)


@tickets.get("/{ticket_id}/history", response_model=HistoryOut)
async def ticket_history(ticket_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_perm(VIEW, MANAGE))):
    """The ticket's moves between stages, newest first: who, when, and both notes."""
    return await service.ticket_history(db, ticket_id, user)


router = APIRouter(tags=["Repairs"], dependencies=[Depends(require_module("repairs"))])
router.include_router(tickets, prefix="/repairs/tickets")
# The paths before the module: a tab opened before the release still calls them. They go with the
# compatibility view (README.md).
router.include_router(tickets, prefix="/site/maintenance", deprecated=True, include_in_schema=False)
