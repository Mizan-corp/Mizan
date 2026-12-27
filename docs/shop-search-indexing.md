# «يظهر في جوجل»: search engines on a shop's own site

Every shop site (`{slug}-c.allmizan.live`) used to tell search engines to stay away: the deploy
dispatcher added `X-Robots-Tag: noindex, nofollow` to every answer and answered `/robots.txt` with
`Disallow: /` before it looked at the host (SYSTEM-REVIEW R3). The API rule (ADR-016) was right for
the APIs and wrong for the shops.

Owner decision, 25 Dec 2026: one switch per site, **off by default for every existing and new
site**. Turning it on is the owner's choice, made in the Simple Studio.

## What the owner sees

- **The publish list** has a row «يظهر في جوجل» with a switch. It is never a warning and never
  counts toward «كله تمام، وفيه … تقدر تكمّلها بعدين». Off reads «لو شغّلته، جوجل يقدر يلاقي موقعك.
  وهو مقفول، اللي معاه اللينك بس اللي بيوصل له.»; on reads «جوجل يقدر يلاقي موقعك ويعرضه في نتايج
  البحث.».
- **«المحل»** (the shop card: name, logo, «شكل المتجر الجديد») has the same switch.
- On a live site, either switch is a draft: visitors and Google see the change after «انشر», and the
  status line counts it as one change until then. On a site nobody sees yet it is saved at once.

## How it is stored

- A site setting: `site_settings.value.seo = {"index": true}`. Off is the key's absence;
  `check_settings` drops `{"index": false}` and refuses any other shape.
- It travels with the header and footer (`menu.write_chrome`): a draft in the Simple record on a live
  site, the settings themselves otherwise. «انشر» refreshes every public activation's `theme`, so
  each page's snapshot carries it.
- The kit never sets it: `kit.settings_hash` and `_pristine` ignore it, and a rebuild that writes the
  header and footer again keeps the owner's `seo`.
- The advanced Studio's shared settings editor round-trips it untouched (`sharedChrome.ts`).
- Endpoint: `PUT /site/simple/google {state_token, on}` (permission `site.manage`), answering the
  publish state; `PUT /site/simple/shop` takes `google` too. Both are audited.

## What visitors and crawlers get

| Request | Switch off (default) | Switch on |
|---|---|---|
| A published page on `{slug}-c.<domain>` | `X-Robots-Tag: noindex, nofollow`, `<meta name="robots" content="noindex">` | no `X-Robots-Tag`, `<meta name="robots" content="index, follow, max-image-preview:large">` |
| A filtered or searched listing | noindex | `noindex,follow` (unchanged) |
| A visitor's own page (cart, checkout, account, repair tracking) | noindex | noindex |
| `/robots.txt` on that host | `Disallow: /` | `Allow: /` and `Sitemap: https://<host>/sitemap.xml` |
| `/sitemap.xml` on that host | 404 | the site's pages and products, below |
| Anything else on that host (forms, cart, account, 404) | noindex | noindex |
| The literal `PUBLIC_SITE_HOST` (one shared host) | noindex | noindex |
| The API hosts (`api.`, `web-api.`, `owner-api.`, `admin-api.`) | noindex, `Disallow: /` | noindex, `Disallow: /` |

`robots.txt` allows crawling only when the site has published pages and every enabled page's
activation snapshot has the switch on (so a half-published change never opens the site early).

**The sitemap** (PLAN M1-09b, `website_api/routers/public_sitemap.py`) exists exactly while `robots.txt`
allows crawling. It lists, once per language with the others as alternates:

- every page the site serves, except the visitor's own (cart, checkout, account, repair tracking) and
  the product and category pages, which show nothing without a record;
- every product a visitor can open: active, in the card policy and in the catalogue selection, with an
  address no other product shares (`cards.public_addresses`);
- every published category holding such a product, when it has a readable address
  (`cards.public_category_addresses`).

`lastmod` is when a page was last published, when a product last changed, or when one of a category's products did. One file holds at most
50,000 addresses; a longer list is cut and logged.

Where it lives:

- `deploy/server/asgi.py`: shop pattern hosts go to the website app untouched; the API hosts keep
  their noindex and robots.txt.
- `website/backend/website_api/routers/public_robots.py`: the `SiteRobots` middleware (noindex on a
  site host unless the page's route said it may be indexed) and `/robots.txt`.
- `website/backend/website_api/routers/public_pages.py`: reads `theme.seo.index` from the page's
  activation snapshot and sets the meta tag; `render.visitor_only_page` keeps the visitor's own
  pages out.

## Checking it after a deploy

```sh
curl -sI https://<slug>-c.allmizan.live/ | grep -i x-robots-tag               # off: noindex; on: nothing
curl -s  https://<slug>-c.allmizan.live/robots.txt                            # off: Disallow; on: Allow, Sitemap
curl -s  https://<slug>-c.allmizan.live/sitemap.xml | grep -c '<url>'         # off: 0 (404); on: the addresses
curl -sI https://web-api.allmizan.live/health | grep -i x-robots-tag           # always noindex
```

The Wirya proof site (`wirya-c`, `allwirya-c`) stays hidden: nothing turns the switch on for it.
