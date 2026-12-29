"""What importing from a file records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import SETTINGS, STOCK, Action, Detail

KIND = SETTINGS
DETAILS = {
    "file": Detail("الملف", "File"),
    "created": Detail("اتضاف", "Added"),
    "updated": Detail("اتعدّل", "Changed"),
    "skipped": Detail("اتساب", "Skipped"),
    "errors": Detail("فيه غلط", "Wrong"),
}
AUDITED = {
    "import.products": Action("استيراد أصناف من ملف", "Imported products from a file", shows="created", kind=STOCK),
    "import.undo": Action("التراجع عن استيراد ملف", "Undid an import"),
    "import.*": Action("استيراد بيانات من ملف", "Imported a file", shows="created"),
}
