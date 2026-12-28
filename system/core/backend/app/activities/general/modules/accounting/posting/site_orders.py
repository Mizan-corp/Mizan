"""The entries website orders posted themselves (source 'site_order'), until a completed order became a sale
(M2-20): its invoice posts through posting/sales.py. Nothing posts one any more. Those that stand are the
only record of orders completed before, so they stay until the order is taken back, which reverses them.
"""
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import tenant_of
from app.activities.general.modules.accounting.services.posting import active_source, reverse

SOURCE = "site_order"
EVENT = "complete"


async def on_site_order_reopened(db: AsyncSession, *, order, user_id=None, **_) -> None:
    entry, _source_id = await active_source(db, tenant_of(order), SOURCE, str(order.id), EVENT)
    if entry is not None:
        await reverse(db, entry, user_id=user_id, memo=f"رجوع طلب موقع {order.order_number} بعد التسليم")


async def replace_entry(db: AsyncSession, tenant_id, order_id, user_id=None) -> None:
    """An order whose old entry still stands is completed again (it was taken back while accounting was off):
    its invoice posts the sale, so the old entry is reversed and the order is in the books once."""
    entry, _source_id = await active_source(db, tenant_id, SOURCE, str(order_id), EVENT)
    if entry is not None:
        await reverse(db, entry, user_id=user_id, memo="حلّت محله فاتورة الطلب")
