# Repairs

`repairs`: bench repair tickets, for any activity (home activity `general`). A shop needs no website
to use it. Its contract is `manifest.json`; the layout and rules are in docs/MODULE_STANDARD.md.

- **Ticket** (`models.RepairTicket`, table `repair_tickets`): the customer, the device, the fault,
  the activity's own fields (`extra`, record `repair_ticket`) and its stage.
- **Stages and fields** come from the activity: `variants/standard` ships the six-step ladder, what came
  with the device and its password; the electronics activity its own set and device fields. Their engines are `framework/stages.py` and
  `framework/fields.py`.
- **Private values** (`private.py`): the device's password, and any «سرّية» field the shop added. Every answer says only that one is
  kept, whoever asks; `/repairs/tickets/{id}/private/{field}` gives that one, and each opening is a line in the activity log that names
  the field and never what was in it. While the ticket is open, `PUT` on the same address types or changes it, with a line too. Who may: the `privacy` permission, or what the field says in `opens_with` (the password:
  `repairs:manage`, whoever works on the ticket). It is on no paper, message, file, search or page of the customer's. The password is
  wiped when the ticket closes (`kept_until`), a ticket moved back included, and the form says so where it is typed.
- **Customer**: a ticket takes only a number somebody can call (`callable_number` in
  `platform/settings/countries/phone.py`): a landline and a number from abroad are fine, letters and a mobile with
  a digit missing aren't. The list and the ticket send the rule, so the screen says so while it is typed. The name
  and number can be put right at any stage, on `repairs:manage`: `/repairs/tickets/{id}/customer` writes both to the
  activity log, and what the customer answered about being messaged moves to the right number.
- **Branch** (`branch.py`, `repair_tickets.warehouse_id`): where the device is: the branch that took it in, or the one it was sent
  to since (`/repairs/tickets/{id}/branch`, on `repairs:manage`, until the ticket is over; the activity log and the ticket's
  history keep from where, to where, who and when). A ticket is booked in a branch its person works in and may be sent to any that is open. Every branch's desk
  sees and works on every ticket; `GET /repairs/tickets?branch=` lists one branch's. A shop may keep each branch to its own instead («كل فرع يشوف تذاكره بس», `own_branch_only`,
  off until it is turned on): then every address of a ticket, the home's counts, the messages that wait and who is told of a
  customer's answer follow the common rule (`platform/permissions/branches.py`), in `branch.seen_by`. A ticket no branch is known for stays
  everybody's, and the whole number of another branch's ticket, typed in the search, says which branch has the device and nothing more. A shop that works in one branch is neither
  asked nor shown it, though its tickets keep it. None: nobody was sure, as with an old ticket whose parts left two
  branches. The branch of its parts and invoice is their own, and doesn't move with the device.
- **Language**: the screens' words are in the Studio's catalogue; `useStudioWords` makes them follow the ERP's language.
- **API**: `/repairs/tickets`, `/repairs/tickets/{id}` and its `/stage`, `/cancel` and `/history`.
  The paths before the module (`/site/maintenance…`) answer for one release (`router.legacy`).
- **Price** (`prices.py`, table `repair_prices`): one total price per ticket, given on `repairs:price`
  (managers by default). Each price is a row whose amount never changes and the last one counts, so an
  answer is to one exact amount: another amount, or other words for what it covers, is a new row the
  customer hasn't answered. `/repairs/tickets/{id}/price` gives it; `/price-answer` writes down what the
  customer said at the counter or on the phone, with who, when and how; on the tracking page they answer
  themselves, with a one-time token that names the price the page showed. An activity whose stages speak
  of the price (`price_stages`, electronics) moves the ticket with it until the work starts. A price is for
  the repair or, when nothing is repaired, for the inspection alone (`purpose`): that one moves no ticket,
  and the message, the tracking page, the invoice and the handover receipt call it an inspection.
  A repair priced after an inspection the customer agreed to must say whether that inspection comes off it
  or is paid on top (`inspection`; refused without it): the price is the total either way, and
  `inspection_amount` keeps how much of it is the inspection, which is its own line on the invoice.
  A repair's price may be given from one of the shop's services (`/repairs/tickets/services`, which helpdesk answers):
  `offering_id` names it and `offering_price` keeps its own price then. The invoice sells its labour as that service.
