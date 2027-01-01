"""The bill of an order: what it comes to, the paper for the table, and paying it."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.services.record import AlreadyBilled
from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.routes.orders import not_sent, serve
from app.activities.restaurant.modules.restaurant.services import bill, orders, split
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
        return _changed(e)
    except AlreadyBilled as e:
        return JSONResponse(schemas.NotPaid(detail=e.detail, detail_en=e.en).model_dump(mode="json"), status_code=409)


@router.post("/orders/{order_id}/shares", response_model=schemas.OrderOut, responses={409: {"model": schemas.NotPaid}})
async def take_share(order_id: uuid.UUID, data: schemas.ShareIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("pos")), _: User = Depends(serve)):
    """One person's share of the bill, before the last one's, which is `pay`. The same `request_id` again gets the order as it is."""
    try:
        return await split.take(db, user, order_id, data)
    except bill.Changed as e:
        return _changed(e)


@router.post("/orders/{order_id}/shares/{share_id}/back", response_model=schemas.OrderOut)
async def undo_share(order_id: uuid.UUID, share_id: uuid.UUID, data: schemas.ShareBackIn, db: AsyncSession = Depends(get_db), user: User = Depends(serve)):
    """A share goes back the way it was paid. Whoever took it, while his shift is open, or someone who may return a sale."""
    return await split.undo(db, user, order_id, share_id, data)


@router.post("/orders/{order_id}/over", response_model=schemas.OrderOut, responses={409: {"model": schemas.NotPaid}})
async def give_over(order_id: uuid.UUID, data: schemas.OverIn, db: AsyncSession = Depends(get_db), user: User = Depends(serve)):
    """What they paid over the bill, since dishes were cancelled, goes back. The same people may as for a share."""
    try:
        return await split.give_over(db, user, order_id, data)
    except bill.Changed as e:
        return _changed(e)


def _changed(e: bill.Changed) -> JSONResponse:
    """The bill or what was paid of it isn't what the screen showed. Nothing is recorded."""
    left = e.due.total - e.paid
    ar, en = (f"الباقي على الطلب بقى {left:,.2f} ج.م", f"What is left on the order is now EGP {left:,.2f}") if e.paid and left >= 0 else (
        f"اتدفع أكتر من الحساب بـ {-left:,.2f} ج.م", f"They have paid EGP {-left:,.2f} more than the bill") if e.paid else (
        f"الطلب اتغيّر، وبقى {e.due.total:,.2f} ج.م", f"The order has changed and is now EGP {e.due.total:,.2f}")
    said = schemas.NotPaid(detail=f"{ar}. راجعه وادفع تاني." if left >= 0 else f"{ar}. راجعه الأول.", detail_en=f"{en}. Check it and pay again." if left >= 0 else f"{en}. Check it first.",
                           total=e.due.total, paid=e.paid)
    return JSONResponse(said.model_dump(mode="json"), status_code=409)


async def _printer(db: AsyncSession = Depends(get_db), user: User = Depends(get_print_user)) -> User:
    """A paper opens in a tab of its own with a print token, which require_module's sign-in doesn't read."""
    if "restaurant" not in await get_active_modules(db) or not can(user, "restaurant:serve"):
        raise HTTPException(403, PRINT_ERRORS[403])
    return user


@documents.get("/orders/{order_id}/bill", response_class=HTMLResponse)
async def print_bill(order_id: uuid.UUID, lang: Literal["ar", "en"] = "ar", db: AsyncSession = Depends(get_db), user: User = Depends(_printer)):
    return HTMLResponse(await bill.printed(db, user, order_id, lang), headers={"Cache-Control": "private, no-store"})


@documents.get("/orders/{order_id}/shares/{share_id}/receipt", response_class=HTMLResponse)
async def print_share(order_id: uuid.UUID, share_id: uuid.UUID, lang: Literal["ar", "en"] = "ar", db: AsyncSession = Depends(get_db), user: User = Depends(_printer)):
    return HTMLResponse(await bill.share_receipt(db, user, order_id, share_id, lang), headers={"Cache-Control": "private, no-store"})
