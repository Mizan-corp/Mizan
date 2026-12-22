# A product's public address («عنوان الصفحة»)

Status: December 2026.

A product's website page answers on `/site/<site>/product/<address>`. The address is the product's
own `products.slug` when it has one, otherwise its normalized name
(`storefront/cards.resolve_route_item_slug`; a stored address wins over a name).

## The form field

The inventory manifest declares `slug` on the product form, labelled «عنوان الصفحة», right after the
names. Under it the form shows (`components/ProductAddress.tsx`):

- the full public address, from `GET /products/public-address` (`base` is
  `https://<host>/site/<site>/product/`, or null when the deployment has no public site host);
- the address as it will be saved, when the server normalizes what was typed;
- the server's refusal, inline on the field, before any save;
- with no address typed: that the page is addressed by the name and follows it if it changes, and,
  when a stored product with no address is being renamed, a «الاحتفاظ بالعنوان الحالي» button that
  fills in the address it has now.

`GET /products/public-address?slug=&name=&product_id=` (permission `inventory`) answers
`{base, slug, from_name, error}` with the save's own rules.

## Save rules (services/products.py)

- Normalized like the resolver: lowercase, letters and digits only (Arabic kept), one dash between
  words, at most 120 characters.
- Typed but nothing addressable left ("---"): 422, never silently dropped.
- Another product's stored address, or the name address of another active product without one
  (taking it would move that product's page): 409 naming the product.
- `PUT` only changes the address when `slug` is sent; `""` clears it (back to the name's address).
  A rename never changes a stored address.

## An address nothing answers on

`/site/<site>/product/<unknown>` answers 404 with the same visitor notice as `/product/p/<id>` for a
missing record («هذا العنصر غير متاح» / "This item is not available"), in the visitor's language
(`?lang=`), with «العودة إلى المتجر» / "Back to the shop" linking to the site root when the site has a
home page. A workspace whose product page is not published still gets the plain 404.

## An address the product used to answer on

Links to a product page outlive its address: they are shared, bookmarked and indexed. So
`/site/<site>/product/<old>` answers **301** to the product's current address (keeping `?lang=`)
when `<old>` is:

- the name's address of a product that has since been given an address of its own (it answered
  on `/product/<its name>` until then); or
- an address the product had before (`products.previous_slugs`, v146): every save that moves the
  page (a first address, a changed or cleared address, a rename of a product with no address)
  records the address it leaves, newest first, at most five (`services/products.previous_addresses`).

Nothing moves when a product answers on that address now (another product may take an old
address; the product that has it wins), when more than one product could have been meant, or
outside the recorded website consent (`storefront/cards.moved_route_item_slug`). Anything else is
the 404 notice above, which renders inside the site's own header and footer.
