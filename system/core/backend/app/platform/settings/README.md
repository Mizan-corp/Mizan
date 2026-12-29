# settings

Workspace settings (/settings): `router.py`. The settings pages (`GET /settings/pages`, `PUT /settings/values`):
`pages_router.py`, over `framework/settings.py`. This part's own pages (Shop details, Tax, Extra fields, Stages, Devices on the
network) and the groups all pages sit in are declared in `settings.json`; `settings.py` keeps the tax page's values. The screens are
in the frontend's `platform/settings/`.

## Business profile (PLAN E1-07): `business_profile.py`

What a shop says of itself, written on one page (Settings › Shop details: the fields are declared in `settings.json`, their
"show on the site" switches by the `website` module, and both are saved with the page, `PUT /settings/values`): names, logo, phones, WhatsApp and its greeting, email, address and map,
Facebook, Instagram, the Google review link, the commercial register and the tax number.

- What documents print stays in its own setting (`store_name`, `store_phone`, `store_address`, `tax_number`,
  `logo_url`…); the rest, and the switches, are the JSON setting `business_profile`.
- Each detail has its own "show on the site" switch, off until the owner turns it on. One that is emptied is
  switched off, so another written there later isn't published by itself.
- The public site reads only `published()`, with its own row (`ROWS_SQL`), so a page view costs no extra query.
  `site/shop_details.py` puts the details in the footer, the WhatsApp and phone links and the header, where the
  site has none of its own.

## Country profile (ADR-021 D14, E1-03): `countries/`

Every workspace has a country (`tenants.country`, `eg` by default, v157). Its profile is
`countries/<country>.json`: the currency and how money is written, the phone rules, the regions
(Egypt's 27 governorates, AR and EN, by their ISO 3166-2 ids such as `EG-SUZ`), the time zone, the
weekend and week start, the VAT default and the site's default languages. Adding a country is a
new file, not a code change; Egypt is the only one so far.

- `countries.profile(code)` reads a profile; `countries.workspace_country(db)` is the bound
  workspace's code. `GET /settings/country` (any signed-in user) returns the workspace's profile,
  and `GET /settings/workspace-profile` carries `country`.
- `countries.phone.normalize(raw, country)` is the one phone rule: `01012345678`, `+20 10…`,
  `0020 10…` and Arabic-Indic digits all become `+201012345678`. It takes mobile numbers only (the
  site calls them, sends codes to them and links them on WhatsApp); a number from another country,
  a landline or an unknown network is `None`, and `phone.invalid_message(lang, country)` says what
  to write. The site's checkout, visitor accounts and Help Desk requests use it and store the E.164
  form; `site/phone_match.py` matches on the profile's national length.
- `countries.money.format(amount, lang, currency)` is the one money writer: grouped, no `.00` on a
  whole amount, `ج.م` on Arabic pages and `EGP` on English ones. It never rounds: more than two
  decimals is an error. The shop's `money_display` uses it.
- A delivery zone may be a governorate (`site_delivery_zones.region`): its names come from the
  profile unless the owner writes their own. The Website tab's delivery screen offers them.

The ERP's own money (`moneyEGP` and the «ج.م» literals in the screens), the ledger's day boundaries
and the time zone still assume Egypt; moving them behind the profile is the later, larger part of
ERP-GAPS G1.

## VAT (ADR-014 D6): `vat.py`

The workspace's VAT settings are company settings, kept in `store_settings` with the store's name,
address and phone (where the invoices already read them), not in accounting's `acc_settings`: VAT
applies to every document whether or not the accounting module is on.

| Key | Default | Meaning |
|---|---|---|
| `vat_registered` | `false` | The workspace is registered for VAT. Off: no document carries VAT and nothing prints it |
| `tax_number` | — | The Egyptian tax registration number, stored as 9 digits (dashes, spaces and Arabic digits are accepted and dropped); printed as `123-456-789` |
| `prices_include_vat` | `true` | Selling prices (and, unless a purchase order says otherwise, purchase costs) include VAT |

`PUT /settings` checks them (`_check_vat_settings`): a tax number that isn't 9 digits, or turning
registration on with no tax number, is refused with 422 and an Arabic message; the switches are
stored as `"true"` / `"false"`. `GET /settings/vat` (any signed-in user) returns the three, the
display form of the number and the tax codes with their rates, for the screens. The settings
page is Settings › Tax and currency. A change applies to new documents only.

`vat.py` is the one place for the rates (`TAX_RATES`: `standard` 14 %, `zero` 0 % and still
reported, `exempt` outside VAT) and the rule, used by sales, purchases and the VAT report (the
point of sale mirrors it in `system/erp/frontend/src/lib/vat.ts`, with the rates from the server):

- Each line's amount after its own discount and its share of the invoice discount (shared pro
  rata, each share rounded, the remainder on the largest line); the lines are made to add up to the
  document's own rounded total.
- Prices including VAT: net = round(amount ÷ (1 + rate)) to the piastre, half up; tax = amount −
  net, so the customer pays exactly the price. Excluding: tax = round(amount × rate) on top.
- The document's tax = the sum of its lines. Not registered: code `NULL`, rate 0, tax 0.
- `portion()`: a returned part of a line takes the line's stored value and tax in proportion to
  the quantity, cumulatively rounded, so returning everything gives back exactly what was charged.
