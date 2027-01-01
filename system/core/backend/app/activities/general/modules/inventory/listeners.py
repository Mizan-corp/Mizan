"""Inventory: the events it listens to (app/framework/events.py)."""
from app.activities.general.modules.inventory.services import cost_rounding, service_items

LISTENERS = {
    "accounting.opening": cost_rounding.on_books_opening,
    "service.saved": service_items.on_service_saved,
}
