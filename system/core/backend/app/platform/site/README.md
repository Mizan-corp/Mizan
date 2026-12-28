# Site

`site`: a platform module of the `general` activity (active). Its contract is
`manifest.json`; the layout and rules are in docs/MODULE_STANDARD.md.

## When a visitor leaves something

A website order, a contact message and a service request each tell the shop (`arrivals.py`), in the
visitor's own transaction and inside a savepoint, so a fault there never loses the order:

- **A notification** to each person who handles it, in Arabic and English: whoever holds `site.orders`,
  `site.messages` or `helpdesk:view`, and the workspace's owner. Never a shared one.
- **A count on the ERP's menu** (`GET /site/waiting`): orders nobody took on and messages nobody read on
  the Website entry, new requests on Help Desk's.

The order's details in the ERP offer the WhatsApp message to its customer, written («طلبك وصلنا…»). A
person sends it; Mizan sends none by itself.
