"""What customers and their accounts record in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import CANCELLED, MONEY, SALES, Action, Detail, Record

KIND = SALES
_ACCOUNT = Record("customers", by="customer_id")
RECORDS = {
    "customer": Record("customers", saved=("customer", "name")),
    "customer_payment": _ACCOUNT,
    "customer_adjustment": _ACCOUNT,
    "customer_adjustments": Record("customers", by="party_id"),
}
DETAILS = {
    "amount": Detail("المبلغ", "Amount", money=True),
    "credit_limit": Detail("حد الآجل", "Credit limit", money=True),
    "balance_before": Detail("الرصيد قبلها", "Balance before", money=True),
    "balance_after": Detail("الرصيد بعدها", "Balance after", money=True),
    "name": Detail("الاسم", "Name"),
    "phone": Detail("التليفون", "Phone", private=True),
    "email": Detail("الإيميل", "Email", private=True),
    "address": Detail("العنوان", "Address", private=True),
    "tax_id": Detail("الرقم الضريبي", "Tax number", private=True),
    "notes": Detail("الملاحظات", "Notes", private=True),
}
AUDITED = {
    "customer.create": Action("إضافة عميل[: {record}]", "Added a customer[: {record}]", routine=True),
    "customer.update": Action("تعديل بيانات عميل[: {record}]", "Changed a customer[: {record}]", changes=True),
    "customer.stop": Action("إيقاف عميل[: {record}]", "Stopped a customer[: {record}]"),
    "customer.activate": Action("تشغيل عميل[: {record}]", "Turned a customer back on[: {record}]"),
    "customer.delete": Action("حذف عميل[: {record}]", "Deleted a customer[: {record}]"),
    "customer_payment.create": Action("تحصيل من[ {record}| عميل]", "Took a payment from [{record}|a customer]", shows="amount", kind=MONEY, routine=True),
    "customer_payment.reverse": Action("إلغاء تحصيل من[ {record}| عميل]", "Cancelled a payment from [{record}|a customer]", shows="amount",
                                       reason="reason", look=CANCELLED, kind=MONEY),
    "customer_payment.never_taken": Action("إلغاء تحصيل ما اتاخدش من[ {record}| عميل]", "Cancelled a payment never taken from [{record}|a customer]",
                                           shows="amount", reason="reason", look=CANCELLED, kind=MONEY),
    "customer_adjustment.create": Action("تعديل رصيد[ {record}| عميل]", "Changed [{record}’s|a customer’s] balance",
                                         shows=("balance_before", "balance_after"), kind=MONEY),
    "customer_adjustments.undo_opening": Action("إلغاء رصيد أول المدة[ لـ {record}| لعميل]", "Undid [{record}’s|a customer’s] opening balance",
                                                shows="amount", kind=MONEY),
}