- **Parts** (`parts.py`, table `repair_parts`): goods put on a ticket leave stock at once, also when the product isn't
  counted yet, and come back when taken off; a row taken off stays, with who and when. All of a ticket's parts come from
  one branch. A part's price may go down, by whoever may give discounts, and never up. The movement names the ticket
  (`repair_ticket`, inventory's `services/ahead.py`), so the books count the goods as the shop's until they are billed.
  `/repairs/tickets/{id}/parts/search` is how a technician finds one: name, code, price and what the branch has left,
  never the cost, on `repairs:manage` alone, as the products' own list asks for a sales or stock permission.
- **Invoice** (`bill.py`): one sale through sales' `record_sale`, for exactly the price the customer approved. What the
  parts leave of it is labour, one line of a service the module makes itself (`repairs.labour_product`, or
  `repairs.inspection_product` for an inspection), which neither the till nor the site offers. It can hand the device over in the same request. Billed, the parts and the price stay as they
  are until the invoice is returned in full; a ticket with parts on it doesn't close unbilled,
  and one whose price the customer agreed to asks first (`409 not_billed`, then `unbilled_reason`), as does a repaired one with
  no agreed price and no invoice (`409 not_priced`); returned unrepaired, its stage says why. The ticket and the
  activity log keep why, who and when (the log the agreed price too), and `GET /repairs/tickets?unbilled=true` lists them until they are billed. Making it needs
  `repairs:bill` besides `repairs:manage` (managers by default), so a technician puts parts on and takes no money. A repair for nothing says
  why, needs `repairs:price`, has a row of its own in the activity log, and its zero invoice isn't counted as a sale nor in the
  plan's limit. The page's «القطع
  والفاتورة» card (`BillCard.tsx`) does all of this, and isn't there when the feature is off. `/repairs/tickets/{id}/invoice/print`
  is the invoice on the paper the intake receipt prints on, for whoever works on tickets.
- **Money before the invoice** (`deposits.py`): taken, put right and given back on `repairs:manage` with `repairs:bill`
  (`/repairs/tickets/{id}/deposits`, `…/{payment}/correct`, `…/give-back`). Sales holds it (`services/held.py`): it is in the
  drawer of the branch where it is taken at once, wherever the device is, nobody's income, and the ticket's invoice takes it off
  by itself, in any branch. First use: an inspection's money, which so needs no invoice before the repair is priced. Never more
  than the price, once there is one they haven't declined. A device isn't handed over with money held and no invoice, and a ticket
  isn't cancelled until someone says what becomes of it (`409 money_held`, then `held`: `back` or `later`); an inspection that was
  done is billed instead (`inspection_only`), which makes it the ticket's price again with the customer's yes. What an invoice
  leaves of it is given back, put on the customer's account (`rest`), or stays on the ticket. Whoever took it may give it back
  alone until something was done for it: a part, the repair's stage or, for an inspection, its own. The word is «مقدم», never the
  one that has a meaning in law, and the intake receipt says what was paid.
  The ready message and the tracking page tell the customer what they paid and what is left, until there is an invoice.
- **Paid before the shop had Mizan** (`…/deposits/before`, `held.write_before`): what a customer left at the old way of working is
  written with the day he paid it, by the manager or `finance`, and stands under «محتاج مراجعة». It comes off the invoice like
  the rest, before the rest, and is in no drawer, account, shift or cash report; the screen says that his old balance may have it
  already. Given back, it is real money out: whoever gives it says of where (`before_from`), and is refused with nothing said.
  Written wrong, it is put right or taken off (`…/before/{payment}/correct`), never turned into money taken here.
- **What it needs.** Tickets need only `core`. Parts and invoice are the feature `repairs.parts_invoice` (ADR-024), which
  needs `inventory` and `sales`: on wherever a shop has both, and there is nothing to see of it in a shop that has only repairs.
  It is new and starts on; `why_on` in the manifest says why. Off, no part is put on a ticket, one without parts gets no
  invoice (404 `feature_off`), and nobody is asked about an invoice at handover. Parts already on a ticket stay on it, and
  are billed or taken off as before; once the shop has no sales they can only come off.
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
  last given, unless the customer declined it, or how the ticket ended when it wasn't repaired and what the inspection
  cost, if the shop charged for one. Once there is an invoice the amount is what it charged. It never says the
  price was paid: a shop with this module alone doesn't record that. The shop's conditions stay on it, except when there was
  no repair (returned unrepaired, or its price declined): they usually say what a repair's guarantee covers.
- **Warranty** (`warranty.py`, `repair_tickets.warranty_days` and `warranty_until`): the shop's own promise on a repair, in days,
  written when the device is handed over (`warranty_days` on `/stage` and on `/invoice` with a `stage`): null gives none, and left
  out it is the shop's usual length, the setting `repairs.warranty_days`. That setting starts empty: then nobody is asked, though a
  ticket's page still lets one be written. What counts is the last day it covers, that day included: 30 days from 1 March end
  on 31 March, where the shop is. A device handed back unrepaired, one whose price was refused and one charged for an inspection
  alone have none. Moved back a stage a ticket loses the day and keeps the length, which the next handover starts from.
  `/warranty` puts it right later, still from the handover's day, and the audit trail keeps both days. The date is on the handover
  receipt, in every shop, and on the repair's invoice (`printed.py`, which sales finds through `framework/printed.py`), and on the
  tracking page. Covered doesn't mean free: whoever bills decides.
- **A device that comes back** (`returns.py`, `repair_tickets.returned_from` and `returned_covered`): «الجهاز رجع» on a repaired ticket that
  was handed over opens a new one with the customer and the device's own fields, those the activity names in `device_fields`; the
  fault, the password and what came with it belong to the day and are asked again. The new ticket names the one before it and keeps
  whether its warranty covered the device on the day it came back, whatever is done to that warranty later. Covered doesn't mean free:
  the free repair's window has the reason written already, and still takes `repairs:price`. While a device is taken in,
  `/repairs/tickets/earlier?phone=&serial=` finds what was repaired before, among the tickets this person may see.
- **Messages** (`messages.py`): `/repairs/tickets/{id}/messages` writes, in Arabic and in English, what
  fits the ticket's stage as the customer sees it. The same texts wait in the shop's queue
  (`platform/messaging`). A person sends them: the screen opens WhatsApp. They name amounts, so the ticket's page writes
  them again after each change made there, and the ones before it can't be sent meanwhile. The
  list offers it after a booking and after a move to a stage marked `notify`. With it comes what the customer
  answered to being messaged (`platform/messaging`): asked while booking, and `PUT .../consent` when they tell the team
  something else later.
- **One main button** on a ticket's page, its next step (`nextStep` in the screens' `ticketView.ts`): no price
  yet, a message waiting, a price the customer hasn't answered, the invoice when handing over comes next, else its next
  stage; a ticket that is over has none. A step this person can't do
  is passed over. `message_waiting` in the ticket's answer is what the queue would show.
- **Tracking code**: `MNT-` and 8 random characters. It is the visitor's key to the ticket
  (docs/studio-maintenance-tracking-design.md D2), so it is never a sequence.
- **The site's tracking page** reads tickets only through `tracking.py`, which the platform finds in
  the neutral registry (`framework/tracking.py`): no platform code imports this module.

The table was `site_maintenance_requests` until v169; a view of that name serves the previous release
until a later migration drops it, so new code never reads it.
