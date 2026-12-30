"""Orders, and the kitchen's side of them."""
import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.services import kitchen, orders
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User

router = APIRouter()
serve = require_perm("restaurant:serve")
cook = require_perm("restaurant:kitchen")


def not_sent(e: orders.NotSent) -> JSONResponse:
    said = schemas.Refused(detail="في أصناف محتاجة تتراجع قبل ما الطلب يتبعت.", lines=e.lines)
    return JSONResponse(said.model_dump(mode="json"), status_code=409)


@router.get("/orders", response_model=schemas.OrdersOut)
async def read_orders(branch_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(serve)):
    return await orders.open_orders(db, user, branch_id)


@router.post("/orders/send", response_model=schemas.OrderOut, responses={409: {"model": schemas.Refused}})
async def send(data: schemas.SendIn, db: AsyncSession = Depends(get_db), user: User = Depends(serve)):
    """409 with `lines` when some can't go: nothing was sent."""
    try:
        return await orders.send(db, user, data)
    except orders.NotSent as e:
        return not_sent(e)


@router.post("/orders/{order_id}/handed-over", response_model=schemas.OrderOut)
async def hand_over(order_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(serve)):
    return await orders.hand_over(db, user, order_id)


@router.put("/orders/{order_id}/call-out", response_model=schemas.OrderOut)
async def call_out(order_id: uuid.UUID, data: schemas.CallOutIn, db: AsyncSession = Depends(get_db), user: User = Depends(serve)):
    return await orders.set_call_out(db, user, order_id, data.call_out)


@router.put("/orders/{order_id}/bill", response_model=schemas.OrderOut)
async def ask_bill(order_id: uuid.UUID, data: schemas.BillIn, db: AsyncSession = Depends(get_db), user: User = Depends(serve)):
    return await orders.ask_bill(db, user, order_id, data.asked)


@router.post("/orders/{order_id}/lines/{line_id}/cancel", response_model=schemas.OrderOut)
async def cancel(order_id: uuid.UUID, line_id: uuid.UUID, data: schemas.CancelIn, db: AsyncSession = Depends(get_db),
                 user: User = Depends(require_perm("restaurant:cancel"))):
    return await orders.cancel(db, user, order_id, line_id, data)


@router.get("/kitchen", response_model=schemas.KitchenOut)
async def read_kitchen(branch_id: uuid.UUID, station_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(cook)):
    return await kitchen.kitchen(db, user, branch_id, station_id)


@router.put("/tickets/{ticket_id}/done", status_code=204)
async def finish(ticket_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(cook)):
    await kitchen.set_done(db, user, ticket_id, True)


@router.delete("/tickets/{ticket_id}/done", status_code=204)
async def call_back(ticket_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(cook)):
    await kitchen.set_done(db, user, ticket_id, False)
