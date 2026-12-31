"""The bill of an order: what it comes to, the paper for the table, and paying it."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.services.record import AlreadyBilled
from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.routes.orders import not_sent, serve
from app.activities.restaurant.modules.restaurant.services import bill, orders
from app.db.base import get_db
from app.dependencies import get_print_user, require_perm
from app.framework.activation import get_active_modules
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.platform.printing.routes import PRINT_ERRORS, PrintRoute

router = APIRouter()
documents = APIRouter(route_class=PrintRoute)


@router.post("/orders/price", response_model=schemas.DueOut, responses={409: {"model": schemas.Refused}})
async def price(data: schemas.PriceIn, db: AsyncSession = Depends(get_db), user: User = Depends(serve)):
    """What an order comes to before it is sent. 409 with `lines` when some can't be."""
    try:
        return await bill.price(db, user, data)
    except orders.NotSent as e:
        return not_sent(e)


@router.put("/orders/{order_id}/discount", response_model=schemas.OrderOut)
async def give(order_id: uuid.UUID, data: schemas.GiveIn, db: AsyncSession = Depends(get_db), user: User = Depends(serve)):
    """A discount on the whole bill, up to the most his role may give (sales/services/discounts.py). Whoever changes it gave it."""
    return await orders.give(db, user, order_id, data.discount)


@router.post("/orders/{order_id}/pay", response_model=schemas.PaidOut, responses={409: {"model": schemas.NotPaid}})
async def pay(order_id: uuid.UUID, data: schemas.PayIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("pos")), _: User = Depends(serve)):
    """The same `request_id` again gets the first sale back (`already_recorded`). 409: with `total` when the order isn't what the
    screen showed, with `lines` when some of `send` can't go, and alone when it has its invoice already. Nothing is recorded."""
    try:
        return await bill.pay(db, user, order_id, data)
    except orders.NotSent as e:
        return not_sent(e)
    except bill.Changed as e:
        said = schemas.NotPaid(detail=f"الطلب اتغيّر، وبقى {e.due.total:,.2f} ج.م. راجعه وادفع تاني.",
                               detail_en=f"The order has changed and is now EGP {e.due.total:,.2f}. Check it and pay again.", total=e.due.total)
    except AlreadyBilled as e:
        said = schemas.NotPaid(detail=e.detail, detail_en=e.en)
    return JSONResponse(said.model_dump(mode="json"), status_code=409)


async def _printer(db: AsyncSession = Depends(get_db), user: User = Depends(get_print_user)) -> User:
    """A paper opens in a tab of its own with a print token, which require_module's sign-in doesn't read."""
    if "restaurant" not in await get_active_modules(db) or not can(user, "restaurant:serve"):
        raise HTTPException(403, PRINT_ERRORS[403])
    return user


@documents.get("/orders/{order_id}/bill", response_class=HTMLResponse)
async def print_bill(order_id: uuid.UUID, lang: Literal["ar", "en"] = "ar", db: AsyncSession = Depends(get_db), user: User = Depends(_printer)):
    return HTMLResponse(await bill.printed(db, user, order_id, lang), headers={"Cache-Control": "private, no-store"})
