"""A closed shift whose last sales hadn't reached the server.

A sale made before the closing, without a connection, arrives after it. Its cash was in the drawer when that was
counted and showed as a surplus, so the shift's expected cash and difference are worked out again:
- the ledger gets what changed (`shift.recounted`);
- so does the cashier's pay, where the closing had put the difference there (with a manager, or a hand-over),
  in the month of the closing. A surplus the closing left on the shift, as sales were on the way (`pay_to_settle` above
  zero), is used up first. A month whose payroll is approved or paid isn't touched: the amount stays on the shift,
  `pay_to_settle` below zero, for the manager to settle with the cashier;
- whoever closed or counted the shift and those who supervise shifts are told: what the difference was, what it is, and
  which invoices. Until one reads it, later invoices of the same shift go into the same notice.
A shift nobody counted (uncounted.py) has no difference to correct: only its expected cash changes.
"""
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.pos.models import Shift
from app.activities.general.modules.pos.service import _find_employee_by_user_id, _record_payroll_variance, compute_summary
from app.framework.events import notify
from app.platform.audit.service import log as audit_log
from app.platform.notifications.models.notification import Notification
from app.platform.notifications.write import add_notification, people
from app.platform.tenancy.clock import local_date
from app.platform.tenancy.context import bound_tenant_id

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
    await _correct_pay(db, shift, shift.difference - was, sale)
    await audit_log(db, "shift", "recount", sale.created_by, "", shift.id,
                    {"invoice": sale.invoice_number, "expected_balance": str(expected), "difference": str(shift.difference),
                     "was": str(was), "pay_to_settle": str(shift.pay_to_settle)},
                    f"وصلت الفاتورة {sale.invoice_number} بعد إغلاق ورديتها، وعُدّل الفرق", branch_id=shift.warehouse_id)
    await notify("shift.recounted", db, shift=shift, sale=sale, was=was)
    await _tell(db, shift, was, sale.invoice_number)


async def _correct_pay(db: AsyncSession, shift: Shift, change: Decimal, sale) -> None:
    handed_over = await db.scalar(text(
        "SELECT 1 FROM archived_documents WHERE tenant_id = :t AND doc_type = 'shift_handover' AND ref_id = :i LIMIT 1"),
        {"t": bound_tenant_id(), "i": shift.id})
    if not (shift.deposit_received_by or handed_over) or await _find_employee_by_user_id(db, shift.cashier_id) is None:
        return
    day = local_date(shift.closed_at)
    # Shared, as HR's own records take it: the month can't be approved meanwhile.
    month = await db.scalar(text("SELECT status FROM hr_payroll_periods WHERE tenant_id = :t AND month = :m FOR SHARE"),
                            {"t": bound_tenant_id(), "m": f"{day:%Y-%m}"})
    left = max(shift.pay_to_settle, Decimal(0))  # a surplus that was never on the pay
    if month in ("approved", "paid"):
        shift.pay_to_settle += change
        return
    if left:
        shift.pay_to_settle = max(left + change, Decimal(0))
        change = min(left + change, Decimal(0))
    if change:
        await _record_payroll_variance(db, shift.id, change, sale.created_by, on=day,
                                       why=f"، تعديل لوصول الفاتورة {sale.invoice_number} بعد الإغلاق")


def _words(difference: Decimal) -> tuple[str, str]:
    if not difference:
        return "مطابق", "none"
    amount = f"{abs(difference):,.2f}"
    return (f"عجز {amount} ج.م", f"{amount} EGP short") if difference < 0 else (f"زيادة {amount} ج.م", f"{amount} EGP over")


async def _tell(db: AsyncSession, shift: Shift, was: Decimal, invoice: str) -> None:
    who = {shift.closed_by, shift.counted_by, shift.deposit_received_by, *await people(db, shift.tenant_id, "supervise")} - {None}
    unread = {n.user_id: n for n in (await db.execute(select(Notification).where(
        Notification.type == NOTICE, Notification.is_read.is_(False), Notification.user_id.in_(who),
        Notification.data_json["shift_id"].astext == str(shift.id)))).scalars()}
    names = (await db.execute(text("SELECT (SELECT full_name FROM users WHERE id = :u) AS cashier, (SELECT name FROM warehouses WHERE id = :w) AS branch"),
                              {"u": shift.cashier_id, "w": shift.warehouse_id})).one()
    closed, owes = local_date(shift.closed_at), -shift.pay_to_settle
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
        if owes < 0:
            body_ar += f" والزيادة الباقية لم تُسجَّل على مرتب الكاشير: {-owes:,.2f} ج.م."
            body_en += f" What is still over isn’t on the cashier’s pay: {-owes:,.2f} EGP."
        elif owes:
            body_ar += f" راتب {closed:%m/%Y} اعتُمد أو صُرف فلم يتغيّر، وعلى الكاشير {owes:,.2f} ج.م للتسوية."
            body_en += f" The pay of {closed:%m/%Y} is approved or paid and didn’t change: the cashier has {owes:,.2f} EGP to settle."
        add_notification(db, tenant_id=shift.tenant_id, user_id=user_id, type=NOTICE, severity="warning",
                         title=("تغيّر فرق وردية مغلقة", "A closed shift’s difference changed"), body=(body_ar, body_en),
                         link="/shifts", data=data)
