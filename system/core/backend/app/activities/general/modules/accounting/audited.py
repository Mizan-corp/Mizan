"""What accounting records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "acc_entry.post": Action("رحّل قيد", "Posted a journal entry"),
    "acc_entry.reverse": Action("عكس قيد", "Reversed a journal entry"),
}
