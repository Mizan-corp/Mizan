"""What the guides record in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import SETTINGS, Action, Record

KIND = SETTINGS
RECORDS = {"guide": Record("guides", "title", saved=("title",))}
AUDITED = {
    "guide.publish": Action("نشر دليل على الموقع[ «{record}»]", "Published a guide on the website[ “{record}”]"),
    "guide.unpublish": Action("إزالة دليل من الموقع[ «{record}»]", "Took a guide off the website[ “{record}”]"),
    "guide.delete": Action("حذف دليل[ «{record}»]", "Deleted a guide[ “{record}”]"),
}
