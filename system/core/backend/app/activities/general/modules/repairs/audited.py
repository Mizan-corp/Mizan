"""What repairs record in the audit trail (app/platform/audit/actions.py). Each thing done to a ticket is an action of its
own, never a second use of one here: under another's name it would be read as that (test_audit_service.py)."""
from app.platform.audit.actions import SALES, Action, Detail, Look, Record

KIND = SALES
_UNBILLED = Look("أجهزة صيانة اتسلّمت من غير فاتورة", "repaired devices handed over with no invoice")
_FREE = Look("الصيانة المجانية", "free repairs")
_NO_INVOICE = ("تسليم جهاز صيانة من غير فاتورة[ {record}]", "Handed over a repaired device with no invoice[ {record}]")
# The row keeps the customer's name and number as they were: neither is declared, so neither is shown.
_CUSTOMER = Action("تصحيح اسم أو رقم العميل في الصيانة[ {record}]", "Corrected the customer’s name or number on the repair[ {record}]")


def _private_fields() -> dict[str, tuple[str, str]]:
    """Mizan's own private fields by the name the row keeps; one a shop added is called what the shop called it."""
    from app.framework.variants import all_variants

    return {f["label"]: (f["label"], f.get("label_en") or f["label"]) for v in all_variants().get("repairs", {}).values()
            for f in (v.get("fields") or {}).get("repair_ticket", []) if f.get("sensitive")}


RECORDS = {"repair_ticket": Record("repair_tickets", "tracking_code")}
DETAILS = {
    "branch": Detail("الفرع", "Branch"),
    "warranty_until": Detail("الضمان لحد", "Warranty until"),
    "field": Detail("الخانة", "Field", words=_private_fields),
    "agreed_price": Detail("المتفق عليه", "Agreed price", money=True),
}
AUDITED = {
    "repair_ticket.correct_customer": _CUSTOMER,
    "repair_ticket.change_branch": Action("تغيير فرع جهاز صيانة[ {record}]", "Changed a repair device’s branch[ {record}]", shows="branch", changes=True),
    "repair_ticket.change_warranty": Action("تغيير ضمان جهاز اتصلّح[ {record}]", "Changed a repaired device’s warranty[ {record}]", shows="warranty_until", changes=True),
    "repair_ticket.write_private": Action("كتابة خانة سرّية في تذكرة صيانة[ {record}]", "Wrote a private field on a repair ticket[ {record}]", shows="field"),
    "repair_ticket.open_private": Action("فتح خانة سرّية في تذكرة صيانة[ {record}]", "Opened a private field on a repair ticket[ {record}]", shows="field"),
    "repair_ticket.hand_over_unbilled": Action(*_NO_INVOICE, shows="agreed_price", named=True, reason="unbilled_reason", look=_UNBILLED),
    # Beside its invoice of 0.00, which is a day's routine and says neither that it was free nor why.
    "repair_ticket.free_repair": Action("تسجيل صيانة مجانية[ {record}]", "Recorded a free repair[ {record}]", shows="agreed_price",
                                        named=True, reason="free_reason", look=_FREE),
    # Rows from before 30 December 2026, when all of it was "update".
    "repair_ticket.update:invoice": Action(*_NO_INVOICE, look=_UNBILLED),
    "repair_ticket.update:customer_name": _CUSTOMER,
    "repair_ticket.update:customer_phone": _CUSTOMER,
    "repair_ticket.update": Action("تعديل تذكرة صيانة[ {record}]", "Changed a repair ticket[ {record}]"),
}
