# Repairs

`repairs`: bench repair tickets, for any activity (home activity `general`). A shop needs no website
to use it. Its contract is `manifest.json`; the layout and rules are in docs/MODULE_STANDARD.md.

- **Ticket** (`models.RepairTicket`, table `repair_tickets`): the customer, the device, the fault,
  the activity's own fields (`extra`, record `repair_ticket`) and its stage.
- **Stages and fields** come from the activity: `variants/standard` ships the six-step ladder, the
  electronics activity its own set and device fields. Their engines are `framework/stages.py` and
  `framework/fields.py`.
- **API**: `/repairs/tickets`, `/repairs/tickets/{id}` and its `/stage`, `/cancel` and `/history`.
  The paths before the module (`/site/maintenance…`) answer for one release (`router.legacy`).
- **Tracking code**: `MNT-` and 8 random characters. It is the visitor's key to the ticket
  (docs/studio-maintenance-tracking-design.md D2), so it is never a sequence.
- **The site's tracking page** reads tickets only through `tracking.py`, which the platform finds in
  the neutral registry (`framework/tracking.py`): no platform code imports this module.

The table was `site_maintenance_requests` until v169; a view of that name serves the previous release
until a later migration drops it, so new code never reads it.
