"""Sales: the events it follows (app/framework/events.py)."""
from app.activities.general.modules.sales.services import orders

LISTENERS = {
    "site_order.completed": orders.on_site_order_completed,
    "site_order.reopened": orders.on_site_order_reopened,
}
