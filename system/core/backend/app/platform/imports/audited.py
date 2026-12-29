"""What the file imports records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "import.products": Action("استورد أصناف من ملف", "Imported products from a file"),
    "import.undo": Action("رجع في استيراد ملف", "Undid an import"),
    "import.*": Action("استورد بيانات من ملف", "Imported a file"),
}
