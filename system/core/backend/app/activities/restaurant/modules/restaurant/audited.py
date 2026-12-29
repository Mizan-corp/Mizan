"""What the restaurant records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "restaurant_dish.create": Action("أضاف صنف للمنيو", "Added a dish to the menu"),
    "restaurant_dish.delete": Action("شال صنف من المنيو", "Took a dish off the menu"),
}
