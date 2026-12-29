# Restaurant (`restaurant`)

The menu, the hall and its tables, and who prepares what. The activity isn't offered yet: orders, the kitchen and the bill come next.

Depends on: core, pos, inventory.

| Part | Files | What it does |
|---|---|---|
| Menu | `routes/menu.py`, `services/menu.py` | A dish **is a product**: its name, price, section and picture are the product's own. A dish made here has no stock (kind `service`); one bought ready is counted. |
| Example menu | `services/example.py`, `samples.py` | «ابدأ بمنيو مثال»: 20 sample dishes on an empty menu. They go with the shop's other samples; a dish someone saved is theirs and stays. |
| Halls and tables | `routes/floor.py`, `services/floor.py` | Per branch, behind the feature `restaurant.tables`. A table's name is one in its branch. |
| Who prepares what | `routes/stations.py`, `services/stations.py` | Per branch. The first station makes whatever no other does, and has no row until it is saved. More of them is the feature `restaurant.stations`. |
| The old screens | `routes/prototypes.py`, `models/prototypes.py` | Served until the new screens replace them. |

**Prices.** An option's price is what it adds. Sizes are options too: the screens show each with its full price, and the product keeps the lowest one's.

**Sold out** is per branch, and stays until someone says it's back.

**Permissions.** `restaurant:setup` (managers) changes all of this; `restaurant:serve` reads it.

Tests: `tests/test_setup.py`.
