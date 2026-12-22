# allwirya.live rebuild in the Studio: proof run, 22 December 2026

Status: the storefront is public and the order path is proven end to end. One page (the product
route) is still a draft, and the site header is unconfigured because of a Studio defect. Everything
below was done through the Studio and the ERP UI. No code, no API calls, no database work.

Tenant: "Wirya Rebuild Run 22 Dec", created fresh from the owner console with demo data off,
verified empty (0 pages, 0 products) before the build. Website and Help Desk installed through the
module catalog.

Public host: https://wirya-rebuild-run-22-dec-c.allmizan.live/site/wirya-rebuild-run-22-dec/

Releases this run is recorded against: `5875dd6c` (product category filing, v145, and the Studio
product display consent save), plus the releases after it as they land.

## What was built

Catalogue, through the Inventory form:

- 12 products entered by hand from allwirya.live: MSI Modern 15 37,495 / HP 15-fd0015ne 43,200 /
  Mercusys MS105 370 / TP-Link LS1005 395 / Kingston Exodia 64GB 385 / Kingston Duo 128GB 875 /
  Logitech B100 265 / Logitech M90 295 / ViewSonic VA24E1-H 5,075 / BenQ 24" 5,255 / HIKSEMI
  desktop DDR3 1,440 / HIKSEMI laptop DDR3 1,560. Arabic and English names, descriptions,
  zero-rated VAT, sell-when-out-of-stock on.
- One MSI row was entered twice; the ERP product screen has no delete, only deactivate, so the
  duplicate is stopped (موقوف). 12 active products remain.
- Six categories with six children, and all 12 products filed under the children, two each:
  رامات، سويتشات، شاشات، فلاشات، لابتوبات، ماوسات. Verified by reading the category column back from
  the products list.

Pages, in the Studio (/studio-preview.html, opened from the Website tab):

| Page | Address | State | Blocks |
| --- | --- | --- | --- |
| الرئيسية / Home | site root (set as home page) | public with connected data | hero, product-card section, whole catalogue, 12 cards |
| المتجر / Shop | /shop | public with connected data | product-card section, whole catalogue, 12 cards |
| تواصل معنا / Contact | /contact | public | contact form |
| الخدمات / Services | /services | public | services catalogue, service request |
| السلة / Cart | /cart | public | shopping cart |
| إتمام الطلب / Checkout | /checkout | public | checkout (name, phone, address, notes, place order) |
| صفحة المنتج / Product | /product | draft, saved | product-card template; see the open item below |

Site data, in the Studio's Data panel:

- Explicit catalogue selection saved: 12 products and 6 categories flagged; survives a reload.
- Product display policy saved: sale prices, workspace-owned images, description and availability
  all on, display currency EGP, no conversion. Survives a reload.
- Services choice saved: two services plus description and starting price.

Services, in the ERP Help Desk:

- The module's services catalogue feature was off ("كتالوج الخدمات غير متاح"); enabled in the
  module settings.
- Two services from allwirya's own list added: صيانة الكمبيوتر واللابتوب / Computer and laptop
  repair, from 100 EGP; فك كلمة مرور الجهاز / Device password unlock, from 50 EGP.

## Visitor path proven

Every step below was done as an anonymous visitor on the public host.

1. Home: renders the catalogue with Arabic product names and prices in EGP (265 / 385 / 5,255 /
   5,075 / 1,440 / 370 / 43,200 / 395 / 37,495 / 1,560 / 875 / 295), each card with أضف إلى السلة.
2. Add to cart: Logitech B100 mouse, 265 EGP.
3. Cart (/cart): line item with quantity 1, total 265 ج.م.
4. Checkout (/checkout): Name Ammar Mohamed, Phone 01558695202, Address Suez, Egypt, Notes "Order
   placed from the site rebuild proof run." → Place order.
5. Confirmation: "Thank you! We will call you to confirm your order." Order number ORD-202612-7010.
6. Receipt, ERP Website tab > طلبات الموقع: ORD-202612-7010, Ammar Mohamed 01558695202, ٢٦٥ ج.م,
   عند الاستلام / غير مدفوع, ٢٢/١٢/٢٠٢٦ ١١:٢٠ ص, status جديد.
