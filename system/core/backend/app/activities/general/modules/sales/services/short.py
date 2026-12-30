"""A sale that waited on a till, and that the stock no longer covers when it arrives.

The last piece sold without a connection may have been sold on another till meanwhile, or not found by a count. The
goods are gone and the money is in the drawer, so the sale is recorded: the stock goes below zero by what is missing (in a
pharmacy, what the batches lack leaves no batch), at the product's cost as it is then. Only a sale proven to have waited
(pos/offline.waited) is let through, and only its quantity: prices, rights, credit and prescriptions are judged as ever.

Each such product is a row under «محتاج مراجعة» that opens its count, and who approves counts there gets one notice."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.services.counting import APPROVE
from app.activities.general.modules.inventory.transfers.messages import who_holds
from app.framework.units import in_units
from app.platform.audit.service import log_many
from app.platform.notifications.write import add_notification, isolated
from app.platform.tenancy.clock import TZ
from app.platform.tenancy.context import bound_tenant_id

NOTICE = "sold_short"
NAMED = 5  # products named in the notice; the rest are counted


async def record(db: AsyncSession, sale, actor, missing: dict[uuid.UUID, Decimal], seller: uuid.UUID, kept_at: datetime) -> None:
    missing = {p: n for p, n in missing.items() if n > 0}
    if not missing:
        return
    ids = {"t": bound_tenant_id(), "p": list(missing), "w": sale.warehouse_id, "u": seller}
    products = {r.id: r for r in (await db.execute(text("SELECT id, name, name_en, unit FROM products WHERE tenant_id = :t AND id = ANY(:p) ORDER BY name"), ids)).all()}
    cashier, branch = (await db.execute(text("SELECT (SELECT full_name FROM users WHERE id = :u), (SELECT name FROM warehouses WHERE id = :w)"), ids)).one()
    sold = (sale.sold_offline_at or kept_at).astimezone(TZ)
    by_another = {"cashier": cashier} if seller != actor.id else {}  # the row has the name of who sent it
    await log_many(db, "sold_short", [("record", p, {
        "product": r.name, "missing": str(missing[p]), "invoice": sale.invoice_number, **by_another, "sold_at": f"{sold:%d/%m/%Y %H:%M}",
    }, f"«{r.name}» اتباع من غير نت، وناقص من المخزون {in_units(missing[p], r.unit)}") for p, r in products.items()],
        actor.id, actor.full_name, branch_id=sale.warehouse_id)
    names = [(f"{in_units(missing[p], r.unit)} من {isolated(r.name)}", f"{missing[p].normalize():f} of {isolated(r.name_en or r.name)}") for p, r in products.items()]
    more = len(names) - NAMED
    said_ar = "، و".join(n for n, _ in names[:NAMED]) + (f"، و{more} غيرهم" if more > 0 else "")
    said_en = ", ".join(n for _, n in names[:NAMED]) + (f" and {more} more" if more > 0 else "")
    there, bosses = await who_holds(db, sale.warehouse_id, None, APPROVE)
    link = f"/inventory/adjustments?count={next(iter(products))}&branch={sale.warehouse_id}" if len(products) == 1 else f"/audit?kind=look&branch={sale.warehouse_id}"
    for user_id in dict.fromkeys([*bosses, *there]):
        add_notification(
            db, tenant_id=sale.tenant_id, user_id=user_id, type=NOTICE, severity="warning",
            title=("فاتورة من غير نت، والمخزون ما كفّاهاش", "An offline sale the stock didn’t cover"),
            body=(f"الفاتورة {sale.invoice_number}، {isolated(cashier)} في {isolated(branch)}، اتباعت {sold:%d/%m} الساعة {sold:%H:%M}. ناقص {said_ar}. عدّ اللي على الرف عشان الرصيد يتظبط.",
                  f"Invoice {sale.invoice_number}, {isolated(cashier)} at {isolated(branch)}, sold {sold:%d/%m} at {sold:%H:%M}. Missing: {said_en}. Count what is on the shelf to put the stock right."),
            link=link, data={"sale_id": str(sale.id), "products": [str(p) for p in products]})
