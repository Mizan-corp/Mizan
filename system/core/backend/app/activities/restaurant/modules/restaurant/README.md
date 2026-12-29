# Restaurant (`restaurant`)

The menu, the hall and its tables, orders, and the kitchen. The activity isn't offered yet: the kitchen's paper and the bill come next.

Depends on: core, pos, inventory.

| Part | Files | What it does |
|---|---|---|
| Menu | `routes/menu.py`, `services/menu.py` | A dish **is a product**: its name, price, section and picture are the product's own. A dish made here has no stock (kind `service`); one bought ready is counted. |
| Example menu | `services/example.py`, `samples.py` | «ابدأ بمنيو مثال»: 20 sample dishes on an empty menu. They go with the shop's other samples; a dish someone saved is theirs and stays. |
| Halls and tables | `routes/floor.py`, `services/floor.py` | Per branch, behind the feature `restaurant.tables`. A table's name is one in its branch. |
| Who prepares what | `routes/stations.py`, `services/stations.py` | Per branch. The first station makes whatever no other does, and has no row until it is saved. More of them is the feature `restaurant.stations`. |
| Orders | `routes/orders.py`, `services/orders.py`, `services/in_use.py` | Sending what is new, carrying it, asking for the bill, cancelling. |
| The kitchen | `routes/orders.py`, `services/kitchen.py` | What each station still has to make, oldest first; «جاهز», and calling the last one back. |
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
  language, and the other where there is only one; the kitchen's paper will follow the shop's. A price that differs from what the device showed is refused first (409, `lines`),
  and so is anything else that can't go: nothing goes until all of it can.
- Lines are added and marked, never rewritten. Cancelling 2 of 5 splits them off as a line of their own, with who and why, and in the audit log.

**How a station gets its orders.** On a screen: «جاهز» there, then «الأكل وصلهم». On paper nobody presses «جاهز», so carrying it finishes it. «مش محتاج»:
no ticket, and the line is with the customer at once.

**While an order is open** its table and its dish's size can't be removed, nor a station that still has something to make.

**Permissions.** `restaurant:setup` (managers) changes the menu, the tables and the stations. `restaurant:serve` takes orders.
`restaurant:kitchen` sees and finishes what is being made, and says what ran out. `restaurant:cancel` cancels what was sent: managers and
cashiers, and a waiter only if the owner gives it to him.

Tests: `tests/test_setup.py`, `tests/test_orders.py`.
