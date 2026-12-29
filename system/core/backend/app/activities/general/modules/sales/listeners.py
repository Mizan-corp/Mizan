"""Sales: the events it follows (app/framework/events.py)."""
from app.activities.general.modules.sales.services import orders, sales

LISTENERS = {
    "site_order.completing": orders.on_site_order_completing,
    "site_order.completed": orders.on_site_order_completed,
    "site_order.reopened": orders.on_site_order_reopened,
    "product.cost_found": sales.on_cost_found,
}
