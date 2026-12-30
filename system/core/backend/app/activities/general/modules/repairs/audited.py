"""What repairs record in the audit trail (app/platform/audit/actions.py). Each thing done to a ticket is an action of its
own, never a second use of one here: under another's name it would be read as that (test_audit_service.py)."""
from app.platform.audit.actions import SALES, Action, Detail, Look, Record

KIND = SALES
_UNBILLED = Look("أجهزة صيانة اتسلّمت من غير فاتورة", "repaired devices handed over with no invoice")
_NO_INVOICE = ("تسليم جهاز صيانة من غير فاتورة[ {record}]", "Handed over a repaired device with no invoice[ {record}]")
# The row keeps the customer's name and number as they were: neither is declared, so neither is shown.
_CUSTOMER = Action("تصحيح اسم أو رقم العميل في الصيانة[ {record}]", "Corrected the customer’s name or number on the repair[ {record}]")
RECORDS = {"repair_ticket": Record("repair_tickets", "tracking_code")}
DETAILS = {"branch": Detail("الفرع", "Branch")}
AUDITED = {
    "repair_ticket.correct_customer": _CUSTOMER,
    "repair_ticket.change_branch": Action("تغيير فرع جهاز صيانة[ {record}]", "Changed a repair device’s branch[ {record}]", shows="branch", changes=True),
    "repair_ticket.hand_over_unbilled": Action(*_NO_INVOICE, reason="unbilled_reason", look=_UNBILLED),
    # Rows from before 30 December 2026, when all of it was "update".
    "repair_ticket.update:invoice": Action(*_NO_INVOICE, look=_UNBILLED),
    "repair_ticket.update:customer_name": _CUSTOMER,
    "repair_ticket.update:customer_phone": _CUSTOMER,
    "repair_ticket.update": Action("تعديل تذكرة صيانة[ {record}]", "Changed a repair ticket[ {record}]"),
}
