# Repeating a category's products on any page

A product row on a page used to depend on the visitor URL. The repeating
product-card template had one category source, "Category products from the
page link", and it read the category out of the `/c/<id>` segment, so a page
without that link, such as a home page, rendered nothing.

The template now takes a second category source: one category chosen in the
Studio. The person picks the category and the maximum number of cards, and the
published page shows that category's products to any visitor, in both content
languages, without a category link in the URL.

## What the person does

1. Add a Product-card template from the Catalog set of the Insert library.
2. Keep its column shaped as heading, optional text and optional image.
3. In the column settings, under "Repeat card from module data", press
   "Category products, chosen here", pick a category, then press "Use this
   category".
4. Set Maximum items, up to the collection's own cap of 24.
5. Repeat the choice in the other content language. The binding is stored per
   language, exactly like the page-link binding, so a page in the other
   language shows no repeated cards until it is chosen there too.

## What the site renders

- The heading slot takes the product name, always.
- The text slot takes the price when the site product display consent allows
  prices, in the site display currency, and is dropped otherwise.
- The image slot takes the product image only when the consent allows images
  and the product has a workspace image file record; otherwise the card renders
  without an image rather than a broken one.
- While the person edits, the canvas shows sample cards.

## Why it is safe

The block stores a category id and nothing else. The read goes through the same
inventory collection provider and the same `read_category_products` gate a
category page uses: a recorded v4 display policy is required, the category must
be in the workspace publication allowlist, and every product must be consented
and active. Choosing a category in the Studio opens no new path to data; it
only removes the dependence on the URL.

## Shape

The declaration is the v2 category repeat, with the category field carrying one
canonical lowercase category id instead of the literal `route`:

```json
{"schema": "mizan.page-repeat.experimental.v2",
 "slots": {"heading": "name", "text": "price"},
 "content": {"en": {"module": "inventory", "source": "category_products",
                    "category": "62cf4f25-07c1-42d3-8e05-59fb1fee1c39",
                    "limit": 4, "on_missing": "hide"}}}
```

`route` still works and still means the visitor URL's category. Any other value
is refused at save time, so a bad declaration cannot reach a render.

## Tests

`system/core/backend/tests/test_route_item_bindings.py` (`ChosenCategoryRepeatTests`)
pins the declaration shape: a category id is accepted, `route` stays accepted,
and anything else (traversal text, uppercase, a truncated uuid, a non-string)
is refused; and that the expander hands the chosen id to the provider as the
route item.
