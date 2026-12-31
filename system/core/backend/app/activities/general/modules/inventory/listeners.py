"""Inventory: the events it listens to (app/framework/events.py)."""
from app.activities.general.modules.inventory.services import cost_rounding

LISTENERS = {
    "accounting.opening": cost_rounding.on_books_opening,
}
