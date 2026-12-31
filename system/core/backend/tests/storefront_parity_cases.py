"""Inputs and expected output for the storefront chrome contract (ADR-020 D8).

`build()` renders every case with render.py and returns the JSON the Studio canvas test
(system/erp/frontend/src/platform/site/studio/storefrontParity.test.tsx) compares its own
TreePreview output against. tests/test_storefront_chrome.py fails when the committed
fixtures/storefront_chrome/parity.json differs from `build()`; regenerate it with
`MZ_REGEN_FIXTURES=1 python -m pytest tests/test_storefront_chrome.py`.
"""
from __future__ import annotations

import copy

WIRYA = {
    "colors": {"light": {"primary": "#00A8E8", "dark": "#00171F", "dark-foreground": "#FFFFFF",
                         "background": "#F1F5F8", "foreground": "#0D2430", "card": "#FFFFFF"}},
    "typography": {"family": "plex-arabic", "display": "cairo"}, "shape": {"radius": 14},
    "header": {
        "brand": "وريا", "brand_labels": {"en": "Wirya"},
        "links": [{"label": "الرئيسية", "labels": {"en": "Home"}, "href": "/"},
                  {"label": "المتجر", "labels": {"en": "Shop"}, "href": "/shop"},
                  {"label": "الخدمات", "labels": {"en": "Services"}, "href": "/services"},
                  {"label": "تواصل معنا", "labels": {"en": "Contact us"}, "href": "/contact"}],
        "actions": [],
        "icons": [{"icon": "whatsapp", "label": "واتساب", "labels": {"en": "WhatsApp"}, "href": "https://wa.me/201067790350"},
                  {"icon": "user", "label": "حسابي", "labels": {"en": "My account"}, "href": "/account"},
                  {"icon": "cart", "label": "السلة", "labels": {"en": "Cart"}, "href": "/cart", "badge": True}],
        "bar_links": [{"label": "لابتوبات", "href": "/category/c/11111111-1111-4111-8111-111111111111"},
                      {"label": "شاشات", "href": "/category/c/22222222-2222-4222-8222-222222222222"}],
        "search_enabled": True, "search_target": "/shop", "search_placeholder": "ابحث في المتجر",
        "search_placeholder_labels": {"en": "Search the shop"},
        "layout": "band", "surface": "dark", "sticky": True,
        "bar_cta_label": "اطلب خدمة", "bar_cta_labels": {"en": "Request a service"}, "bar_cta_href": "/services"},
    "footer": {
        "lines": [{"ar": "وريا · السويس", "en": "Wirya · Suez"}, {"ar": "هاتف وواتساب: 01067790350", "en": "Phone and WhatsApp: 01067790350"}],
        "links": [{"label": "السياسات", "labels": {"en": "Policies"}, "href": "/policies"}],
        "groups": [{"title": "المتجر", "title_labels": {"en": "Shop"},
                    "links": [{"label": "كل المنتجات", "labels": {"en": "All products"}, "href": "/shop"},
                              {"label": "السلة", "labels": {"en": "Cart"}, "href": "/cart"}]}],
        "socials": [{"icon": "whatsapp", "label": "واتساب", "href": "https://wa.me/201067790350"}],
        "surface": "dark"},
    "storefront": {"version": 1, "trust": [
        {"icon": "Truck", "title": "توصيل داخل السويس", "title_labels": {"en": "Delivery in Suez"},
         "text": "أو استلم من المحل", "text_labels": {"en": "or pick up at the shop"}},
        {"icon": "Banknote", "title": "الدفع عند الاستلام", "title_labels": {"en": "Cash on delivery"}, "text": ""}]},
}

LIGHT = copy.deepcopy(WIRYA)
LIGHT["colors"] = {"light": {"primary": "#B3261E", "dark": "#2B1416", "background": "#F6F6F4",
                             "foreground": "#2A2324", "card": "#FFFFFF"}}
