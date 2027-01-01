"""Inventory: what other modules may ask it (app/framework/questions.py)."""
from app.activities.general.modules.inventory.services import service_items

ANSWERS = {"services.items": service_items.items_of}
