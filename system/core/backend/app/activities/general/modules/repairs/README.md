# Repairs

`repairs`: bench repair tickets, for any activity (home activity `general`). A shop needs no website
to use it. Its contract is `manifest.json`; the layout and rules are in docs/MODULE_STANDARD.md.

- **Ticket** (`models.RepairTicket`, table `repair_tickets`): the customer, the device, the fault,
  the activity's own fields (`extra`, record `repair_ticket`) and its stage.
- **Stages and fields** come from the activity: `variants/standard` ships the six-step ladder, the
  electronics activity its own set and device fields. Their engines are `framework/stages.py` and
  `framework/fields.py`.
- **Customer**: a ticket takes only a number somebody can call (`callable_number` in
  `platform/settings/countries/phone.py`): a landline and a number from abroad are fine, letters and a mobile with
  a digit missing aren't. The list and the ticket send the rule, so the screen says so while it is typed. The name
  and number can be put right at any stage, on `repairs:manage`: `/repairs/tickets/{id}/customer` writes both to the
  activity log, and what the customer answered about being messaged moves to the right number.
- **Language**: the screens' words are in the Studio's catalogue; `useStudioWords` makes them follow the ERP's language.
- **API**: `/repairs/tickets`, `/repairs/tickets/{id}` and its `/stage`, `/cancel` and `/history`.
  The paths before the module (`/site/maintenance…`) answer for one release (`router.legacy`).
- **Price** (`prices.py`, table `repair_prices`): one total price per ticket, given on `repairs:price`
  (managers by default). Each price is a row whose amount never changes and the last one counts, so an
  answer is to one exact amount: another amount, or other words for what it covers, is a new row the
  customer hasn't answered. `/repairs/tickets/{id}/price` gives it; `/price-answer` writes down what the
  customer said at the counter or on the phone, with who, when and how; on the tracking page they answer
  themselves, with a one-time token that names the price the page showed. An activity whose stages speak
  of the price (`price_stages`, electronics) moves the ticket with it until the work starts.
- **Intake receipt** (`receipt.py`): `/repairs/tickets/{id}/receipt?lang=`, opened with a print token
  (platform/printing/README.md). It prints the ticket, every visible field that isn't sensitive (never
  the device's password, whoever prints), the shop's own conditions, and the tracking page's address
  with a QR code of it when a visitor can open one. A4 is two copies to cut apart, the customer's and the shop's (a page
  each when the conditions are long); A5 and the rolls are one copy that both sign. The conditions, and a
  sheet of paper (A5, A4) when the shop chose one, are the setting `repairs.receipt`: `/repairs/settings/receipt`, on `settings`. On a roll it prints on the
  shop's one roll, the till's printer setting, through platform/printing/roll.py.
- **Handover receipt**: once the ticket is at a closed stage, the same address, paper and button print this instead of the
  intake receipt, which says the shop has the device. It has the day the device was handed over (the move's own, from the
  history), the customer, the device and its searchable fields (the serial), the fault, what was done and the price as
  last given, unless the customer declined it, or how the ticket ended when it wasn't repaired. It never says the
  price was paid: a shop with this module alone doesn't record that. The shop's conditions stay on it, except when there was
  no repair (returned unrepaired, or its price declined): they usually say what a repair's guarantee covers.
- **Messages** (`messages.py`): `/repairs/tickets/{id}/messages` writes, in Arabic and in English, what
  fits the ticket's stage as the customer sees it. The same texts wait in the shop's queue
  (`platform/messaging`). A person sends them: the screen opens WhatsApp. The
  list offers it after a booking and after a move to a stage marked `notify`. With it comes what the customer
  answered to being messaged (`platform/messaging`): asked while booking, and `PUT .../consent` when they tell the team
  something else later.
- **One main button** on a ticket's page, its next step (`nextStep` in the screens' `ticketView.ts`): no price
  yet, a message waiting, a price the customer hasn't answered, else its next stage. A step this person can't do
  is passed over. `message_waiting` in the ticket's answer is what the queue would show.
- **Tracking code**: `MNT-` and 8 random characters. It is the visitor's key to the ticket
  (docs/studio-maintenance-tracking-design.md D2), so it is never a sequence.
- **The site's tracking page** reads tickets only through `tracking.py`, which the platform finds in
  the neutral registry (`framework/tracking.py`): no platform code imports this module.

The table was `site_maintenance_requests` until v169; a view of that name serves the previous release
until a later migration drops it, so new code never reads it.
