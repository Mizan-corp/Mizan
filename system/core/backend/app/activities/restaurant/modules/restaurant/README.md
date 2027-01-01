# Restaurant (`restaurant`)

The menu, the hall and its tables, orders, and the kitchen. A whole day from an empty shop is tested in a browser: `e2e/browser/test_restaurant_day.py`.

Depends on: core, pos, sales, inventory.

| Part | Files | What it does |
|---|---|---|
| Menu | `routes/menu.py`, `services/menu.py` | A dish **is a product**: its name, price, section and picture are the product's own. A dish made here has no stock (kind `service`); one bought ready is counted. |
| Example menu | `services/example.py`, `samples.py` | «ابدأ بمنيو مثال»: 20 sample dishes on an empty menu. They go with the shop's other samples; a dish someone saved is theirs and stays. |
| Halls and tables | `routes/floor.py`, `services/floor.py` | Per branch, behind the feature `restaurant.tables`. A table's name is one in its branch. |
| Who prepares what | `routes/stations.py`, `services/stations.py` | Per branch. The first station makes whatever no other does, and has no row until it is saved. More of them is the feature `restaurant.stations`. |
| Orders | `routes/orders.py`, `services/orders.py`, `services/in_use.py` | Sending what is new, carrying it, asking for the bill, cancelling. |
| The bill | `routes/bill.py`, `services/bill.py` | What an order comes to, the paper for the table, and paying it. |
| A discount on it | `services/orders.py` (`set_discount`, `owed`), `services/bill.py` | The till's rules (`sales/services/discounts.py`), kept on the order with who gave it and the most he could give then. |
| Several people paying it | `services/split.py`, `services/shares.py`, `models` (`RestaurantShare`) | Money held for the order (`sales/services/held.py`) until the last one pays. |
| The kitchen | `routes/orders.py`, `services/kitchen.py` | What each station still has to make, oldest first; «جاهز», and calling the last one back. |
| The kitchen's paper | `papers.py`, `services/paper.py`, `services/words.py` | What a station that prints has to make, on its own paper (`platform/printing`, «Papers that print by themselves»). |
| What a new owner meets | `first_steps.py` | The first steps on the home screen: the menu, the tables (not for takeaway only), the kitchen, the first order. |
| The old screens | `routes/prototypes.py`, `models/prototypes.py` | Recipes and waste are served until step 6 replaces them; the rest goes one release after its screens. |

**Prices.** An option's price is what it adds. Sizes are options too: the screens show each with its full price, and the product keeps the lowest one's.

**English names** are optional on a dish, a size, a group and an option. Not sent, one stays as it is; null takes it away. The setup says when the
Arabic name changed and the English one didn't, and saves all the same.

**Sold out** is per branch, and stays until someone says it's back.

**An order** (`restaurant_orders`) is a table's or a takeaway. *Paid* and *handed over* are two facts, and it closes when both are true, or
when everything on it is cancelled.
- Its id and its lines' ids are made on the device, so sending again after an answer that never came adds nothing.
- A takeaway can have a name or a phone to call out (`call_out`): on the list and on the kitchen's ticket. It can be put right until the order closes.
- One open order per table: whoever sends for it writes on that one, unless they say `apart`.
- A line keeps the names (Arabic and English, its options' too) and the price it had when it was sent. A screen shows the reader's
  language, and the other where there is only one; the kitchen's paper follows the shop's (below). A price that differs from what the device showed is refused first (409, `lines`),
  and so is anything else that can't go: nothing goes until all of it can.
- Lines are added and marked, never rewritten. Cancelling 2 of 5 splits them off as a line of their own, with who and why, and in the audit log.

**Paying** (`POST /restaurant/orders/{id}/pay`) is the sales module's `record_sale` in one transaction with the order. The screen is the
till's `PaymentPanel`.
- `request_id` is the payment's own: the same one again gets what was recorded the first time. Another one, from another device, is refused with the
  invoice's number and how it was paid.
- `total` is the one on the screen. If the order comes to something else now, nobody pays: 409 with the new `total`.
- Each line is a line of the invoice at the price it was sent with, its options and note under it. VAT that the prices don't include is in the
  order's `total`, and apart in `tax`.
- A takeaway can be paid as it is ordered (`send`): the kitchen gets it with the money, or not at all. `POST /restaurant/orders/price` says first what
  it comes to.
- A paid table is free at once. Only food that a kitchen's screen still has keeps it, until someone says it arrived.
- The paper for the table says «قبل الدفع», and has no invoice's number. Each print is in the audit trail (who, how much, which time), and a dish
  cancelled after one says so there.
- Closing a shift shows what the branch's orders still owe (`listeners.py`, `shift.before_closing`); it stops nobody.

**Splitting a table's bill** keeps one order, one sale and one invoice. Everyone but the last pays a share (`POST /orders/{id}/shares`), and the
last one pays what is left by the ordinary `/pay`, whose sale uses what is held.
- A share's id is its press's `request_id`. It carries `total` and `paid` as the screen says them; if either changed, nobody pays (409).
- Shares are whole pounds, and the last one takes the piastres. A share by dish keeps which dishes and how much of each, so nobody pays for one
  twice; `due` on a line is what it comes to with its part of the discount and of the VAT added on top.
- Only the last one can leave his part on credit, since that is a debt on the invoice.
- `/shares/{share}/back` gives one person's money back, with a reason, by the way it came.
- When dishes are cancelled after people paid, the table may be owed money. It stays open until `/over` gives that back: to one person the cashier
  picks, or from the last share backwards when nobody paid that much alone. Closing a shift lists such a table apart (`to_them`).
- A share's paper says it isn't the invoice.
- Once it paid, the table is over (`held.OVER_ONCE_BILLED`): a dish returned later is paid out whole from one place the person picks, and nothing
  is held for it again.

**How a station gets its orders.** On a screen: «جاهز» there, then «الأكل وصلهم». On paper nobody presses «جاهز», so carrying it finishes it. «مش محتاج»:
no ticket, and the line is with the customer at once.

**The kitchen's paper** is written in the transaction of what it tells of, one for each station that prints. A new order, what was added to it
(«زيادة على الطلب») and a cancelled dish («إلغاء») each have their own; a takeaway's is headed with its number and who to call.
- No prices. Its language is the setting `paper_lang`, whoever sent the order, since the cooks read it.
- Only a dish still being made gets a cancelling paper. If the order's paper hasn't been out and everything on it is cancelled, the paper is
  taken back, unless somebody has already told the kitchen of it.
- A station that stops printing drops the papers it still had waiting.
- One layout for 80 and 58 mm: sizes follow the paper's width.

**While an order is open** its table and its dish's size can't be removed, nor a station that still has something to make.

**The home screen.** Orders stand in for the shop's till: the main button and F2 open the hall, or a takeaway order where `restaurant.tables` is off,
and the till isn't in the menu of anyone who takes orders (`variants/pos/variant.json`); `/pos` still opens. The step about the kitchen's paper is
ticked only once somebody has seen a paper come out there. «الوصفات والهادر» is listed only where something is kept in it.

**Permissions.** `restaurant:setup` (managers) changes the menu, the tables and the stations. `restaurant:serve` takes orders.
`restaurant:kitchen` sees and finishes what is being made, and says what ran out. `restaurant:cancel` cancels what was sent: managers and
cashiers, and a waiter only if the owner gives it to him. Taking the money needs the till's own `pos` as well, and an open shift for cash.

Tests: `tests/test_setup.py`, `tests/test_orders.py`, `tests/test_bill.py`, `tests/test_split.py`, `tests/test_paper.py`, `tests/test_home.py`.