7. Contact form: confirmation "Thank you! We will get back to you soon."; receipt in the ERP Website
   tab, Ammar Mohamed / ammar0xf@gmail.com, page /contact, 22/12/2026 10:47.
8. Service request (/services): confirmation with request number ENQ-8968392F70; receipt in the ERP
   Help Desk under طلبات الخدمة من الموقع, جديد, Ammar Mohamed · 01558695202, service Computer and
   laptop repair, note "HP laptop screen is cracked, I need a quote before repair.", 22/12/2026
   10:53.

Language: the public pages serve Arabic by default and English at ?lang=en. Both return 200 for
root, /home and /shop. Path prefixes (/ar/..., /en/...) are 404; the switch is the query parameter.

## Open item: the product route page

The page exists at slug /product and is saved as a draft. Its card column has all three targets
bound in English (heading, price text, image placeholder) and the page carries a card section, but
the route binding that reads "the product from the page link" is not exposed in the current Studio
build: the column's settings offer only "A section of chosen products" and "List the whole
catalogue", with no page-link source. The page therefore still needs a decision: either the builder
exposes that source, or the page is built as a filtered one-product section per product, which does
not scale. It is not published.

## Defects found, recorded as found

1. Product display consent did not save (fixed in release 5875dd6c). In the Studio Data panel the
   four consents reset to off after "Save the site product display policy" even though the UI said
   "All changes saved", and publishing any page with a bound product card was refused with "A data
   source on this page is not currently exposable to the public: Public product display requires the
   current website display consent." After the release, on a freshly loaded Studio bundle, the
   consents save and survive a reload. A Studio tab opened before the release keeps the old bundle
   and still fails, which is how the first two attempts looked.
2. A page made public before it had connected data cannot later be published with data. "This page
   is public in synthetic scope, which cannot serve connected data. Approve connected data for this
   page (that replaces the synthetic activation), then publish again." The approval path works once
   the consents save.
3. A card section stores its listing plan per content language, and a missing language takes the
   whole page down instead of falling back: every data-bound public URL returned HTTP 503
   {"detail":"Unavailable"} (root, /home, /shop) while /contact, /cart and /checkout rendered
   normally. Setting the plan in Arabic on each section brought all three back to 200. Nothing warns
   at publish time that a section has only one language; the builder is adding that warning and a
   fallback.
4. Style > Header: adding a navigation link creates an empty row with no visible way to fill or
   remove it. The panel then says "Saving is disabled to protect the original settings" and the
   toolbar shows "Unsaved design changes"; a full page reload is the only way back, and nothing is
   saved. The site therefore ships without configured chrome: no logo, no nav to home/shop/services/
   contact/policies, and no footer links.
5. Product images do not render on the public cards (blank space above each name) with the images
   consent on. The consent screen requires a matching product image file record inside the
   workspace, and these products have none, so this is an unlinked-record gap rather than a page
   defect. Images would need to be uploaded to the workspace and linked to each product.
6. Localization gaps on Arabic pages: the services catalogue's price label reads "Starting from:
   50.00 EGP" in English, and block-internal strings stay English on the Arabic cart and checkout
   ("Quantity", "Update", "Remove", "Total", "Name", "Phone", "Address", "Notes", "Place order").
   Block headings such as "Our services" and "Request a service" are English-only elements and do
   not appear on the Arabic page at all.
7. Category filter: not exercised. It needs a product detail route, which is the open item above.

## Coverage numbers

- Products: 12 active (13 entered, 1 duplicate deactivated), 6 categories, 6 children, 12/12
  categorised.
- Pages: 7 built, 6 public with connected data, 1 saved draft (product route).
- Blocks used: 7 kinds (hero, product-card template, contact form, services catalogue, service
  request, shopping cart, checkout).
- Visitor submissions: 3 (contact message, service enquiry, order), all three with ERP receipts.
- Arabic: Home, Shop, Contact and Services render in Arabic with Arabic product names and EGP
  prices; Cart and Checkout render Arabic layout with English block strings (item 6).
- Time: about four hours of Studio work across several sessions, with two Studio defects and one
  publish-scope change hit on the way.
