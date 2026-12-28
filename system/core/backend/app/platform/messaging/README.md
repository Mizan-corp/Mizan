# messaging

What a shop tells its customers about their orders and devices.

- `consent.py`, `message_consents`: the customer's own answer to "may we message you about this?", asked
  where they give their phone (the site's checkout, the repair counter). Every answer is a row and none is
  edited: the last one for a phone counts, and the earlier ones say when and how it changed. No answer is
  not a yes.
