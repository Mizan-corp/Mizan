"""A product card on a customer's site holds its price and its button, however long the price is: at 1440 px a price of
1,250.00 pushed «أضف» over the card's edge (29 Dec 2026). The stylesheets are the site's own, read from the sources."""
from pathlib import Path

import pytest
from playwright.sync_api import Browser

SITE = Path(__file__).parents[2] / "system" / "core" / "backend" / "app" / "platform" / "site"
ICON = '<svg class="{c}" viewBox="0 0 24 24" width="20" height="20"></svg>'
# As shop_render.card_html and sections/_partials/product_card.html draw them.
TODAY = ('<article class="mz-pc"><div class="mz-pc-body"><h3 class="mz-pc-name"><a href="#">لابتوب</a></h3><div class="mz-pc-buy">'
         '<p class="mz-pc-price">{was}<bdi>{now}</bdi></p><div class="mz-pc-add"><form><button class="mz-btn mz-btn-primary">'
         + ICON.format(c="mz-sf-ic") + '<span>{add}</span></button></form></div></div></div></article>')
SECTIONS = ('<article class="mz-mini"><h3 class="mz-mini-name"><a href="#">لابتوب</a></h3><div class="mz-mini-foot"><div class="mz-mini-words">'
            '<span class="mz-price"><bdi class="mz-price-now">{now}</bdi>{was}</span><span class="mz-mini-stock">{stock}</span></div>'
            '<form class="mz-mini-add"><button class="mz-mini-go">' + ICON.format(c="mz-i") + '</button></form></div></article>')
KINDS = {"today": (TODAY, "<s>{}</s>", ("assets/storefront.css", "assets/shop.css")),
         "sections": (SECTIONS, '<s class="mz-price-was"><bdi>{}</bdi></s>', ("sections/_base.css",))}
OUTSIDE = """() => [...document.querySelectorAll('article')].flatMap((card) => {
  const box = card.getBoundingClientRect(), go = card.querySelector('button').getBoundingClientRect();
  return [...card.querySelectorAll('button, bdi, s')].filter((e) => {
    const r = e.getBoundingClientRect();
    const under = e.tagName !== 'BUTTON' && Math.min(r.right, go.right) - Math.max(r.left, go.left) > 0.5 && Math.min(r.bottom, go.bottom) - Math.max(r.top, go.top) > 0.5;
    return r.left < box.left - 0.5 || r.right > box.right + 0.5 || under;
  }).map((e) => `${Math.round(box.width)} px: ${e.textContent.trim() || 'the button'}`) })"""


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("lang", ["ar", "en"])
def test_a_long_price_and_its_button_stay_in_the_card(browser: Browser, kind, lang):
    card, struck, sheets = KINDS[kind]
    words = {"ar": ("أضف", "متوفر", "ج.م"), "en": ("Add", "In stock", "EGP")}[lang]
    money = [(now, was) for now in ("99.50", "1,250.00", "125,000.00") for was in ("", "149,999.00")]
    cards = "".join(card.format(now=f"{now}\u00a0{words[2]}", was=struck.format(f"{was}\u00a0{words[2]}") if was else "", add=words[0], stock=words[1])
                    for now, was in money)
    way, css = ("rtl" if lang == "ar" else "ltr"), "".join((SITE / s).read_text(encoding="utf-8") for s in sheets)
    # The narrowest places a card stands in: two on a phone, a row that scrolls, four beside the shop's filters.
    for screen, widths in ((390, (150, 165, 175)), (1440, (190, 210, 250, 330))):
        page = browser.new_page(viewport={"width": screen, "height": 900})
        try:
            page.set_content(f'<html lang="{lang}" dir="{way}"><style>{css}</style>'
                             + "".join(f'<div class="mz-site mz-s" style="display:grid;gap:12px;grid-template-columns:repeat(6,{w}px)">{cards}</div>' for w in widths))
            assert page.locator("article").count() == len(money) * len(widths)
            assert page.evaluate(OUTSIDE) == []
        finally:
            page.close()
