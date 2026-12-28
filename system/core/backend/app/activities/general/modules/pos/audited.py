"""What the point of sale records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "shift.open": Action("فتح وردية", "Opened a shift"),
    "shift.close": Action("قفل وردية", "Closed a shift"),
    "shift.close_with_manager": Action("قفل وردية بحضور مدير", "Closed a shift with a manager"),
    "shift.transfer": Action("سلّم الدرج لزميل", "Handed the drawer to a colleague"),
    "shift.revenue_delivery": Action("سلّم إيراد للخزنة", "Moved drawer cash to a safe"),
    "shift.drawer_deposit": Action("حط فلوس في الدرج", "Put money in the drawer"),
    "shift.drawer_expense": Action("صرف مصروف من الدرج", "Paid an expense from the drawer"),
    "shift.drawer_withdrawal": Action("سحب من الدرج", "Took money out of the drawer"),
    "shift.cancel_drawer_tx": Action("لغى حركة درج", "Cancelled a drawer movement"),
}
