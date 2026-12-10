# Bilingual storefront proof — allwirya-rebuild-test

Date: 10 Dec 2026. Author: the operator agent that ran the rebuild, for Ammar.
Screenshots: the four pages below, taken by that agent at 1280x720 while it worked.
Tenant: `allwirya-rebuild-test` (`590210ee-ffa4-4add-a659-28a3ba179c9a`).
Page: home, `allwirya-home`, id `3afed33b-e93e-4e31-a798-a1945ab50f87`.
Served site: `https://allwirya-rebuild-test-c.allmizan.live/site/allwirya-rebuild-test/allwirya-home?lang=ar` (and `?lang=en`).

Everything below was done through the Studio UI. No API writes, no database work.

## Steps

1. **Sign in to the tenant admin.** `https://allwirya-rebuild-test.allmizan.live/`.
   The Studio opened cold with "Page unavailable" and "Not authenticated" until the session was restored, then the same tab rendered normally. This is a defect, not a step you can skip.

2. **Open the Studio for the page.** `https://allwirya-rebuild-test.allmizan.live/studio-preview.html?page=3afed33b-e93e-4e31-a798-a1945ab50f87`.
   The Studio has no sidebar entry in the ERP; the URL is the only way in. `/studio.html` redirects to the dashboard.

3. **Switch the content language to Arabic.** In the canvas toolbar, the `Language` select under "Enlarge the preview" (not the `Interface language` select in the top bar, which only changes the editor's own chrome). The top bar then reads "Editing: Arabic". Every edit from here writes the Arabic variant of a node.

4. **Select the node in the Layers panel.** Left rail -> `Layers`, then click the node row by name. Selecting on the canvas also works when the node is visible; the Layers panel is reliable for nodes far down the page. The inspector opens on the left with the node's type and language, for example `Heading text · ar`.

5. **Type the Arabic string.** The field is a textarea: `Native text` for headings, `Native rich text` for text blocks, `Native label` for buttons. Paste the string copied from the owner's live Arabic site. Nothing is translated by hand.

6. **Save.** Top bar -> `Save`. Status changes to "All changes saved".

7. **Publish.** Top bar -> `Publish`. The dialog "Ready to publish your page?" lists three things: the business data the page exposes (needs `I approve, make this data public` before it will publish), the page address, and a warning naming every element still missing the Arabic version. Confirm with `Publish page`; the status becomes `Published ✓` and the version counter increments.

8. **Verify on the served page.** Open the public URL with `?lang=ar` and `?lang=en` and read the rendered text, not the editor.

## Strings authored (all copied from the owner's live Arabic home)

| Node | English in the rebuild | Arabic written | Source |
|---|---|---|---|
| heading | Buy the part, and we'll fit it. | اشترِ القطعة، ونركّبها لك. | live home, section heading |
| heading | How it works | كيف نعمل | live home, section heading |
| heading | What we commit to, in writing. | اتفاقنا معك | live home, section heading |
| text x3 | From EGP 37,495 / 1,440 / 385 | تبدأ من 37,495 / 1,440 / 385 ج.م | live home, category cards |
| button x3 | Browse category | عرض الكل | live home, per-category link |

## Still missing Arabic (left in English on purpose, no source on the live site)

The publish dialog lists these itself: `maintenance_track` "Track your device", heading "Devices and parts at clear prices.", text "Priced in Egyptian pounds. We call to...", `service_request`, heading "What you get, in writing", text "Delivery in Suez, or free pickup...", heading "A device to fix, or a new one to buy?", text "Book a repair, shop, or message us on...".

Two are module blocks whose labels come from module settings, not page content.

## Screenshots

| | |
|---|---|
| Arabic home | ![Arabic home](bilingual-storefront-proof-allwirya/01-ar-home.png) |
| English home | ![English home](bilingual-storefront-proof-allwirya/02-en-home.png) |
| Arabic products | ![Arabic products](bilingual-storefront-proof-allwirya/03-ar-products.png) |
| English products | ![English products](bilingual-storefront-proof-allwirya/04-en-products.png) |

## Result on the served pages

- Arabic home: the three headings and the three price lines and the three "عرض الكل" buttons render. The sections with no Arabic are hidden, as the publish dialog says they will be: no empty headings appear.
- English home: unchanged and complete.
- Products page (`allwirya-products`) in both languages: catalogue bound, 8 products, `ج.م` prices in Arabic and `EGP` in English, real product images.

## Defect note — two intake streams, one unlabelled choice

The published site has two ways for a visitor to send a message and they land in two different places:

- the service-request form on the home page creates a Help Desk enquiry (`ENQ-…`), visible in ERP -> Help Desk -> طلبات الخدمة من الموقع;
- the contact page form (`/allwirya-contact`) creates a form submission, visible in ERP -> Website -> الرسائل, and does **not** appear in Help Desk at all.

Nothing on either page tells the visitor which stream they are using, and nothing in the admin says the other exists. Not fixed here; recorded as found.

Evidence: contact message "Instinct test / instinct-test@example.com / Rebuild bilingual check: automated test enquiry, please ignore." submitted 10 Dec 2026 11:43 from `/allwirya-contact`, listed under Website -> الرسائل, while `GET /api/helpdesk/enquiries` still returns exactly one record, ENQ-97DEAF6952, unchanged.

## Not covered in this increment

A single product page in both languages. The storefront returned a Cloudflare 522 mid-run, and on the reads that did load the catalogue listed products with prices but exposed no link to a product page in the accessibility tree. That is unconfirmed as a defect: the site was unstable at the time. No product page was authored or verified; the catalogue listing was.
