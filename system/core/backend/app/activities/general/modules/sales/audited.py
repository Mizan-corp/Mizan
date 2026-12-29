"""What sales records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "sale.create": Action("باع فاتورة", "Made a sale"),
    "sale.create_draft": Action("حفظ مسودة فاتورة", "Saved a draft sale"),
    "sale.update_draft": Action("عدّل مسودة فاتورة", "Changed a draft sale"),
    "sale.confirm_draft": Action("أكّد مسودة فاتورة", "Confirmed a draft sale"),
    "sale.delete": Action("حذف مسودة فاتورة", "Deleted a draft sale"),
    "sale.return": Action("رجّع فاتورة كاملة", "Returned a whole sale"),
    "sale.partial_return": Action("رجّع جزء من فاتورة", "Returned part of a sale"),
    "sale.cancel": Action("لغى فاتورة", "Cancelled a sale"),
    "quotation.create": Action("عمل عرض سعر", "Made a quotation"),
    "quotation.update": Action("عدّل عرض سعر", "Changed a quotation"),
    "quotation.confirm": Action("حوّل عرض سعر لفاتورة", "Turned a quotation into a sale"),
    "quotation.delete": Action("حذف عرض سعر", "Deleted a quotation"),
    "product.inventory_discrepancy": Action("باع أكتر من الرصيد", "Sold more than the stock"),
    "role.discount_limits": Action("غيّر أقصى خصم للأدوار", "Changed the roles' highest discount"),
}
