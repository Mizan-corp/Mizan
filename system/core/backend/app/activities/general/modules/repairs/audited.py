"""What repairs record in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import SALES, Action, Record

KIND = SALES
RECORDS = {"repair_ticket": Record("repair_tickets", "tracking_code")}
# The row keeps the customer's name and number as they were: neither is declared, so neither is shown.
AUDITED = {"repair_ticket.update": Action("تصحيح اسم أو رقم العميل في الصيانة[ {record}]", "Corrected the customer’s name or number on the repair[ {record}]")}
