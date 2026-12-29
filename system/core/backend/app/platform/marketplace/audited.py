"""What the apps screen records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "module.install": Action("أضاف جزء للنظام", "Added a part of the system"),
    "module.uninstall": Action("شال جزء من النظام", "Removed a part of the system"),
}
