"""API router for Kitchen Display System (KDS) module with full PostgreSQL persistence."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException

from app.framework.activation import require_module
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.activities.restaurant.modules.kitchen_display.models import KitchenTicket

router = APIRouter(
    prefix="/modules/restaurant",
    tags=["Kitchen Display Module"],
    dependencies=[Depends(require_module("restaurant"))],
)


class UpdateTicketStatusRequest(BaseModel):
    status: Literal["pending", "cooking", "ready", "served"]


@router.get("/kitchen-orders")
async def get_kitchen_orders(
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_perm("kitchen_display:orders", "restaurant:serve")),
):
    """Retrieve active kitchen orders from PostgreSQL."""
    stmt = select(KitchenTicket).where(KitchenTicket.status.in_(["pending", "cooking", "ready"])).order_by(KitchenTicket.created_at)
    res = await db.execute(stmt)
    tickets = res.scalars().all()
    out = []
    for t in tickets:
        try:
            items = json.loads(t.items_json)
        except Exception:
            items = []
        out.append({
            "id": t.id,
            "order_number": t.order_number,
            "table": t.table_name,
            "waiter": t.waiter,
            "status": t.status,
            "elapsed_minutes": max(0, int((datetime.now(UTC) - t.created_at).total_seconds() // 60)),
            "items": items,
        })
    return out


@router.post("/kitchen-orders/{ticket_id}/status")
async def update_kitchen_ticket_status(
    ticket_id: str,
    data: UpdateTicketStatusRequest,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_perm("kitchen_display:orders")),
):
    """Update kitchen ticket status (e.g. mark ready / served)."""
    stmt = select(KitchenTicket).where(KitchenTicket.id == ticket_id)
    res = await db.execute(stmt)
    ticket = res.scalar_one_or_none()
    if not ticket:
        raise HTTPException(status_code=404, detail="تذكرة مطبخ غير موجودة")

    ticket.status = data.status
    await db.commit()
    await db.refresh(ticket)
    return {"detail": "تم تحديث حالة التذكرة بنجاح", "id": ticket.id, "status": ticket.status}
