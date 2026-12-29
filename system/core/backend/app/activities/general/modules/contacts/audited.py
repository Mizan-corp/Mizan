"""What contacts records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "customer.create": Action("أضاف عميل", "Added a customer"),
    "customer.update": Action("عدّل بيانات عميل", "Changed a customer"),
    "customer.stop": Action("أوقف عميل", "Stopped a customer"),
    "customer.activate": Action("شغّل عميل", "Turned a customer back on"),
    "customer.delete": Action("حذف عميل", "Deleted a customer"),
    "customer_payment.create": Action("حصّل من عميل", "Took a payment from a customer"),
    "customer_payment.never_taken": Action("سجّل إن تحصيل من عميل ما اتاخدش", "Recorded that a customer's payment was never taken"),
    "customer_payment.reverse": Action("لغى دفعة عميل", "Cancelled a customer's payment"),
    "customer_adjustment.create": Action("عدّل رصيد عميل", "Changed a customer's balance"),
    "customer_adjustments.undo_opening": Action("لغى رصيد أول المدة لعميل", "Undid a customer's opening balance"),
}
