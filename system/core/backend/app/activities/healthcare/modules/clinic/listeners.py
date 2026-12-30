"""The clinic's own rows follow the bookings, the rooms and the hours they share an id with (bookings.py)."""
from app.activities.healthcare.modules.clinic import bookings

LISTENERS = {
    "scheduling.booking_changed": bookings.booking_changed,
    "scheduling.resource_changed": bookings.room_changed,
    "scheduling.hours_changed": bookings.hours_changed,
}
