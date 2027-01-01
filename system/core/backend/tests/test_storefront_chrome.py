"""Storefront chrome, page band, empty state and derived tokens (ADR-020 Phase 1)."""
from __future__ import annotations

import copy
import json
import os
import random
import re
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parent))

import storefront_parity_cases  # noqa: E402
from app.framework.manifest import PAGE_BLOCKS, page_problems  # noqa: E402
from app.platform.site import render, tokens  # noqa: E402
from app.platform.site.service import STOREFRONT_TAB_ICONS, check_settings  # noqa: E402
from app.platform.site.storefront_css import SHOP_SOURCE, SHOP_TARGET, SOURCE, TARGET, canvas_css  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "storefront_chrome"
META = {"canonical": "https://x.test/site/s/shop", "titles": {"ar": "المتجر", "en": "Shop"},
        "languages": ["ar", "en"], "default_language": "ar"}
WIRYA = storefront_parity_cases.WIRYA


def page(*blocks) -> dict:
    return {"id": "n_root0000", "type": "section", "settings": {}, "content": {}, "children": [
        {"id": "n_cols0000", "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {}, "children": [
            {"id": "n_col00000", "type": "column", "settings": {}, "content": {}, "children": list(blocks)}]}]}


def band(**content) -> dict:
    return {"id": "n_band0000", "type": "page_band", "settings": {}, "content": {"ar": content} if content else {}}


def doc(tree, theme=WIRYA, lang="ar", **kw) -> str:
    return render.render_document(tree, META, check_settings(theme) if theme else None, lang=lang,
                                  link_base="/site/s", brand_href="/site/s", **kw)


# ---- existing sites do not change -------------------------------------------------------

def test_published_sites_render_byte_for_byte_as_before():
    """Renders recorded from origin/master (before ADR-020) for themes without `storefront`:
    the same theme and page give the same document today."""
    data = json.loads((FIXTURES / "legacy_renders.json").read_text())
    for case in data["cases"]:
        meta = {"canonical": "https://x.test/site/s/shop", "titles": {"ar": "المتجر", "en": "Shop"},
                "languages": ["ar", "en"], "default_language": "ar"}
        html = render.render_document(data["tree"], meta, case["theme"], lang=case["lang"],
                                      link_base="/site/s", brand_href="/site/s")
        assert html == case["html"], case["name"]


def test_without_opt_in_there_is_no_storefront_markup_or_css():
    theme = copy.deepcopy(WIRYA)
    theme.pop("storefront")
    html = doc(page({"id": "n_head0000", "type": "heading", "settings": {}, "content": {"ar": {"text": "x"}}}), theme)
    for needle in ("mz-sf", "mz-tabbar", "mz-trust", "--sf-", "mz-header-bar-wrap", "mz-skip"):
        assert needle not in html


# ---- tokens ------------------------------------------------------------------------------

def test_derived_tokens_meet_their_contrast_for_any_palette():
    rng = random.Random(20261223)

    def colour(lo, hi):
        return "#%02X%02X%02X" % tuple(rng.randint(lo, hi) for _ in range(3))
    for _ in range(2000):
        light = rng.random() < 0.8
        colors = {"background": colour(225, 255) if light else colour(0, 40),
                  "card": colour(235, 255) if light else colour(10, 50),
                  "foreground": colour(0, 80) if light else colour(200, 255),
                  "primary": colour(0, 255), "dark": colour(0, 255), "dark-foreground": colour(0, 255)}
        derived = tokens.derive(colors, 12)
        for fg, bg, ratio in tokens.CHECKED_PAIRS:
            assert tokens.contrast(derived[fg], derived[bg]) >= ratio, (fg, bg, colors)


def test_a_light_brand_gets_dark_text_and_a_darker_link():
    derived = tokens.derive({"primary": "#00A8E8", "card": "#FFFFFF", "background": "#F1F5F8"})
    assert derived["--sf-on-primary"] == "#111111"          # white on this cyan is 2.7:1
    assert tokens.contrast(derived["--sf-link"], "#FFFFFF") >= 4.5
    assert derived["--sf-link"] != "#00A8E8"


def test_tokens_land_in_the_document_only_with_the_opt_in():
    html = doc(page(band()))
    assert ":root{--sf-primary:#00A8E8" in html
    assert render.STOREFRONT_CSS in html


# ---- settings ----------------------------------------------------------------------------

