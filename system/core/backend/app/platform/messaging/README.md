# messaging

What a shop tells its customers about their orders and devices.

- **The words are the module's.** A module ships `messages.py` (`framework/messages.py`): its messages in Arabic
  and English, and `ready`, what is true of a record now. No code here names an order or a ticket. Adding a
  message is a line there.
- **Consent** (`consent.py`, `message_consents`): the customer's own answer to "may we message you about this?",
  asked where they give their phone (the site's checkout, the repair counter). Every answer is a row and none is
  edited: the last one for a phone counts, and the earlier ones say when and how it changed. No answer is
  not a yes.
- **The queue** (`queue.py`, `customer_messages`): a module calls `offer` after a record changes, in the same
  transaction, and `offer` never fails it. The message that fits the record now is queued, once; one that waited
  about where the record was before is `skipped`. A message is never queued for a customer who said no, for a
  number that isn't whole, or when the shop turned that message off (`GET`/`PUT /customer-messages/switches`,
  setting `messages.on`).
- **Nothing personal is kept in the queue:** no name, number or text. They are read from the record when shown.
- **Who sends** (`providers.py`): today a person, with one tap. The screens open WhatsApp with the text written
  and call `POST /customer-messages/opened`; the message is then `sent`, with who and when. That says someone
  opened it, not that it arrived: WhatsApp doesn't tell us.
- **What waits** (`GET /customer-messages/waiting`, the ERP's `/customer-messages`): one list of every message
  waiting for one tap, limited to the records each user may open. Each is checked against its record when read, so
  one that expired, is no longer true, or whose customer has since said no, isn't there. `…/{id}/drop` is "we
  won't send this one". The screen is
  in the menu while an installed module has messages the role may send (`"serves": "messages"`,
  `framework/screens.py`).

To add a provider that sends by itself: a class in `providers.py` that leaves its messages `queued`, a choice in
`provider_of`, and a job that sends after the commit and writes the status, `provider_ref`, `cost` and `currency`
back. It must require a yes (`needs_yes`) and stop at `expires_at`. WhatsApp approves each text beforehand:
register `Message.ar` and `Message.en` by `id` and `version`, one for each way of keeping their [optional parts].
