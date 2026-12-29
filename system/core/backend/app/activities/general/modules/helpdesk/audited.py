"""What the helpdesk records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import SALES, Action, Record

KIND = SALES
RECORDS = {"helpdesk_offering": Record("helpdesk_offerings")}
AUDITED = {
    "helpdesk_offering.create": Action("إضافة خدمة[ «{record}»]", "Added a service[ “{record}”]"),
    "helpdesk_offering.update": Action("تعديل خدمة[ «{record}»]", "Changed a service[ “{record}”]"),
    "helpdesk_offering.archive": Action("إيقاف خدمة[ «{record}»]", "Stopped a service[ “{record}”]"),
    "helpdesk_offering.restore": Action("رجوع خدمة[ «{record}»]", "Brought a service back[ “{record}”]"),
}