def test_storefront_settings_are_validated():
    ok = check_settings({"storefront": {"version": 1, "tabs": [{"icon": "home", "label": "الرئيسية", "href": "/"}],
                                        "trust": [{"icon": "Truck", "title": "توصيل", "text": "داخل السويس"}]}})
    assert ok["storefront"]["tabs"][0] == {"icon": "home", "label": "الرئيسية", "href": "/"}
    bad = [{"version": 2}, {"version": 1, "extra": 1}, {"version": 1, "tabs": [{"icon": "star", "label": "x", "href": "/"}] },
           {"version": 1, "tabs": [{"icon": "home", "label": "x", "href": "javascript:alert(1)"}]},
           {"version": 1, "tabs": [{"icon": "home", "label": "x", "href": "/"}] * 6},
           {"version": 1, "trust": [{"icon": "Truck", "title": "x" * 41}]},
           {"version": 1, "trust": [{"icon": "NotAnIcon", "title": "x"}]},
           {"version": 1, "trust": [{"icon": "Truck", "title": ""}]}, "yes"]
    for value in bad:
        with pytest.raises(HTTPException):
            check_settings({"storefront": value})


def test_tab_icons_are_the_ones_the_renderer_draws():
    assert set(STOREFRONT_TAB_ICONS) == set(render._TAB_ICONS)


# ---- header, tab bar, footer ------------------------------------------------------------

def test_storefront_header_bar_is_the_shops_categories_and_the_pages_are_in_the_menu():
    html = doc(page(band()), page_path="shop")
    bar = re.search(r'<div class="mz-header-bar">.*?</div>', html).group(0)
    assert "لابتوبات" in bar and "الرئيسية" not in bar and "mz-bar-sep" not in bar
    menu = re.search(r'<details class="mz-header-menu">.*?</details>', html).group(0)
    assert '<a href="/site/s/shop" aria-current="page">المتجر</a>' in menu and "لابتوبات" in menu
    assert "mz-header-icon mz-header-icon-whatsapp" in html
    # The language stays in the main row (its short form on phones), not only in the menu.
    assert '<span class="mz-locale-short" aria-hidden="true">EN</span>' in html
    assert "mz-menu-locale" not in html.split("<body>")[1]
    assert '<summary aria-label="القائمة">' in html


def test_owner_chrome_gets_whatsapp_account_and_the_shops_categories():
    """The proof site's chrome (owner trial sf1): cart as its only icon, WhatsApp only in the footer,
    no bar links. The header still shows WhatsApp, the account and the cart, and the bar the
    categories the public route passes."""
    from storefront_parity_cases import CATEGORIES, OWNER
    html = doc(page(band()), copy.deepcopy(OWNER), page_path="shop", categories=CATEGORIES)
    icons = re.search(r'<div class="mz-header-icons">.*?</div>', html).group(0)
    assert re.findall(r'aria-label="([^"]+)"', icons) == ["واتساب", "حسابي", "السلة"]
    assert 'href="https://wa.me/201067790350"' in icons and 'href="/site/s/account"' in icons
    bar = re.search(r'<div class="mz-header-bar"><nav>.*?</nav>', html).group(0)
    assert re.findall(r">([^<>]+)</a>", bar) == ["لابتوبات", "إكسسوارات"]
    # Without categories (no category page) the bar holds only the CTA: the pages are in the menu.
    bare = doc(page(band()), copy.deepcopy(OWNER), page_path="shop")
    assert '<div class="mz-header-bar"><nav>' not in bare and "حسابي" in re.search(r'<details class="mz-header-menu">.*?</details>', bare).group(0)


def test_tab_bar_is_derived_from_the_header_with_the_cart_count():
    html = doc(page(band()), page_path="shop", cart_count=3)
    tabs = re.search(r'<nav class="mz-tabbar".*?</nav>', html).group(0)
    labels = re.findall(r"<span>([^<]+)</span>", tabs)
    assert labels == ["الرئيسية", "المتجر", "الخدمات", "السلة", "حسابي"]
    assert '<span class="mz-tabbar-count">3</span>' in tabs
    assert tabs.count('aria-current="page"') == 1 and '/site/s/shop" aria-current' in tabs
    assert '<div class="mz-sf mz-has-tabbar">' in html
    home = doc(page(band()), page_path="home", is_home=True)
    assert re.search(r'<nav class="mz-tabbar".*?<a href="/site/s/" aria-current="page">', home)


def test_a_repair_shops_tab_bar_has_following_a_device():
    from storefront_parity_cases import REPAIR, REPAIR_FULL
    def tabs(theme, **kw):
        bar = re.search(r'<nav class="mz-tabbar".*?</nav>', doc(page(band()), copy.deepcopy(theme), **kw)).group(0)
        return bar, re.findall(r"<span>([^<]+)</span>", bar)
    bar, names = tabs(REPAIR, page_path="track")
    assert names == ["الرئيسية", "المتجر", "الخدمات", "تتبع جهازك", "السلة"] and '/site/s/track" aria-current="page"' in bar
    # Six things for five places: services stays in the menu.
    assert tabs(REPAIR_FULL, lang="en")[1] == ["Home", "Shop", "Track device", "Cart", "My account"]


