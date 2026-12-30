# Appointments

`scheduling` answers one question: **who or what is free, when, and for how long.** It has no screen, no patient, no bill and
no page for visitors. The module that uses it brings its own words, screens and messages, names `scheduling` in its
`dependencies`, and keeps the booking's id on its own record. This module never imports it back. The modules page never
shows it (`"offered": false`): turning it off would turn that module off too.

Other modules call `service.py`. Every function works in the caller's transaction and commits nothing.

| Call | Gives |
|---|---|
| `free_times` | The times that can be booked, and the stretches that work by turn with the places left |
| `hold` | A free time kept for a visitor while he writes his name. One per visitor; it ends by itself |
| `book` | A booking at a time, by turn on a day, or on a day alone (a walk-in) |
| `move`, `set_status` | The same booking at another time, or at its next step, with who and when in `history` |
| `since` | When a booking came to the step it is in, for "waiting 20 minutes" |
| `day` | A day's bookings, in one query |
| `person`, `save_resource`, `save_service`, `save_hours`, `stop_hours`, `close`, `reopen` | Who can be booked, for what, when, and the time off |
| `forget` | Deletes the bookings of someone who is deleted. Never a way to cancel |

## Rules
- **One person, one time.** The database refuses two bookings that take the same person or place at overlapping times
  (`scheduling_no_double_booking`, in the migration; it needs PostgreSQL's `btree_gist`). The second one gets `JustTaken`: show the
  free times again. There is no check in the code to keep in step with it.
- **A person is one row in the whole workspace.** His branch is on his hours, so two branches can't book him at once. A stretch
  may name the room he is in, and a booking there takes the room too.
- **By turn** a booking has a day and a number, and no time. A number is given once, even after it is cancelled or moved.
- **A stretch that passes midnight** belongs to the day it began, and so do its bookings.
- **`squeeze` and `outside_hours`** are for someone inside who chose to, never for a visitor.
- Time off changes no booking: `close` returns those already in it, for a person to decide about.
- A booking that is over frees its time. A person marked as absent who then arrives is always let in.

Listen in `listeners.py` to act in the same transaction: `scheduling.booking_changed` (`booking`, `before`, and `moved` with what it was),
`scheduling.hours_changed` (`hours`) and `scheduling.resource_changed` (`resource`).

A module that has a record of its own for the same thing gives both one id (`booking_id`, `hours_id`, `resource_id`), so neither needs a link.
