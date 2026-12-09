# Storefront stock guard

A shop must not sell past zero without saying so. Before this, the visitor cart
took any quantity and the checkout created the order from it; the stock movement
written when the merchant confirmed the order pushed a tracked product's balance
negative in silence.

## Where the rule lives

`app/activities/general/modules/inventory/storefront/stock.py`

- `stock_state(db, tenant_id, product_id)` returns `(available, extra)`. `available`
  is `None` for a product that is not stock-counted (`Product.stock_status` other
  than `tracked`), otherwise the movement balance the POS itself sells against:
  the sum of incoming movement types minus the sum of outgoing ones, across
  warehouses. It mirrors the availability rule the card reader already applies
  (`cards._availability`), which answers in-stock/out-of-stock; this one answers
  with the number a quantity has to fit into.
- `exceeds_available(available, requested, extra)` is the decision, kept pure so
  it can be tested without a database.
- `allows_backorder(extra)` reads the per-product flag from `Product.extra` under
  `allow_backorder`. Only a real boolean `true` enables it.

## Where it is applied

`website/backend/website_api/routers/public_cart.py`

- `_mutate` (the add and the set routes): the guard measures the **resulting line
  quantity**, not the increment, so two in the cart plus one more is judged as
  three. `set` to 0 is a removal and is never a sale.
- `cart_checkout`: re-checked per line while the order is being built, because the
  cart is only a wish list - stock moves between the add and the checkout (a
  merchant confirm, a sale at the counter) and the order is the moment the shop
  promises the goods. The claim on the cart is not yet committed at that point, so
  the refusal rolls it back and the cart stays open.

## What the visitor sees

A refusal is a 303 back to the page with `cart_error=stock`. The render turns that
code into fixed copy in the page's language - `_cart_notice` in
`app/platform/site/render.py` - and draws it in whichever block the visitor was
using: the cart block (the notice above the lines), the add-to-cart block (next to
the button that did nothing), or the checkout form. A product page with no cart
block still carries the notice because the visitor route passes the reason code
even when there is no cart to draw.

The code is one the router chose; the visitor's request can never put text on the
page through it, and any other value renders nothing.

## Setting it per product

Two switches on the ERP's product form, both declared by the inventory module's
manifest (`forms.product.fields`) and rendered by the product screen
(`components/ProductSwitches.tsx`):

- «يتتبع المخزون» - `stock_status`. Only a tracked product is counted, and only a
  tracked product can be refused. An untracked product is always sellable.
- «السماح بالبيع عند نفاد المخزون» - `extra.allow_backorder`. A tracked product
  that may be sold past zero on purpose.

Each reads the stored value when the form opens and sends a real value either way,
so turning one back off reaches the server. The products API accepts both directly.

A shop that never marks anything tracked gets no refusals and no change in
behaviour: the guard is inert until the merchant turns tracking on, product by
product.
