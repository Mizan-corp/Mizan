# A product's public address («عنوان الصفحة»)

Status: December 2026.

A product's website page answers on `/product/<address>` on the shop's own host (`/en/product/…` in
English), and on `/site/<site>/product/<address>` on a literal host; the paths below are the latter
([public-site-per-workspace-host.md](public-site-per-workspace-host.md), "Clean addresses"). The address is the product's
own `products.slug` when it has one, otherwise its normalized name
(`storefront/cards.resolve_route_item_slug`; a stored address wins over a name).

## The form field

The inventory manifest declares `slug` on the product form, labelled «عنوان الصفحة», right after the
names. Under it the form shows (`components/ProductAddress.tsx`):

- the full public address, from `GET /products/public-address` (`base` is
  `https://<host>/product/`, or null when the deployment has no public site host);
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

`/site/<site>/product/<unknown>` (an address that never existed, or a product the owner took off
the site with «يظهر في الموقع») answers **404**, noindex, inside the site's header and footer, in
the visitor's language (`?lang=` kept on every link): «المنتج ده مش متاح دلوقتي» / "This product is
not available right now", with

- «تصفّح المتجر» / "Browse the shop" to the site's shop page (its page at `/shop`, else the first
  public page laying out product cards that is not a template), or to the home page when there is
  no shop page; and
- «منتجات من نفس الفئة» / "More from this category" to `/<category page>/c/<id>` when the address
  names exactly one active product and the category (the subcategory first) it is filed under is
  still in the catalogue selection under a recorded v4 policy, and the site has a public category
  page (`storefront/cards.hidden_route_item_category`).

Nothing else about the product is read or shown. A workspace whose product page is not published
answers like any other unknown address of the site (below). `/product/p/<id>` for a missing record
keeps the generic notice («هذا العنصر غير متاح» / "This item is not available").

`/site/<site>/product` with no address is the template on its own: it redirects (**302**) to the
shop page, or to the site root when there is none, keeping `?lang=`. A bare category template
address does the same.

## An address no page answers on

Any other address of a live site (`/site/<site>/about`, `/site/<site>/en/about`, a draft or archived
page) answers the site's own not-found page: **404**, noindex, inside the home page's header and
footer, in the visitor's language, «الصفحة دي مش موجودة» / "This page doesn't exist" with «الرجوع
للصفحة الرئيسية» / "Go to the home page" when the site has one. A site that is not live on this
host (no enabled page for it) keeps the generic `{"detail":"Not found"}`.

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
