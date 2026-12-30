"""The restaurant: the events it follows (app/framework/events.py)."""
from app.activities.restaurant.modules.restaurant.services import bill

LISTENERS = {"shift.before_closing": bill.still_owed}