LIGHT["header"]["surface"] = "default"
LIGHT["header"].pop("bar_cta_label")
LIGHT["header"].pop("bar_cta_labels")
LIGHT["header"].pop("bar_cta_href")
LIGHT["footer"]["surface"] = "default"
LIGHT["storefront"] = {"version": 1, "tabs": [
    {"icon": "home", "label": "الرئيسية", "labels": {"en": "Home"}, "href": "/"},
    {"icon": "grid", "label": "الأقسام", "labels": {"en": "Shop"}, "href": "/shop"},
    {"icon": "whatsapp", "label": "واتساب", "href": "https://wa.me/201000000000"},
    {"icon": "cart", "label": "السلة", "labels": {"en": "Cart"}, "href": "/cart"}]}


# The proof site's own chrome (owner trial sf1): no bar links of its own, the cart as its only icon,
# the pages (the account among them) in the header, WhatsApp only among the footer's socials, and
# no footer columns. The storefront derives the rest: WhatsApp and account icons, the shop's
# categories in the bar, and the footer's columns.
OWNER = copy.deepcopy(WIRYA)
OWNER["header"].pop("bar_links")
OWNER["header"]["icons"] = [{"icon": "cart", "label": "السلة", "labels": {"en": "Cart"}, "href": "/cart", "badge": True}]
OWNER["header"]["links"] = OWNER["header"]["links"] + [
    {"label": "السياسات", "labels": {"en": "Policies"}, "href": "/policies"},
    {"label": "حسابي", "labels": {"en": "My account"}, "href": "/account"}]
OWNER["footer"] = {"lines": [{"ar": "وريا · السويس — صيانة لابتوب", "en": "Wirya · Suez: laptop repair"},
                             "السبت – الخميس · الجمعة مغلق", "هاتف وواتساب: 01067790350"],
                   "links": [{"label": "الرئيسية", "labels": {"en": "Home"}, "href": "/"},
                             {"label": "السياسات", "labels": {"en": "Policies"}, "href": "/policies"}],
                   "socials": [{"icon": "whatsapp", "label": "WhatsApp", "href": "https://wa.me/201067790350"}]}
# A repair shop: its customers follow their devices, so the phone's bar has that. REPAIR_FULL also has accounts: six things
# for five places. Its footer's phone line isn't about WhatsApp, so WhatsApp keeps its own word there.
REPAIR = copy.deepcopy(WIRYA)
REPAIR["footer"]["links"].append({"label": "تتبع الصيانة", "labels": {"en": "Track a repair"}, "href": "/track"})
REPAIR_FULL = copy.deepcopy(REPAIR)
REPAIR["header"]["icons"] = [i for i in REPAIR["header"]["icons"] if i["icon"] != "user"]
REPAIR_FULL["footer"]["lines"] = [{"ar": "وريا · السويس", "en": "Wirya · Suez"}, {"ar": "تليفون: 01067790350", "en": "Phone: 01067790350"}]
CATEGORIES = [{"label": "لابتوبات", "href": "/category/c/11111111-1111-4111-8111-111111111111"},
              {"label": "إكسسوارات", "href": "/category/c/33333333-3333-4333-8333-333333333333"}]


BLOCKS = [
    {"id": "n_band0001", "type": "page_band", "settings": {},
     "content": {"ar": {"lead": "لابتوبات وقطع غيار بسعر واضح."}, "en": {"lead": "Laptops and parts at clear prices."}}},
    {"id": "n_band0002", "type": "page_band",
     "settings": {"desktop": {"size": "compact", "surface": "card", "crumbs": False}},
     "content": {"ar": {"title": "تواصل معنا"}, "en": {"title": "Contact us"}}},
    {"id": "n_band0003", "type": "page_band", "settings": {"desktop": {"surface": "primary"}},
     "content": {"ar": {"title": "الخدمات", "lead": "الفحص مجاني.", "image": "/uploads/t/x/site_image/bench.webp",
                        "image_alt": "ورشة"}}},
    {"id": "n_empty001", "type": "empty_state", "settings": {"desktop": {"icon": "Search", "search": True}},
     "content": {"ar": {"title": "مفيش نتايج", "text": "جرّب كلمة أقصر.", "primary_label": "كل المنتجات",
                        "primary_href": "/shop", "secondary_label": "تواصل معنا", "secondary_href": "/contact"},
                 "en": {"title": "No results", "text": "Try a shorter word.", "primary_label": "All products",
                        "primary_href": "/shop"}}},
    {"id": "n_empty002", "type": "empty_state", "settings": {"desktop": {"icon": "ShoppingBag"}},
     "content": {"ar": {"title": "السلة فاضية"}}},
]