def test_the_footer_names_whatsapp_once():
    from storefront_parity_cases import OWNER, REPAIR_FULL
    def footer(theme):
        return doc(page(band()), copy.deepcopy(theme)).split("<footer")[1]
    named = footer(OWNER)  # the line that says its number is the link
    assert named.count("https://wa.me/") == 1 and re.search(r'<a href="https://wa\.me/201067790350"><span dir="auto">هاتف وواتساب: ', named)
    phone = footer(REPAIR_FULL)  # a phone line isn't WhatsApp's, whatever its number
    assert phone.count("https://wa.me/") == 1 and '<a href="https://wa.me/201067790350">واتساب</a>' in phone and '<span dir="auto">تليفون: ' in phone


def test_no_tab_bar_with_fewer_than_three_tabs():
    theme = copy.deepcopy(WIRYA)
    theme["header"]["icons"] = []
    theme["header"]["links"] = [{"label": "الرئيسية", "href": "/"}]
    html = doc(page(band()), theme)
    assert "mz-tabbar" not in html.split("<main")[1] and 'class="mz-sf"' in html


def test_english_page_uses_english_labels_everywhere():
    html = doc(page(band()), lang="en", page_path="shop")
    assert '<summary aria-label="Menu">' in html
    assert "<span>Shop</span>" in html and "<span>My account</span>" in html
    assert "Delivery in Suez" in html and "Skip to content" in html
    assert '<nav aria-label="Breadcrumb">' in html


def test_footer_lays_out_columns_with_headings_and_the_trust_strip():
    from storefront_parity_cases import CATEGORIES, OWNER
    html = doc(page(band()), copy.deepcopy(OWNER), categories=CATEGORIES)
    footer = re.search(r'<footer class="mz-site-footer mz-site-footer-dark">.*?</footer>', html).group(0)
    titles = re.findall(r'<span class="mz-footer-group-title">([^<]+)</span>', footer)
    assert titles == ["الأقسام", "الصفحات", "تواصل معنا"]
    shop = footer.split('الأقسام</span>')[1].split("</div>")[0]
    assert re.findall(r">([^<>]+)</a>", shop) == ["لابتوبات", "إكسسوارات", "كل المنتجات"]
    pages = footer.split('الصفحات</span>')[1].split("</div>")[0]
    assert pages.count("/site/s/policies") == 1          # each page once, header and footer merged
    contact = footer.split('تواصل معنا</span>')[1].split("</div>")[0]
    assert "الجمعة مغلق" in contact and 'href="https://wa.me/201067790350"' in contact
    assert '<b dir="auto">وريا</b>' in footer
    # The owner's own groups replace the derived shop column.
    own = doc(page(band()))
    assert re.findall(r'<span class="mz-footer-group-title">([^<]+)</span>', own)[:1] == ["المتجر"]
    trust = re.search(r'<section class="mz-trust".*?</section>', own).group(0)
    assert trust.count("<li>") == 2 and "توصيل داخل السويس" in trust
    assert own.index("mz-trust") < own.index("<footer")


def test_only_the_tracking_page_carries_its_styles():
    track = {"id": "n_trk00001", "type": "maintenance_track", "settings": {}, "content": {"ar": {}}}
    assert ".mz-track-hint{" in doc(page(track), track={"post_base": "/track/s/t"}) and ".mz-track-hint{" not in doc(page(band()))


def test_a_site_built_before_calls_the_tracking_code_by_its_name():
    theme = copy.deepcopy(WIRYA)
    theme["storefront"]["trust"] = [{"icon": "Wrench", "title": "تتبع جهازك", "text": "برقم التذكرة من الموقع", "title_labels": {"ar": "تتبع جهازك", "en": "Track your device"},
                                     "text_labels": {"ar": "برقم التذكرة من الموقع", "en": "With your ticket code on the site"}}]
    for lang, said in (("ar", "بكود التتبع من الموقع"), ("en", "With your tracking code on the site")):
        strip = re.search(r'<section class="mz-trust".*?</section>', doc(page(band()), theme, lang=lang)).group(0)
        assert f'<span dir="auto">{said}</span>' in strip


# ---- page_band and empty_state ------------------------------------------------------------

def test_new_blocks_are_declared_and_validated():
    assert {"page_band", "empty_state"} <= set(PAGE_BLOCKS)
    assert not page_problems(page(band(title="x", lead="y", image="/uploads/a.webp")))
    assert page_problems(page(band(title="x" * 121)))
    assert page_problems(page(band(image="javascript:x")))
    bad_icon = {"id": "n_empt0000", "type": "empty_state", "settings": {"desktop": {"icon": "Nope"}},
                "content": {"ar": {"title": "x"}}}
    assert page_problems(page(bad_icon))


