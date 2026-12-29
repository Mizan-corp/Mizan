"""What the shop's money records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import CANCELLED, MONEY, Action, Detail, Record

KIND = MONEY
RECORDS = {
    "expense": Record("expenses", "description", saved=("description",)),
    "expense_vendor": Record("expense_vendors", saved=("name",)),
    "expense_category": Record("financial_categories", saved=("name",)),
    "safe": Record("safes", saved=("safe",)),
    "wallet": Record("payment_wallets", saved=("wallet",)),
}
DETAILS = {
    "amount": Detail("المبلغ", "Amount", money=True),
    "tax_amount": Detail("ضريبة القيمة المضافة", "VAT", money=True),
    "balance": Detail("الرصيد", "Balance", money=True),
    "description": Detail("البيان", "Description"),
    "name": Detail("الاسم", "Name"),
    "date": Detail("التاريخ", "Date"),
    "safe": Detail("الخزنة", "Safe"),
    "wallet": Detail("المحفظة", "Wallet"),
    "doc_number": Detail("رقم الإيصال", "Receipt number"),
    "month": Detail("الشهر", "Month"),
    "phone": Detail("التليفون", "Phone", private=True),
    "address": Detail("العنوان", "Address", private=True),
}
AUDITED = {
    "expense.create": Action("تسجيل مصروف[ «{record}»]", "Entered an expense[ “{record}”]", shows="amount"),
    "expense.update": Action("تعديل مصروف[ «{record}»]", "Changed an expense[ “{record}”]", shows="amount", changes=True),
    "expense.approve": Action("اعتماد مصروف[ «{record}»]", "Approved an expense[ “{record}”]", shows="amount"),
    "expense.reject": Action("رفض مصروف[ «{record}»]", "Rejected an expense[ “{record}”]", shows="amount", reason="note"),
    "expense.cancel": Action("إلغاء مصروف[ «{record}»]", "Cancelled an expense[ “{record}”]", shows="amount", reason="note", look=CANCELLED),
    "expense.delete": Action("حذف مصروف[ «{record}»]", "Deleted an expense[ “{record}”]", shows="amount"),
    "expense_vendor.create": Action("إضافة جهة مصروفات[ «{record}»]", "Added a payee[ “{record}”]"),
    "expense_vendor.update": Action("تعديل جهة مصروفات[ «{record}»]", "Changed a payee[ “{record}”]", changes=True),
    "expense_category.create": Action("إضافة تصنيف مصروفات[ «{record}»]", "Added an expense category[ “{record}”]"),
    "expense_category.update": Action("تعديل تصنيف مصروفات[ «{record}»]", "Changed an expense category[ “{record}”]", changes=True),
    "expense_category.delete": Action("حذف تصنيف مصروفات[ «{record}»]", "Removed an expense category[ “{record}”]"),
    "safe.create": Action("إضافة خزنة[ «{record}»]", "Added a safe[ “{record}”]"),
    "safe.update": Action("تعديل خزنة[ «{record}»]", "Changed a safe[ “{record}”]", changes=True),
    "safe.stop": Action("إيقاف خزنة[ «{record}»]", "Stopped a safe[ “{record}”]"),
    "safe.activate": Action("تشغيل خزنة[ «{record}»]", "Turned a safe back on[ “{record}”]"),
    "safe.deposit": Action("إيداع في[ «{record}»| خزنة]", "Put money into [“{record}”|a safe]", shows="amount", reason="note"),
    "safe.withdraw": Action("سحب من[ «{record}»| خزنة]", "Took money out of [“{record}”|a safe]", shows="amount", reason="note"),
    "safe.transfer": Action("تحويل من المحفظة[ «{wallet}»] للخزنة[ «{record}»]", "Moved money from the wallet[ “{wallet}”] to the safe[ “{record}”]",
                            shows="amount", reason="note"),
    "wallet.create": Action("إضافة محفظة[ «{record}»]", "Added a wallet[ “{record}”]"),
    "wallet.update": Action("تعديل محفظة[ «{record}»]", "Changed a wallet[ “{record}”]", changes=True),
    "wallet.stop": Action("إيقاف محفظة[ «{record}»]", "Stopped a wallet[ “{record}”]"),
    "wallet.activate": Action("تشغيل محفظة[ «{record}»]", "Turned a wallet back on[ “{record}”]"),
    "wallet.reset": Action("تصفير رصيد محفظة[ «{record}»]", "Set a wallet’s balance to zero[ “{record}”]", shows="balance"),
    "accounting_period.close": Action("قفل شهر[ {month}]", "Closed the month[ {month}]"),
    "accounting_period.reopen": Action("إعادة فتح شهر[ {month}]", "Reopened the month[ {month}]", reason="reason"),
}
