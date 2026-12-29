# Storefront stock guard

A shop must not sell past zero without saying so. Before this, the visitor cart
took any quantity and the checkout created the order from it; the stock movement
written when the merchant confirmed the order pushed a tracked product's balance
negative in silence.

## Where the rule lives

`app/activities/general/modules/inventory/storefront/stock.py`

- `stock_state(db, tenant_id, product_id)` returns `(available, allow_backorder)`. `available`
  is `None` for a service and for a product no branch has counted yet
  (`Product.stock_status` other than `tracked`), otherwise the balances of the
  branches that counted it, added up, less what they can't sell: a pharmacy's expired
  and quarantined packs, by the function the till uses (`services/stock.py`,
  `not_for_sale`). It mirrors the availability rule the card reader already applies
  (`cards._availability`), which answers in-stock/out-of-stock; this one answers
  with the number a quantity has to fit into.
- `exceeds_available(available, requested, allow_backorder)` is the decision, kept
  pure so it can be tested without a database.
- `allows_backorder(flag)` reads the per-product flag from the product's own
  `allow_backorder` column. Only a real boolean `true` enables it.

The flag is a column next to `stock_status`, not a key in `Product.extra`. It was
an `extra` key first, and that could not work: `extra` only accepts keys a variant
or the workspace declares as fields (`framework/fields.py`, `clean_extra`), and no
variant declares this one, so on every shop the product form's save was refused
with «حقل غير معروف: allow_backorder» and the setting never persisted. A column is
there for every workspace whatever activity variant it runs.

## Where it is applied

`website/backend/website_api/routers/public_cart.py`

- `_mutate` (the add and the set routes): the guard measures the **resulting line
  quantity**, not the increment, so two in the cart plus one more is judged as
  three. `set` to 0 is a removal and is never a sale.
- `cart_checkout`: the order line records the product name in the language the
  shopper bought in (`?lang=`, the same value the page rendered in), because the
  merchant reads that line back in the ERP: an Arabic shop used to record the
  English name. Re-checked per line while the order is being built, because the
  cart is only a wish list - stock moves between the add and the checkout (a
  merchant confirm, a sale at the counter) and the order is the moment the shop
  promises the goods. The claim on the cart is not yet committed at that point, so
  the refusal rolls it back and the cart stays open.

Both read the cart through `website_api/cart_lines.py`, as the cart page does, so what
the page says of a line is what the checkout decides. A line the shop can't sell now has
one of four problems: hidden or deleted, its price removed, sold out, or more asked for
than there is.

## What the visitor sees

A refusal is a 303 back to the page with a reason code. The render turns that code
into fixed copy in the page's language - `_cart_notice` in
`app/platform/site/render.py` - and one refusal gets one notice, in the block that
holds the button the visitor pressed:

- an add answers `cart_error=stock`, drawn next to the add button that did nothing;
- a quantity changed in the cart answers `cart_error=cart_stock`, drawn in the cart;
- a refused checkout answers `cart_error=checkout_items`, drawn in the checkout
  form above its fields: each product, why, and the ways on. When more was asked for than
  there is, it says how many are left and the first button, «كمّل الطلب بالمتاح (3)», sends
  the form with `left=<id>:<how many>`: the cart is lowered to that, never raised, and
  ordered. «كمّل الطلب من غيره» sends `without=<ids>`: those products leave the cart and the
  rest is ordered. The
  form says the same before the order is sent, when the page is opened with such a cart.
  What the visitor typed stays in their own browser until they order or half an hour
  passes, so they can go to the cart and back.

Each block draws its own refusal only: on a page that holds a cart, an add button
and a checkout form, the same sentence used to appear three times.

The cart keeps listing what the shop can't sell, as «مش متاح دلوقتي» with the reason and
a way to take it out, and leaves it out of the total. The cart's number on every page is
the quantity stored in the cart, so it counts what the cart lists. How many are left is
said to a visitor who already asked for more, in the cart and the checkout; the add button's
refusal and the product's page don't say it.

A refusal on a product template returns to that product's own address
(`/site/<slug>/product/<slug>?cart_error=stock`), not to the bare template. The
bare template has no record behind it, so the shopper landed on an empty product
card with an error under it, which reads as a broken shop rather than a refusal.
The canonical `/product/<slug>` shape is used because the page-scoped
`/product/p/<id>` form answers with a redirect of its own, and a redirect target
cannot carry the reason code; a slug that will not resolve falls back to the plain
page so the nicety can never turn a refusal into an error.

The accepted add lands on the same record address, through the same helper
(`_record_target`), so the shopper sees the product they just added next to the
cart line instead of an empty product card. One helper, two outcomes: a refusal
and an acceptance can never drift apart on where they send the visitor.

The code is one the router chose; the visitor's request can never put text on the
page through it, and any other value renders nothing.

## Setting it per product

Fields on the ERP's product form, declared by the inventory module's manifest
(`forms.product.fields`) and rendered by the product screen
(`components/ProductSwitches.tsx`):

- «منتج ولا خدمة» - `kind`. A service has no stock, so it is never refused.
- «ما تعدّوش» - `never_count`. The owner won't count it: always sellable, and never
  on the list of what needs a count.
- «عندك كام منه دلوقتي؟» - `opening_qty`, only while adding. Empty: not counted
  yet, so always sellable; 0: counted, and there are none.
- «السماح بالبيع عند نفاد المخزون» - `allow_backorder` (a product column, added by
  migration `v144_products_allow_backorder`). A tracked product that may be sold
  past zero on purpose.

Each reads the stored value when the form opens and sends a real value either way,
so turning one back off reaches the server. `stock_status` is `tracked` once any
branch has counted the product; the counts themselves are per branch
(`warehouse_product_status`, the inventory module's README).

A shop that never counts anything gets no refusals: the guard is inert until a
branch counts, product by product.
