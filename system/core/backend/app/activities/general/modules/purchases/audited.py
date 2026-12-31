"""What purchases and suppliers record in the audit trail (app/platform/audit/actions.py)."""
from app.framework.sheets import COSTS
from app.platform.audit.actions import CANCELLED, MONEY, STOCK, Action, Detail, Record

KIND = STOCK
_BUYERS = ("purchases", COSTS)  # who sees what goods cost
RECORDS = {
    "purchase": Record("purchase_orders", "po_number", saved=("po_number",)),
    "supplier": Record("suppliers", saved=("supplier", "name")),
    "supplier_transactions": Record("suppliers", by="party_id"),
}
DETAILS = {
    "amount": Detail("المبلغ", "Amount", money=True),
    "total": Detail("الإجمالي", "Total", money=True, needs=_BUYERS),
    "amount_paid": Detail("المدفوع", "Paid", money=True, needs=_BUYERS),
    "balance": Detail("اللي علينا", "What we owe", money=True),
    "receipt": Detail("إذن الاستلام", "Receipt"),
    "supplier_id": Detail("المورد", "Supplier"),
    "supplier": Detail("المورد", "Supplier"),
    "warehouse_id": Detail("الفرع", "Branch"),
    "costs": Detail("سعر التكلفة", "Cost price", money=True, lines="cost_price", needs=(COSTS,)),
    "name": Detail("الاسم", "Name"),
    "phone": Detail("التليفون", "Phone", private=True),
    "email": Detail("الإيميل", "Email", private=True),
    "address": Detail("العنوان", "Address", private=True),
    "tax_id": Detail("الرقم الضريبي", "Tax number", private=True),
    "notes": Detail("الملاحظات", "Notes", private=True),
}
AUDITED = {
    "purchase.create": Action("أمر شراء جديد[ {record}]", "New purchase order[ {record}]", shows="total", routine=True),
    "purchase.update": Action("تعديل أمر الشراء[ {record}]", "Changed the purchase order[ {record}]", shows="total", changes=True),
    "purchase.receive": Action("استلام مشتريات[ {record}]", "Received purchase[ {record}]", shows="total"),
    "purchase.prices": Action("سعر بضاعة أمر الشراء[ {record}] اتكتب بعد استلامها", "Priced the goods of the purchase order[ {record}] after they arrived", shows="total"),
    "purchase.close": Action("قفل أمر الشراء[ {record}] من غير الباقي", "Closed the purchase order[ {record}] without the rest", reason="reason"),
    "purchase.cancel": Action("إلغاء أمر الشراء[ {record}]", "Cancelled the purchase order[ {record}]", reason="reason", look=CANCELLED),
    "purchase.delete": Action("حذف مسودة أمر الشراء[ {record}]", "Deleted the draft purchase order[ {record}]"),
    "purchase.delete_invoice": Action("مسح صورة فاتورة المورد من أمر الشراء[ {record}]", "Deleted the supplier's invoice from the purchase order[ {record}]"),
    "purchase.supplier": Action("اختيار المورد[ «{supplier}»] لأمر الشراء[ {record}]", "Chose the supplier[ “{supplier}”] of the purchase order[ {record}]", shows="amount"),
    "supplier.create": Action("إضافة مورد[: {record}]", "Added a supplier[: {record}]", routine=True),
    "supplier.update": Action("تعديل بيانات مورد[: {record}]", "Changed a supplier[: {record}]", changes=True),
    "supplier.stop": Action("إيقاف مورد[: {record}]", "Stopped a supplier[: {record}]"),
    "supplier.activate": Action("تشغيل مورد[: {record}]", "Turned a supplier back on[: {record}]"),
    "supplier.payment": Action("دفع للمورد[ {record}]", "Paid the supplier[ {record}]", shows="amount", reason="note", kind=MONEY),
    "supplier.charge": Action("تسجيل مبلغ علينا للمورد[ {record}]", "Added an amount owed to the supplier[ {record}]", shows="amount", reason="note", kind=MONEY),
    "supplier.owe": Action("تسجيل مبلغ علينا[ لـ«{record}»]", "Added an amount owed[ to {record}]", shows="amount", reason="note", kind=MONEY),
    "supplier.opening": Action("رصيد أول المدة للمورد[ {record}]", "Opening balance of the supplier[ {record}]", shows="amount", kind=MONEY),
    "supplier_transactions.undo_opening": Action("إلغاء رصيد أول المدة للمورد[ {record}]", "Undid the opening balance of the supplier[ {record}]", shows="amount", kind=MONEY),
}
