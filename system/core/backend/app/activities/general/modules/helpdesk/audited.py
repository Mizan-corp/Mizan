"""What the helpdesk records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "helpdesk_offering.create": Action("أضاف خدمة", "Added a service"),
    "helpdesk_offering.update": Action("عدّل خدمة", "Changed a service"),
    "helpdesk_offering.archive": Action("أوقف خدمة", "Stopped a service"),
    "helpdesk_offering.restore": Action("رجّع خدمة", "Brought a service back"),
}
