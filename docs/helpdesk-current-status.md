# Help Desk: current status

What the module does today:

- **Services**: a catalogue of offerings, each priced from an amount, at one price or after a look, switched on by the `service_catalog`
  setting; create, edit, archive and restore, each in the audit log. The site may show it. One with a price is
  also what the till, a repair's price and its invoice sell, by the name and price here (the module's README).
- **Website enquiries**: a visitor's request for a service (`helpdesk_enquiries`). Whoever holds
  `helpdesk:view` reads them; `helpdesk:manage` records that one was contacted or closed.

Permissions: `helpdesk:view` and `helpdesk:manage`. An activity's variant changes the words only.

**Removed with the activity prototypes (ADR-023):** the list of field-service work orders and property
tickets, completing them, property requests, the execution worksheet, and turning an enquiry into a
property request. They worked only on records of `field_service` and `real_estate`. The columns that
linked an enquiry to its work (`work_source`, `work_id`, `work_reference`) stay for the repairs module.
