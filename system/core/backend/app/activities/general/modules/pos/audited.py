"""What shifts and their drawers record in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import CANCELLED, MONEY, SHORT, UNSAID, Action, Detail, Record

KIND = MONEY
_SHORT = "CAST(d ->> 'difference' AS numeric) < 0"
_EXACT = "CAST(d ->> 'difference' AS numeric) = 0"
RECORDS = {"shift": Record("shifts", "id", page="/shifts", open_ar="افتح الورديات", open_en="Open shifts", needs=("shifts",))}
DETAILS = {
    "initial_amount": Detail("في الدرج أول الوردية", "In the drawer at the start", money=True),
    "expected_balance": Detail("المفروض في الدرج", "Should be in the drawer", money=True),
    "closing_balance": Detail("اللي اتعد", "Counted", money=True),
    "difference": Detail("الفرق", "Difference", gap=True),
    "not_on_pay": Detail("مش على مرتبه لسه", "Not on his pay yet", gap=True),
    "was": Detail("الفرق قبلها", "Difference before", gap=True),
    "next_day_drawer": Detail("اتساب في الدرج", "Left in the drawer", money=True),
    "deposit_amount": Detail("اتسلّم من الدرج", "Taken from the drawer", money=True),
    "rest": Detail("الباقي", "The rest", money=True),
    "rest_to": Detail("الباقي راح فين", "Where the rest went"),
    **dict.fromkeys(("rest_unsaid", "short_rest_unsaid"), Detail("الباقي، وما اتقالش راح فين", "The rest, and nobody said where it went", money=True)),
    "approved_by": Detail("بحضور", "With"),
    "amount": Detail("المبلغ", "Amount", money=True),
    "safe": Detail("الخزنة", "Safe"),
    "invoice": Detail("الفاتورة", "Invoice"),
    "kept_total": Detail("إجماليها، زي ما الجهاز قال", "Its total, as the device says", money=True),
    "kept_cash": Detail("الكاش منها، زي ما الجهاز قال", "Cash in it, as the device says", money=True),
    "kept_lines": Detail("الأصناف", "Products"),
    "refused": Detail("ما اتسجّلتش ليه", "Why it wasn’t recorded"),
    "kept_by": Detail("باعها", "Sold by"),
    "sold_at": Detail("وقت البيع", "Sold at"),
}
AUDITED = {
    "shift.open": Action("فتح وردية", "Opened a shift", shows="initial_amount", routine=True),
    "shift.open_for": Action("فتح وردية باسم [{cashier}|كاشير]، ودخوله موقوف", "Opened a shift for [{cashier}|a cashier], whose access is stopped", shows="initial_amount"),
    "shift.open_sent": Action("إرسال وردية [{cashier}|كاشير موقوف] اللي اتفتحت من غير نت", "Sent the shift [{cashier}|a stopped cashier] opened offline", shows="initial_amount"),
    "shift.close:rest_unsaid": Action("قفل الوردية، وما اتقالش باقي الدرج راح فين", "Closed the shift without saying where the rest went", shows="rest_unsaid", reason="note", look=UNSAID),
    "shift.close": Action("قفل الوردية", "Closed the shift", shows="difference", reason="note", look=SHORT, when=_SHORT, routine=_EXACT),
    "shift.close_with_manager": Action("قفل الوردية بحضور[ {approved_by}| مدير]", "Closed the shift with [{approved_by}|a manager]", shows="difference", look=SHORT, when=_SHORT, routine=_EXACT),
    "shift.count": Action("عدّ درج وردية اتقفلت من غير عدّ", "Counted a shift closed without a count", shows="difference", look=SHORT, when=_SHORT),
    "shift.recount": Action("[الفاتورة {invoice}|فاتورة] وصلت بعد قفل ورديتها", "[Invoice {invoice}|A sale] arrived after its shift closed", shows=("was", "difference"), look=SHORT, when=_SHORT),
    "shift.transfer": Action("تسليم الدرج[ لـ {to}| لزميل]", "Handed the drawer to [{to}|a colleague]", shows="amount", look=SHORT, when=_SHORT, routine=_EXACT),
    "shift.revenue_delivery": Action("تسليم إيراد للخزنة[ «{safe}»]", "Moved drawer cash to the safe[ “{safe}”]", shows="amount"),
    "shift.drawer_deposit": Action("إيداع في الدرج", "Put money in the drawer", shows="amount", reason="note"),
    "shift.drawer_expense": Action("مصروف من الدرج", "An expense from the drawer", shows="amount", reason="note"),
    "shift.drawer_withdrawal": Action("سحب من الدرج", "Took money out of the drawer", shows="amount", reason="note"),
    "shift.kept_sale_deleted": Action("حذف فاتورة ما اتسجّلتش من على الجهاز", "Deleted an unrecorded sale from the device", shows="kept_total", reason="note", look=CANCELLED),
    "shift.kept_sale_to_cart": Action("فاتورة ما اتسجّلتش ورجعت للسلة", "Put an unrecorded sale back in the cart", shows="kept_total"),
    "shift.cancel_drawer_tx": Action("إلغاء حركة درج", "Cancelled a drawer movement", shows="amount", look=CANCELLED),
}
