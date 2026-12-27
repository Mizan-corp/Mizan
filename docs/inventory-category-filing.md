# Filing a product: category, and optionally a subcategory

Status: v145, December 2026.

## Why this exists

Until v145 a product could only be filed under a **subcategory**, and its category was whatever
that subcategory belonged to. A workspace whose catalogue is plain categories — six categories and
no children, which is how a fresh workspace starts and how the store this was found on is shaped —
had no way to file a product at all:

- the product form's picker listed subcategories only, and only under categories that had one, so
  it offered nothing but "— بدون تصنيف —";
- the catalogue's category filter and the storefront's category pages both joined
  product → subcategory → category, so with no children they could never return a product.

The rebuild proof run hit exactly this on a new tenant: thirteen products entered with no way to
file them, and a category filter that could not populate.

## The model

`products.category_id` (nullable, indexed) is the **filing**. `products.subcategory_id` stays and is
a **refinement** of it.

- A product filed under a category alone has `category_id` set and `subcategory_id` null.
- A product filed under a child has both: `category_id` is that child's category.
- A product with neither is unfiled, which stays allowed (a workspace may not use categories).

Invariant: when `subcategory_id` is set, `category_id` is that subcategory's category. The service
enforces it on every write, so the two can never disagree:

| write | result |
| --- | --- |
| `category_id` only | filed under the category |
| `subcategory_id` only, or with a different `category_id` | filed under the subcategory's own category; the subcategory wins |
| `category_id` changed while a subcategory of the old category is set | the subcategory is dropped (it does not belong to the new category) |
| `clear_subcategory: true` | the subcategory is dropped; the category stays |
| `clear_category: true` | both are cleared |
| unknown `category_id` or `subcategory_id` | 404, not a foreign-key error |

`POST /products` and `PUT /products/{id}` accept `category_id` and `clear_category` next to the
existing `subcategory_id` and `clear_subcategory`. `ProductOut` returns `category_id`.

## Reads

Every read that means "the products in this category" is keyed on `products.category_id`:

- `GET /products?category_id=` (the ERP catalogue filter) — the product's own category, with the
  subcategory of the row as a fallback for anything written before v145;
- `GET /storefront/{tenant}/products?category_id=` and the storefront's category counts;
- the site's category card repeat (`inventory/storefront/cards.read_category_products`);
- the stock valuation report and the products export show the category from `p.category_id`, falling
  back to the subcategory's.

`GET /subcategories?category_id=` still lists a category's children; the categories page groups
children under their parent exactly as before.

### Category pages on the website

A category page (`/category/<address>` on the shop's own host) for a main category lists the products filed under
it, which includes its subcategories' products (a child's products carry the parent as their
category). A subcategory can be published on its own: the website's catalogue selection
(`PUT /site/module-settings/inventory`) accepts subcategory ids in `categories`, and
`GET /site/module-settings/inventory/choices` lists each subcategory right under its parent as
"Parent › Child" (with `parent_id`), so the Studio Data panel and the category picker offer it. Its
page lists only the products filed under that subcategory. The page is chosen by id: category and
subcategory ids are distinct UUIDs, so one predicate (`category_id = id OR subcategory_id = id`)
serves both. The `categories` name collection still lists main categories only.

**Its address** (PLAN M1-09c, `storefront/cards.category_addresses`) works as a product's does
([product-public-address.md](product-public-address.md)):

- It is the category's own `slug` when it has one, otherwise its normalized name: «قطع كمبيوتر» is
  `/category/قطع-كمبيوتر`. The ERP field for typing a `slug` comes with PLAN M2-02.
- **When two could answer on one address,** an own `slug` wins over a name, and a category over a
  subcategory. Two alike (subcategories of one name under two categories) both stay at
  `/category/c/<id>` until one is renamed.
- **Old addresses arrive.** `/category/c/<id>`, another spelling, and an address the category had
  before a rename (`previous_slugs`, the last 5) answer 301 to the current one, with the visitor's
  filters. A category that later takes an old address answers there itself.
- **Menus and buttons store the id** (`/category/c/<id>`), so a rename never breaks them. The renderer
  writes the readable address when it draws the link (`render.readable_categories`).

## Deleting

`DELETE /categories/{id}` is refused while an active product is filed under the category **or** under
one of its children. Inactive products are detached (subcategory first, then category) so the
foreign keys do not block the delete. `DELETE /subcategories/{id}` detaches inactive products from
the child only — they stay filed under the category.

## Product form

The product form has two pickers:

- **التصنيف** — every category in the workspace. This is the one a plain-category catalogue uses.
- **التصنيف الفرعي (اختياري)** — only the children of the chosen category. Empty for a category with
  no children, with a line saying the product will be saved under the category itself.

Choosing another category drops a subcategory that belonged to the previous one, so the pair sent on
save is always consistent.

## Tests

- `system/erp/backend/tests/test_inventory_category_filing.py` — the parent/child relation (a child
  is a child, the categories do not grow, the same name at the top level is refused) and the
  product-category assignment (filed under a plain category, the subcategory decides the category,
  refiling drops a subcategory that no longer belongs, unfiling clears both, an unknown category is
  a 404, a category holding an active product cannot be deleted).
- `system/core/backend/tests/test_consent_scope_v4.py` — the storefront's category read selects on
  the product's own category.
- `system/erp/frontend/src/activities/general/modules/inventory/__tests__/lib.test.ts` — the second
  picker offers only the chosen category's children, and nothing before a category is chosen.
