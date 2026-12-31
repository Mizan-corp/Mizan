"""What the restaurant records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "restaurant_dish.create": Action("أضاف صنف للمنيو", "Added a dish to the menu"),
    "restaurant_dish.delete": Action("شال صنف من المنيو", "Took a dish off the menu"),
    "restaurant_order.print_bill": Action("طبع حساب طلب", "Printed an order's bill"),
    "restaurant_order.discount": Action("عمل خصم على حساب طلب", "Gave a discount on an order's bill"),
    "restaurant_order.discount_off": Action("شال خصم من حساب طلب", "Took a discount off an order's bill"),
    "restaurant_order.cancel_line": Action("لغى صنف من طلب", "Cancelled a dish on an order"),
}
