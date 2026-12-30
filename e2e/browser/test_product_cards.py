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
# In the button's place, for a medicine sold by prescription.
RX_TODAY = TODAY[:TODAY.index("<form>")] + '<p class="mz-ask mz-rx">{rx}</p></div></div></div></article>'
RX_SECTIONS = SECTIONS[:SECTIONS.index('<span class="mz-mini-stock">')] + '<span class="mz-mini-ask">{rx}</span></div></div></article>'
KINDS = {"today": (TODAY, "<s>{}</s>", ("assets/storefront.css", "assets/shop.css")),
         "sections": (SECTIONS, '<s class="mz-price-was"><bdi>{}</bdi></s>', ("sections/_base.css",))}
OUTSIDE = """() => [...document.querySelectorAll('article')].flatMap((card) => {
  const button = card.querySelector('button, .mz-rx, .mz-mini-ask'), box = card.getBoundingClientRect(), go = button.getBoundingClientRect();
  return [...card.querySelectorAll('button, .mz-rx, .mz-mini-ask, bdi, s')].filter((e) => {
    const r = e.getBoundingClientRect();
    const under = e !== button && Math.min(r.right, go.right) - Math.max(r.left, go.left) > 0.5 && Math.min(r.bottom, go.bottom) - Math.max(r.top, go.top) > 0.5;
    return r.left < box.left - 0.5 || r.right > box.right + 0.5 || under;
  }).map((e) => `${Math.round(box.width)} px: ${e.textContent.trim() || 'the button'}`) })"""


WORDS = {"ar": ("أضف", "متوفر", "ج.م", "بيتصرف بروشتة من الصيدلية"), "en": ("Add", "In stock", "EGP", "Sold at the pharmacy, with a prescription")}


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("lang", ["ar", "en"])
def test_a_long_price_and_its_button_stay_in_the_card(browser: Browser, kind, lang):
    holds(browser, KINDS[kind][0], kind, lang)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("lang", ["ar", "en"])
def test_what_a_medicine_by_prescription_says_stays_in_the_card(browser: Browser, kind, lang):
    holds(browser, {"today": RX_TODAY, "sections": RX_SECTIONS}[kind], kind, lang)


def holds(browser: Browser, card: str, kind: str, lang: str):
    _, struck, sheets = KINDS[kind]
    words = WORDS[lang]
    money = [(now, was) for now in ("99.50", "1,250.00", "125,000.00") for was in ("", "149,999.00")]
    cards = "".join(card.format(now=f"{now}\u00a0{words[2]}", was=struck.format(f"{was}\u00a0{words[2]}") if was else "", add=words[0], stock=words[1], rx=words[3])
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
