"""What the settings record in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "settings.change": Action("غيّر إعدادات", "Changed settings"),
}
