"""A closed shift whose last sales hadn't reached the server.

A sale made before the closing, without a connection, arrives after it. Its cash was in the drawer when that was
counted and showed as a surplus, so the shift's expected cash and difference are worked out again:
- the ledger gets what changed (`shift.recounted`);
- so does hr, which corrects what was decided about the cashier's pay (hr's services/shortages.py);
- whoever closed or counted the shift and those who supervise shifts are told: what the difference was, what it is, and
  which invoices. Until one reads it, later invoices of the same shift go into the same notice.
A shift nobody counted (uncounted.py) has no difference to correct: only its expected cash changes.
"""
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.pos.models import Shift
from app.activities.general.modules.pos.service import compute_summary
from app.framework.events import notify
from app.platform.audit.service import log as audit_log
from app.platform.notifications.models.notification import Notification
from app.platform.notifications.write import add_notification, people
from app.platform.tenancy.clock import local_date

NOTICE = "shift_alert"
NAMED = 10  # invoices named in a notice; the rest are counted


async def recount(db: AsyncSession, sale) -> None:
    """After `sale` was recorded in its closed shift, whose row the sale has locked (sales/checks.sale_shift)."""
    shift = await db.get(Shift, sale.shift_id)
    expected = (await compute_summary(db, shift.id))["expected_balance"]
    was = Decimal(str(shift.difference or 0))
    shift.expected_balance = expected
    if shift.closing_balance is None:
        return
    shift.difference = shift.closing_balance - expected
    if shift.difference == was:
        return
    await audit_log(db, "shift", "recount", sale.created_by, "", shift.id,
                    {"invoice": sale.invoice_number, "expected_balance": str(expected), "difference": str(shift.difference),
                     "was": str(was)},
                    f"وصلت الفاتورة {sale.invoice_number} بعد إغلاق ورديتها، وعُدّل الفرق", branch_id=shift.warehouse_id)
    await notify("shift.recounted", db, shift=shift, sale=sale, was=was)
    await _tell(db, shift, was, sale.invoice_number)


def _words(difference: Decimal) -> tuple[str, str]:
    if not difference:
        return "مطابق", "none"
    amount = f"{abs(difference):,.2f}"
    return (f"عجز {amount} ج.م", f"{amount} EGP short") if difference < 0 else (f"زيادة {amount} ج.م", f"{amount} EGP over")


async def _tell(db: AsyncSession, shift: Shift, was: Decimal, invoice: str) -> None:
    who = {shift.closed_by, shift.counted_by, shift.deposit_received_by, *await people(db, shift.tenant_id, "supervise", branch=shift.warehouse_id)} - {None}
    unread = {n.user_id: n for n in (await db.execute(select(Notification).where(
        Notification.type == NOTICE, Notification.is_read.is_(False), Notification.user_id.in_(who),
        Notification.data_json["shift_id"].astext == str(shift.id)))).scalars()}
    names = (await db.execute(text("SELECT (SELECT full_name FROM users WHERE id = :u) AS cashier, (SELECT name FROM warehouses WHERE id = :w) AS branch"),
                              {"u": shift.cashier_id, "w": shift.warehouse_id})).one()
    closed = local_date(shift.closed_at)
    now_ar, now_en = _words(shift.difference)
    for user_id in who:
        data = {"shift_id": str(shift.id), "was": str(was), "invoices": []}
        if user_id in unread:
            data = unread[user_id].data_json
            await db.delete(unread[user_id])
        data = {**data, "now": str(shift.difference), "invoices": [*data["invoices"], invoice]}
        was_ar, was_en = _words(Decimal(data["was"]))
        named, more = data["invoices"][:NAMED], len(data["invoices"]) - NAMED
        body_ar = (f"وردية {names.cashier} في {names.branch}، أُغلقت {closed:%d/%m/%Y}: كان الفرق {was_ar}، وأصبح {now_ar}. "
                   f"فواتير بيعت قبل الإغلاق ووصلت بعده: {'، '.join(named)}{f' و{more} غيرها' if more > 0 else ''}.")
        body_en = (f"{names.cashier}’s shift at {names.branch}, closed {closed:%d/%m/%Y}: the difference was {was_en} and is now {now_en}. "
                   f"Sales made before the closing that arrived after it: {', '.join(named)}{f' and {more} more' if more > 0 else ''}.")
        add_notification(db, tenant_id=shift.tenant_id, user_id=user_id, type=NOTICE, severity="warning",
                         title=("تغيّر فرق وردية مغلقة", "A closed shift’s difference changed"), body=(body_ar, body_en),
                         link="/shifts", data=data)
