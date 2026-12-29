"""What purchases records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "purchase.create": Action("عمل أمر شراء", "Made a purchase order"),
    "purchase.update": Action("عدّل أمر شراء", "Changed a purchase order"),
    "purchase.receive": Action("استلم بضاعة", "Received goods"),
    "purchase.supplier": Action("حط مورد على أمر شراء", "Put a supplier on a purchase order"),
    "purchase.close": Action("قفل أمر شراء من غير الباقي", "Closed a purchase order without the rest"),
    "purchase.cancel": Action("لغى أمر شراء", "Cancelled a purchase order"),
    "purchase.delete": Action("حذف مسودة أمر شراء", "Deleted a draft purchase order"),
    "supplier.create": Action("أضاف مورد", "Added a supplier"),
    "supplier.update": Action("عدّل بيانات مورد", "Changed a supplier"),
    "supplier.stop": Action("أوقف مورد", "Stopped a supplier"),
    "supplier.activate": Action("شغّل مورد", "Turned a supplier back on"),
    "supplier.payment": Action("دفع لمورد", "Paid a supplier"),
    "supplier.charge": Action("سجّل مبلغ علينا لمورد", "Added an amount owed to a supplier"),
    "supplier.opening": Action("سجّل رصيد أول المدة لمورد", "Entered a supplier's opening balance"),
    "supplier_transactions.undo_opening": Action("لغى رصيد أول المدة لمورد", "Undid a supplier's opening balance"),
}
