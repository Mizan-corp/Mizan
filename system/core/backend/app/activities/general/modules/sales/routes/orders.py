"""Website orders completed with no invoice: which they are, and what the shop does about each."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.schemas import OrderInvoice, OrderWithoutInvoice
from app.activities.general.modules.sales.services import orders
from app.db.base import get_db
from app.dependencies import require_open_period, require_perm
from app.platform.auth.models.user import User

router = APIRouter(prefix="/sales/orders-without-invoice", tags=["sales"], dependencies=[Depends(require_perm("site.orders"))])
_seller = require_perm("sales")


@router.get("", response_model=list[OrderWithoutInvoice])
async def orders_without_invoice(db: AsyncSession = Depends(get_db), _user: User = Depends(_seller)):
    return await orders.without_invoice(db)


@router.post("/{order_id}", response_model=OrderInvoice)
async def make_order_invoice(order_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(_seller),
                             _open=Depends(require_open_period)):
    from app.platform.billing.services.invoice_notice import after_sale

    sale = await orders.make_invoice(db, order_id, user.id)
    made = OrderInvoice(id=sale.id, invoice_number=sale.invoice_number)
    await after_sale(db, user.tenant_id)
    return made


@router.post("/{order_id}/by-hand", response_model=OrderWithoutInvoice)
async def order_recorded_by_hand(order_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(_seller)):
    return await orders.recorded_by_hand(db, order_id, user.id, yes=True)


@router.delete("/{order_id}/by-hand", response_model=OrderWithoutInvoice)
async def order_not_recorded_by_hand(order_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(_seller)):
    return await orders.recorded_by_hand(db, order_id, user.id, yes=False)