CASES = [
    {"name": "dark-shop-ar", "theme": WIRYA, "lang": "ar", "page_path": "shop", "is_home": False, "cart_count": 3},
    {"name": "dark-shop-en", "theme": WIRYA, "lang": "en", "page_path": "shop", "is_home": False, "cart_count": 3},
    {"name": "dark-home-ar", "theme": WIRYA, "lang": "ar", "page_path": "home", "is_home": True, "cart_count": None},
    {"name": "light-contact-ar", "theme": LIGHT, "lang": "ar", "page_path": "contact", "is_home": False, "cart_count": 1},
    {"name": "light-contact-en", "theme": LIGHT, "lang": "en", "page_path": "contact", "is_home": False, "cart_count": 120},
    {"name": "owner-shop-ar", "theme": OWNER, "lang": "ar", "page_path": "shop", "is_home": False, "cart_count": 2,
     "categories": CATEGORIES},
    {"name": "owner-policies-en", "theme": OWNER, "lang": "en", "page_path": "policies", "is_home": False, "cart_count": None,
     "categories": CATEGORIES},
    {"name": "owner-home-ar-no-categories", "theme": OWNER, "lang": "ar", "page_path": "home", "is_home": True,
     "cart_count": None},
    {"name": "repair-track-ar", "theme": REPAIR, "lang": "ar", "page_path": "track", "is_home": False, "cart_count": None},
    {"name": "repair-full-home-en", "theme": REPAIR_FULL, "lang": "en", "page_path": "home", "is_home": True, "cart_count": 1},
]


def build() -> dict:
    from app.platform.site import render, tokens
    from app.platform.site.service import check_settings
    out = {"blocks": BLOCKS, "cases": []}
    for case in CASES:
        theme = check_settings(case["theme"])
        lang = case["lang"]
        link_lang = None if lang == "ar" else lang
        locale = {"current": lang, "default": "ar",
                  "switches": [(code, render._LOCALE_LABELS[code], f"https://x.test/site/s/{case['page_path']}" + ("" if code == "ar" else "?lang=en"))
                               for code in ("ar", "en") if code != lang]}
        counts = {"cart": case["cart_count"]} if case["cart_count"] else None
        header, footer = render._theme_chrome(theme, link_base="/site/s", locale=locale, lang=lang,
                                              brand_href="/site/s", icon_counts=counts, link_lang=link_lang,
                                              storefront=True, page_path=case["page_path"],
                                              categories=case.get("categories"))
        sf = render.storefront_of(theme)
        tabs = render._tab_bar(theme, sf, lang, "/site/s", link_lang, case["page_path"], case["is_home"], case["cart_count"])
        trust = render._trust_strip(sf, lang)
        ctx = {"title": {"ar": "المتجر", "en": "Shop"}[lang], "is_home": case["is_home"], "notice": False,
               "home_href": render._site_link("/site/s", None, link_lang),
               "search": {"action": "/site/s/shop", "placeholder": {"ar": "ابحث في المتجر", "en": "Search the shop"}[lang]}}
        token = render._PAGE_CTX.set(ctx)
        try:
            blocks = {b["id"]: render._render_node_inner(b, lang, "desktop", "/site/s", link_lang=link_lang)
                      for b in BLOCKS}
        finally:
            render._PAGE_CTX.reset(token)
        out["cases"].append({**case, "categories": case.get("categories"), "theme": theme, "locale": locale, "page_ctx": ctx,
                             "tokens": tokens.derive(theme["colors"]["light"], theme.get("shape", {}).get("radius")),
                             "header": header, "footer": footer, "tabbar": tabs, "trust": trust, "blocks": blocks})
    return out