def test_page_band_takes_the_page_title_and_draws_crumbs():
    html = doc(page(band(lead="لابتوبات وقطع")))
    section = re.search(r'<section class="mz-band mz-band-dark">.*?</section>', html).group(0)
    assert '<h1 dir="auto">المتجر</h1>' in section
    assert '<li><a href="/site/s">الرئيسية</a></li><li><span aria-current="page" dir="auto">المتجر</span></li>' in section
    assert '<p class="mz-band-lead" dir="auto">لابتوبات وقطع</p>' in section
    assert html.count("<h1") == 1


def test_page_band_on_home_has_no_crumbs_and_hides_without_any_title():
    assert "mz-crumbs" not in doc(page(band()), is_home=True).split("<body>")[1]
    bare = render.render_page(page(band()), lang="ar")
    assert "mz-band" not in bare                         # no page title known, nothing to say


def test_page_band_variants():
    node = {"id": "n_band0000", "type": "page_band",
            "settings": {"desktop": {"size": "compact", "surface": "card", "crumbs": False}},
            "content": {"ar": {"title": "تواصل", "image": "/uploads/x.webp", "image_alt": "المحل"}}}
    html = doc(page(node))
    assert '<section class="mz-band mz-band-card mz-band-compact mz-band-has-photo">' in html
    assert '<img src="/uploads/x.webp" alt="المحل"' in html and "mz-crumbs" not in html.split("<body>")[1]


def test_empty_state_with_search_links_and_language():
    node = {"id": "n_empt0000", "type": "empty_state", "settings": {"desktop": {"icon": "Search", "search": True}},
            "content": {"en": {"title": "No results", "text": "Try again.", "primary_label": "All products",
                               "primary_href": "/shop"}}}
    html = doc(page(node), lang="en")
    box = re.search(r'<div class="mz-empty">.*?</div></div>', html).group(0)
    assert "<h2" in box and '<form class="mz-empty-search" role="search" action="/site/s/shop"' in box
    assert '<input type="hidden" name="lang" value="en">' in box
    assert '<a class="mz-empty-primary" href="/site/s/shop?lang=en">All products</a>' in box
    assert "<h1" in doc(page(node), lang="en", notice=True).split('<div class="mz-empty">')[1]


def test_storefront_css_is_inlined_for_the_new_blocks_even_without_the_opt_in():
    theme = copy.deepcopy(WIRYA)
    theme.pop("storefront")
    html = doc(page(band(title="x")), theme)
    assert render.STOREFRONT_CSS in html and "mz-sf" not in html.split("<body>")[1]


# ---- budgets, canvas copy and the parity contract ---------------------------------------

def test_budgets():
    assert len(render.STOREFRONT_CSS) <= 16_000
    html = doc(page(band()), page_path="shop", cart_count=2)
    assert "<script" not in html
    assert len(html.encode()) <= 60_000


def test_arabic_typography_rules_in_the_stylesheet():
    css = SOURCE.read_text()
    assert "letter-spacing:0" in css and "letter-spacing:." not in css and "letter-spacing:-" not in css
    for rule in re.findall(r"line-height:([0-9.]+)", css):
        assert float(rule) >= 1.3
    assert "left:" not in css.replace("inset-inline", "") and "right:" not in css.replace("inset-inline", "")


def test_canvas_stylesheets_are_generated_from_the_public_ones():
    assert TARGET.read_text(encoding="utf-8") == canvas_css(SOURCE.read_text(encoding="utf-8")), \
        "run: python -m app.platform.site.storefront_css"
    assert SHOP_TARGET.read_text(encoding="utf-8") == canvas_css(SHOP_SOURCE.read_text(encoding="utf-8"), "shop.css"), \
        "run: python -m app.platform.site.storefront_css"
    generated = TARGET.read_text()
    assert "@media (max-width" not in generated and "@container (max-width:768px)" in generated
    assert "position:fixed" not in generated


def test_parity_fixture_is_current():
    path = FIXTURES / "parity.json"
    built = json.dumps(storefront_parity_cases.build(), ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if os.environ.get("MZ_REGEN_FIXTURES"):
        path.write_text(built, encoding="utf-8")
    assert path.read_text(encoding="utf-8") == built, "MZ_REGEN_FIXTURES=1 pytest tests/test_storefront_chrome.py"


def test_a_site_that_follows_the_workspace_keeps_its_storefront_opt_in():
    from app.platform.site.service import _merge_site_settings
    merged = _merge_site_settings({"colors": {"light": {"primary": "#123456"}}, "header": {"brand": "W"}},
                                  {"follow_workspace": True, "storefront": {"version": 1}})
    assert merged["storefront"] == {"version": 1}
    assert "storefront" not in _merge_site_settings({"header": {"brand": "W"}}, {"follow_workspace": True})
