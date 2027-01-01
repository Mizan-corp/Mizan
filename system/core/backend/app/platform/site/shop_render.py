"""The shop's blocks drawn (ADR-020 P2-D3): the product card, the listing, the product page, the
rail, the category tiles and the home hero.

render._render_node_inner hands each of these block types here. The records come from the page
context (render_document(shop=...), filled by platform/site/storefront/shop.py); without them, in
the Studio, a preview or an export, a block draws an inert sample, and on the public site a block
whose records could not be read draws nothing.

Everything is plain HTML: the filters are one GET form, the gallery is a scroll-snap track with
anchors, the phone filter sheet is a <details>, and the sticky buy bar's button submits the page's
buy form through the `form` attribute. No script.
"""
from __future__ import annotations

import json
import re
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation
from urllib.parse import quote, urlencode

from app.framework import rich_text
from app.framework.storefront_values import money_display
from app.platform.settings.countries import money
from app.platform.site import render as R
from app.platform.site.simple import kit

SHOP_TYPES = ("product_listing", "product_detail", "product_rail", "category_tiles", "shop_hero")
MONEY = "mizan.money.experimental.v0"

_COPY = {
    "in_stock": ("متوفر", "In stock"),
    "on_order": ("متاح بالطلب", "Available to order"),
    "out_of_stock": ("مش متوفر دلوقتي", "Out of stock"),
    "add": ("أضف", "Add"),
    "add_to_cart": ("أضف للسلة", "Add to cart"),
    "add_named": ("أضف للسلة: ", "Add to cart: "),
    "buy_now": ("اشتري دلوقتي", "Buy now"),
    "buy_now_named": ("اشتري دلوقتي: ", "Buy now: "),
    "policies": ("السياسات", "Policies"),
    "share": ("شارك", "Share"),
    "share_named": ("شارك المنتج", "Share this product"),
    "copy_link": ("انسخ الرابط", "Copy the link"),
    "link_copied": ("اتنسخ الرابط", "Link copied"),
    "ask": ("اسأل", "Ask"),
    "ask_back": ("عايز أعرف إمتى يتوفر: ", "When will this be back: "),
    "ask_back_label": ("اسأل عن التوفر على واتساب", "Ask on WhatsApp when it is back"),
    "unavailable": ("مش متوفر", "Unavailable"),
    "ask_price": ("اسأل عن السعر", "Ask for the price"),
    "by_prescription": R.BY_PRESCRIPTION,
    "ask_price_text": ("عايز أعرف سعر: ", "How much is: "),
    "save": ("احفظ في المفضلة", "Save to wishlist"),
    "saved": ("محفوظ في المفضلة", "Saved to your wishlist"),
    "order_wa": ("اطلب على واتساب", "Order on WhatsApp"),
    "order_wa_text": ("عايز أطلب: {name} - السعر {price}\n{url}", "I would like to order: {name} ({price})\n{url}"),
    "qty": ("الكمية", "Quantity"),
    "filters": ("الفلاتر", "Filters"),
    "filter_sort": ("فلترة وترتيب", "Filter & sort"),
    "price": ("السعر", "Price"),
    "from": ("من", "From"),
    "to": ("إلى", "To"),
    "brand": ("الماركة", "Brand"),
    "categories": ("الأقسام", "Categories"),
    "all": ("الكل", "All"),
    "availability": ("التوفر", "Availability"),
    "in_stock_only": ("خبّي اللي مش متوفر", "Hide out of stock"),
    "apply": ("تطبيق", "Apply"),
    "reset": ("إعادة ضبط", "Reset"),
    "clear_all": ("مسح الكل", "Clear all"),
    "remove": ("إزالة", "Remove"),
    "search_results": ("ابحث في المنتجات", "Search products"),
    "search_in": ("ابحث في {name}", "Search in {name}"),
    "search": ("ابحث", "Search"),
    "sort": ("الترتيب", "Sort"),
    "sort_new": ("الأحدث", "Newest"),
    "sort_price_asc": ("السعر: من الأقل", "Price: low to high"),
    "sort_price_desc": ("السعر: من الأعلى", "Price: high to low"),
    "sort_name": ("الاسم", "Name"),
    "count_one": ("منتج واحد", "1 product"),
    "count_two": ("منتجين", "2 products"),
    "count_few": ("{n} منتجات", "{n} products"),
    "count_many": ("{n} منتج", "{n} products"),
    "page_of": ("صفحة {p} من {n}", "page {p} of {n}"),
    "pages": ("الصفحات", "Pages"),
    "prev": ("الصفحة السابقة", "Previous page"),
    "next": ("الصفحة التالية", "Next page"),
    "no_results": ("مفيش نتايج لـ «{q}»", "No results for “{q}”"),
    "no_results_line": ("جرّب كلمة تانية، أو ابعتلنا اللي بتدور عليه وهنشوفهولك.",
                        "Try another word, or send us what you are looking for and we will find it."),
    "no_match": ("مفيش منتجات بالاختيارات دي", "No products match these choices"),
    "no_match_line": ("شيل فلتر أو أكتر وجرّب تاني.", "Remove a filter or two and try again."),
    "clear_search": ("امسح البحث", "Clear the search"),
    "ask_wa": ("اسأل على واتساب", "Ask on WhatsApp"),
    "ask_query": ("بدوّر على: {q}", "I am looking for: {q}"),
    "empty_catalogue": ("لسه مفيش منتجات هنا.", "No products here yet."),
    "see_all": ("عرض الكل", "See all"),
    "starts_from": ("تبدأ من", "From"),
    "whole_shop": ("كل المنتجات", "All products"),
    "shop": ("المتجر", "Shop"),
    "home": ("الرئيسية", "Home"),
    "crumbs": ("مسار الصفحة", "Breadcrumb"),
    "photo": ("صورة", "Photo"),
    "specs": ("المواصفات", "Specifications"),
    "description": ("الوصف", "Description"),
    "related": ("منتجات مشابهة", "Similar products"),
    "delivery_box": ("التوصيل والدفع", "Delivery and payment"),
    "free_delivery": ("مجاني", "Free"),
    "pickup": ("أو استلم من المحل", "Or pick it up at the shop"),
    "cod": ("الدفع عند الاستلام", "Pay on delivery"),
    "sample_note": ("منتجات للتجربة. الموقع المنشور بيعرض منتجاتك اللي على الموقع.",
                    "Sample products. The published site shows your products that are on the site."),
    "sample_name": ("منتج للتجربة", "Sample product"),
    "sample_brand": ("ماركة", "Brand"),
    "sample_category": ("قسم للتجربة", "Sample category"),
    "badge_off": ("خصم {n}٪", "{n}% off"),
}

_GLYPHS = {
    "heart": R._HEADER_ICONS["heart"],
    "cart_plus": ('<circle cx="8" cy="21" r="1"/><circle cx="19" cy="21" r="1"/>'
                  '<path d="M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43H5.12"/>'
                  '<path d="M13 6v4M11 8h4"/>'),
    "whatsapp": R._HEADER_ICONS["whatsapp"],
    "phone": R._HEADER_ICONS["phone"],
    "search": R._HEADER_ICONS["search"],
    "sliders": ('<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/>'
                '<circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>'),
    "x": '<path d="M18 6 6 18M6 6l12 12"/>',
    "chev_start": '<path d="m9 18 6-6-6-6"/>',
    "chev_end": '<path d="m15 18-6-6 6-6"/>',
    "truck": R._ICON_MARKUP["Truck"],
    "store": R._ICON_MARKUP["Building2"],
    "cash": R._ICON_MARKUP["Banknote"],
    "check": R._ICON_MARKUP["Check"],
    "pin": R._ICON_MARKUP["MapPin"],
    "box": R._ICON_MARKUP["Package"],
    "arrow": '<path d="M19 12H5"/><path d="m12 19-7-7 7-7"/>',
    "shield": R._ICON_MARKUP["ShieldCheck"],
    "returns": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    "share": ('<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/>'
              '<path d="m8.59 13.51 6.83 3.98M15.41 6.51l-6.82 3.98"/>'),
}

_LATIN_RUN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+/×″\"'-]*(?:[ ,][A-Za-z0-9][A-Za-z0-9.+/×″\"'-]*)*")


def _t(lang: str, key: str, **kw) -> str:
    ar, en = _COPY[key]
    text = ar if str(lang).split("-")[0] == "ar" else en
    return text.format(**kw) if kw else text


def _g(name: str, cls: str = "mz-sf-ic") -> str:
    return (f'<svg class="{cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{_GLYPHS[name]}</svg>')


def _ctx() -> dict:
    return R._PAGE_CTX.get() or {}


def name_html(text: str, lang: str) -> str:
    """A product name, escaped, with each Latin or number run isolated so «i7-13645HX» never
    splits and an Arabic line keeps its order."""
    text = text if isinstance(text, str) else ""
    if str(lang).split("-")[0] != "ar":
        return R._esc(text)
    out, last = [], 0
    for m in _LATIN_RUN.finditer(text):
        out.append(R._esc(text[last:m.start()]))
        out.append("<bdi>" + R._esc(re.sub(r"(?<=\w)-(?=\w)", "\u2011", m.group(0))) + "</bdi>")
        last = m.end()
    out.append(R._esc(text[last:]))
    return "".join(out)


def _money(value, lang: str) -> str:
    try:
        return money_display(value, lang)
    except Exception:
        return ""


def _amount(value) -> Decimal | None:
    try:
        return Decimal(value["amount"]) if isinstance(value, dict) else None
    except (InvalidOperation, KeyError, TypeError):
        return None


def _count_text(n: int, lang: str) -> str:
    if str(lang).split("-")[0] != "ar":
        return _t(lang, "count_one") if n == 1 else _t(lang, "count_many", n=n)
    if n == 1:
        return _t(lang, "count_one")
    if n == 2:
        return _t(lang, "count_two")
    if 3 <= n <= 10:
        return _t(lang, "count_few", n=n)
    return _t(lang, "count_many", n=n)


def _link(href: str) -> str:
    ctx = _ctx()
    return R._site_link(href, ctx.get("link_base"), ctx.get("link_lang"))


def _wa(text: str) -> str | None:
    base = _ctx().get("whatsapp")
    if not isinstance(base, str) or not base:
        return None
    return base.split("?", 1)[0] + "?text=" + quote(text, safe="")


def _product_href(p: dict) -> str | None:
    shop = _ctx().get("shop")
    slug = p.get("slug")
    if not isinstance(shop, dict) or not shop.get("product_page") or not isinstance(slug, str) or not slug:
        return None
    return _link("/product/" + slug)


def _honeypot() -> str:
    return ('<div class="mz-form-hp" aria-hidden="true"><label>Website'
            '<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>')


def _shop() -> dict | None:
    shop = _ctx().get("shop")
    return shop if isinstance(shop, dict) else None


# ---------------------------------------------------------------- the card (B8)

def _avail_html(state, lang: str, cls: str = "mz-av") -> str:
    if state not in ("in_stock", "on_order", "out_of_stock"):
        return ""
    tone = {"in_stock": "in", "on_order": "order", "out_of_stock": "out"}[state]
    return f'<span class="{cls} mz-av-{tone}"><span class="mz-av-dot"></span>{R._esc(_t(lang, state))}</span>'


def _heart(p: dict, lang: str) -> str:
    ctx = _ctx()
    account = ctx.get("account") if isinstance(ctx.get("account"), dict) else None
    shop = _shop()
    pid = p.get("id")
    label = R._esc(_t(lang, "save"))
    icon = _g("heart")
    if shop is None or shop.get("preview") or not isinstance(pid, str):
        return f'<span class="mz-pc-wish"><button type="button" disabled aria-label="{label}">{icon}</button></span>'
    wished = pid in (shop.get("wished") or [])
    if account and account.get("state") == "signed_in":
        base = str(account.get("post_base") or "").rstrip("/")
        action = "remove" if wished else "add"
        pressed = "true" if wished else "false"
        aria = R._esc(_t(lang, "saved")) if wished else label
        return (f'<form class="mz-pc-wish" method="post" action="{R._esc(base)}/wishlist/{action}?lang={R._esc(lang)}">'
                f'<input type="hidden" name="product" value="{R._esc(pid)}">{_honeypot()}'
                f'<button type="submit" aria-pressed="{pressed}" aria-label="{aria}">{icon}</button></form>')
    href = shop.get("account_href")
    if isinstance(href, str) and href.startswith("/"):
        return f'<a class="mz-pc-wish" href="{R._esc(_link(href))}" aria-label="{label}">{icon}</a>'
    return ""


def _add_control(p: dict, lang: str, *, big: bool = False, form_id: str | None = None, qty: bool = False) -> str:
    """The add button: a form posting to the cart, an inert button off the public site, or for a
    product out of stock or with no price, a WhatsApp question when the shop has WhatsApp. With no
    WhatsApp a sold-out card has no button: the line under its price already says so."""
    ctx = _ctx()
    name = p.get("name") or ""
    if p.get("by_prescription"):
        return f'<p class="mz-ask mz-rx">{R._esc(_t(lang, "by_prescription"))}</p>'
    if p.get("availability") == "out_of_stock":
        wa = _wa(_t(lang, "ask_back") + name)
        if wa:
            label = _t(lang, "ask_back_label") if big else _t(lang, "ask")
            return (f'<a class="mz-btn mz-btn-line" href="{R._esc(wa)}" aria-label="{R._esc(_t(lang, "ask_back_label"))}">'
                    f'{_g("whatsapp")}<span>{R._esc(label)}</span></a>')
        if not big:
            return ""
        return (f'<button class="mz-btn mz-btn-line" type="button" disabled>'
                f'<span>{R._esc(_t(lang, "unavailable"))}</span></button>')
    if p.get("ask_price"):
        wa, label = _wa(_t(lang, "ask_price_text") + name), R._esc(_t(lang, "ask_price"))
        if wa:
            return f'<a class="mz-btn mz-btn-line mz-ask" href="{R._esc(wa)}">{_g("whatsapp")}<span>{label}</span></a>'
        return f'<p class="mz-ask">{label}</p>'
    label = _t(lang, "add_to_cart") if big else _t(lang, "add")
    aria = R._esc(_t(lang, "add_named") + name)
    button = (f'<button class="mz-btn mz-btn-primary" type="submit" aria-label="{aria}">'
              f'{_g("cart_plus")}<span>{R._esc(label)}</span></button>')
    base = ctx.get("cart_add_base")
    pid = p.get("id")
    if _shop() is None or not isinstance(base, str) or not base or not isinstance(pid, str):
        qty_html = ""
        if qty:
            qty_html = (f'<label class="mz-sr">{R._esc(_t(lang, "qty"))}<select class="mz-in" disabled>'
                        '<option>1</option></select></label>')
        return qty_html + button.replace('type="submit"', 'type="button" disabled')
    qty_html = ""
    if qty:
        opts = "".join(f"<option>{i}</option>" for i in range(1, 11))
        qid = f"{form_id}-qty" if form_id else "mz-qty"
        qty_html = (f'<label class="mz-sr" for="{R._esc(qid)}">{R._esc(_t(lang, "qty"))}</label>'
                    f'<select class="mz-in mz-qty" id="{R._esc(qid)}" name="qty">{opts}</select>')
    fid = f' id="{R._esc(form_id)}"' if form_id else ""
    return (f'<form class="mz-addform"{fid} method="post" action="{R._esc(base.rstrip("/"))}?lang={R._esc(lang)}">'
            f'<input type="hidden" name="product" value="{R._esc(pid)}">{_honeypot()}{qty_html}{button}</form>')


# How wide each product photo's box is drawn (assets/shop.css), measured from 340 to 1920 px: a card's
# in a rail and in the listing beside its filters, the product page's, its thumbnails and the
# cart line's. When one of those layouts changes, so does its line here.
RAIL_SIZES = "(max-width:768px) calc(35.2vw - 24px), (max-width:1200px) calc(20vw - 30px), 210px"
GRID_SIZES = ("(max-width:768px) calc(40vw - 31px), (max-width:1024px) calc(26.7vw - 36px), "
              "(max-width:1200px) calc(20vw - 83px), 157px")
PLAIN_GRID_SIZES = ("(max-width:768px) calc(40vw - 31px), (max-width:1024px) calc(26.7vw - 36px), "
                    "(max-width:1200px) calc(20vw - 30px), 210px")
# A category's photo: on a card of «تسوّق بالفئة», on a tile of the home page.
CARD_PHOTO_SIZES = "(max-width:768px) calc(45vw - 34px), 312px"
TILE_PHOTO_SIZES = "(max-width:768px) 40vw, 260px"
PRODUCT_SIZES = "(max-width:768px) calc(84vw - 54px), (max-width:1200px) calc(44vw - 57px), 472px"


def _photo(src: str, alt: str, sizes: str, box: str, after: str, narrowest: float = 0.0) -> str:
    """A product photo contained in its box, offered at its widths when the pipeline knows it."""
    from app.platform.site.photos import contained, photo_html

    facts = (_ctx().get("photos") or {}).get(src)
    if facts and facts.get("height"):
        sizes = contained(sizes, facts, narrowest)
    return photo_html(R._esc(src), facts, sizes=sizes, alt=alt, box=box, after=after)


# What a category is, from its name: the page icon, the words that name it, and those that may stand beside them.
_CATEGORY_ICONS = (
    ("Laptop", "لابتوب لابتوبات laptop laptops", ""),
    ("Smartphone", "موبايل موبايلات هاتف هواتف smartphone smartphones", "محمول محموله ذكي ذكيه"),
    ("Headphones", "سماعه سماعات headphone headphones headset headsets earphones earbuds", "بلوتوث لاسلكيه bluetooth wireless"),
    ("Camera", "كاميرا كاميرات camera cameras", "مراقبه security surveillance"),
    ("Monitor", "شاشه شاشات monitor monitors", "كمبيوتر computer pc"),
    ("Keyboard", "كيبورد كيبوردات keyboard keyboards", "كمبيوتر computer pc"),
    ("Cpu", "بروسيسور بروسيسورات processor processors cpu cpus", "كمبيوتر computer pc"),
    ("MemoryStick", "رام رامات ram rams", "كمبيوتر computer pc"),
    ("Network", "راوتر راوترات router routers", "لاسلكيه wireless"),
    ("BatteryCharging", "بطاريه بطاريات battery batteries", ""),
    ("PlugZap", "شاحن شواحن charger chargers", ""),
    ("Fan", "مروحه مراوح fan fans", "تبريد cooling"),
    ("BookOpen", "كتاب كتب book books", ""),
)
_ANY_CATEGORY = frozenset("جديد جديده مستعمل مستعمله اصلي اصليه اجهزه new used original and".split())
_SAME_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ـ": None})


def category_icon(name: str) -> str:
    """The icon a category without a photo is drawn with. One word that says something else («شنط لابتوب», "phone screens"),
    or none that says enough, and it is the plain box: an icon never guesses."""
    words = re.findall(r"[^\W\d_]+", re.sub(r"[\u064B-\u0652]", "", str(name)).lower().translate(_SAME_LETTERS))
    for icon, named, beside in _CATEGORY_ICONS:
        known, may = set(named.split()), set(beside.split()) | _ANY_CATEGORY
        bare = [next((w for w in (word, word.removeprefix("ال"), word.removeprefix("و"), word.removeprefix("وال")) if w in known | may), None)
                for word in words]
        if None not in bare and known & set(bare):
            return icon
    return "Package"


def category_plate(image, sizes: str, eager: bool = False) -> str:
    """A category's photo, or a quiet icon in its place. The name is beside it, so the photo says nothing twice."""
    if not isinstance(image, dict):
        return R._icon_svg("Package")
    return _photo(image["src"], "", sizes, "", f' loading="{"eager" if eager else "lazy"}" decoding="async"')


def card_html(p: dict, lang: str, eager: bool = False, sizes: str = RAIL_SIZES) -> str:
    name = p.get("name") or ""
    out = p.get("availability") == "out_of_stock"
    img = p.get("image") if isinstance(p.get("image"), dict) else None
    plate = (_photo(img["src"], R._esc(img.get("alt") or name), sizes, ' width="240" height="240"',
                    f' loading="{"eager" if eager else "lazy"}" decoding="async"') if img
             else f'<span class="mz-pc-noimg">{R._icon_svg("Package")}</span>')
    now, was = _amount(p.get("price")), _amount(p.get("compare_at"))
    badge = ""
    if now is not None and was and was > now:
        pct = int(((was - now) / was * 100).to_integral_value())
        if pct >= 1:
            badge = f'<span class="mz-pc-badge">{R._esc(_t(lang, "badge_off", n=pct))}</span>'
    tag = f'<span class="mz-pc-tag" dir="auto">{R._esc(p["tag"])}</span>' if p.get("tag") else ""
    href = _product_href(p)
    title = (f'<a href="{R._esc(href)}">{name_html(name, lang)}</a>' if href
             else f'<span>{name_html(name, lang)}</span>')
    brand = f'<p class="mz-pc-brand" dir="auto">{R._esc(p["brand"])}</p>' if p.get("brand") else ""
    specs = (f'<p class="mz-pc-specs" dir="ltr" title="{R._esc(p["specs"])}">{R._esc(p["specs"])}</p>'
             if p.get("specs") else "")
    price = ""
    if now is not None:
        price = ('<p class="mz-pc-price">' + (f'<s>{R._esc(_money(p["compare_at"], lang))}</s>' if badge else "")
                 + f'<bdi>{R._esc(_money(p["price"], lang))}</bdi></p>')
    stock = _avail_html(p.get("availability"), lang)
    return (f'<article class="mz-pc{" mz-pc-out" if out else ""}"><div class="mz-pc-plate">{badge}{plate}{tag}</div>'
            f'{_heart(p, lang)}<div class="mz-pc-body">{brand}<h3 class="mz-pc-name">{title}</h3>{specs}'
            f'<div class="mz-pc-buy">{price}<div class="mz-pc-add">{_add_control(p, lang)}</div></div>'
            + (f'<p class="mz-pc-stock">{stock}</p>' if stock else "") + '</div></article>')


def _sample_cards(lang: str, n: int = 4) -> list[dict]:
    prices = ("1250", "3400", "780", "12500", "560", "2100", "990", "4300")
    states = ("in_stock", "in_stock", "on_order", "out_of_stock")
    return [{"id": None, "slug": None, "name": f"{_t(lang, 'sample_name')} {i + 1}", "brand": _t(lang, "sample_brand"),
             "specs": "16 GB · 512 GB SSD", "price": {"schema": MONEY, "amount": prices[i % 8] + ".00", "currency": "EGP"},
             "compare_at": ({"schema": MONEY, "amount": "1500.00", "currency": "EGP"} if i == 0 else None),
             "image": None, "availability": states[i % 4]} for i in range(n)]


def _cart_notices(items: list) -> str:
    """The cart's answer to an add made from this block: the refusal once, the confirmation
    beside nothing but the block that holds the product."""
    ctx = _ctx()
    cart = ctx.get("cart")
    if not isinstance(cart, dict):
        return ""
    lang = ctx.get("lang") or "ar"
    out = ""
    added = cart.get("added")
    if added and any(isinstance(p, dict) and p.get("id") == added for p in items):
        out += R._added_notice(cart, added, lang, ctx.get("link_base"), ctx.get("link_lang"))
    if cart.get("error") in ("stock", "price", "prescription") and not ctx.get("_stock_said"):
        ctx["_stock_said"] = True
        out += R._cart_notice(cart, lang, "stock")
    return out


# ---------------------------------------------------------------- the listing (B9)

def _query_items(query) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    if query is None:
        return items
    if query.q:
        items.append(("q", query.q))
    # A brand or category by its readable word when it has one (catalog.facet_slug), else its id.
    words = getattr(query, "slugs", None) or {}
    items += [("cat", words.get(("cat", str(c)), str(c))) for c in query.categories]
    items += [("brand", words.get(("brand", str(b)), str(b))) for b in query.brands]
    if query.price_min is not None:
        items.append(("min", format(query.price_min, "f")))
    if query.price_max is not None:
        items.append(("max", format(query.price_max, "f")))
    if query.in_stock:
        items.append(("stock", "1"))
    if query.sort and query.sort != "new":
        items.append(("sort", query.sort))
    return items


def _qs(items: list[tuple[str, str]], page: int | None = None) -> str:
    lang = _ctx().get("link_lang")
    out = list(items) + ([("p", str(page))] if page and page > 1 else []) + ([("lang", lang)] if lang else [])
    return "?" + urlencode(out) if out else "?"


def _hidden(items: list[tuple[str, str]], skip: tuple[str, ...]) -> str:
    lang = _ctx().get("link_lang")
    rows = [(k, v) for k, v in items if k not in skip] + ([("lang", lang)] if lang else [])
    return "".join(f'<input type="hidden" name="{R._esc(k)}" value="{R._esc(v)}">' for k, v in rows)


# A category with fewer products than this has no search of its own: they are all in view, or nearly.
SEARCH_FROM = 8


def _choices(data: dict) -> set[str]:
    """The filters that would change this list, or that the visitor already set: `brand`, `cat`, `price`, `stock`."""
    query, facets, total = data.get("query"), data.get("facets") or {}, int(data.get("total") or 0)
    out = set()
    for key, values, chosen in (("brand", facets.get("brands"), query and query.brands), ("cat", facets.get("categories"), query and query.categories)):
        if values and (chosen or any(int(v["count"]) < total for v in values)):
            out.add(key)
    price = facets.get("price") if data.get("show_price", True) else None
    if price and (Decimal(price["min"]) < Decimal(price["max"])
                  or query and (query.price_min is not None or query.price_max is not None)):
        out.add("price")
    if data.get("show_availability") and (facets.get("out_of_stock", True) or query and query.in_stock):
        out.add("stock")
    return out


def _filters_form(data: dict, lang: str, suffix: str, live: bool, sort_select: bool, choices: set[str]) -> str:
    query = data.get("query")
    items = _query_items(query)
    facets = data.get("facets") or {}
    dis = "" if live else " disabled"
    parts = [f'<form class="mz-filters" method="get" action="">'
             + _hidden(items, ("cat", "brand", "min", "max", "stock", "sort") if sort_select else ("cat", "brand", "min", "max", "stock"))]
    if sort_select:
        parts.append(f'<div class="mz-fld"><label class="mz-lbl" for="mz-sort-{suffix}">{R._esc(_t(lang, "sort"))}</label>'
                     + _sort_select(query, lang, f"mz-sort-{suffix}", live) + '</div>')
    price = facets.get("price")
    if "price" in choices:
        pmin = format(query.price_min, "f") if query and query.price_min is not None else ""
        pmax = format(query.price_max, "f") if query and query.price_max is not None else ""
        # In whole pounds, outwards: typed as they are, they hide no product.
        low, high = (Decimal(price[k]).to_integral_value(way) for k, way in (("min", ROUND_FLOOR), ("max", ROUND_CEILING)))
        cur = R._esc(money.symbol(price["currency"], lang) if price.get("currency") else "")
        parts.append(f'<fieldset><legend>{R._esc(_t(lang, "price"))} <small>{cur}</small></legend><div class="mz-range">'
                     f'<label class="mz-fld"><span class="mz-hint">{R._esc(_t(lang, "from"))}</span>'
                     f'<input class="mz-in" name="min" inputmode="numeric" dir="ltr" value="{R._esc(pmin)}" '
                     f'placeholder="{low:f}"{dis}></label>'
                     f'<label class="mz-fld"><span class="mz-hint">{R._esc(_t(lang, "to"))}</span>'
                     f'<input class="mz-in" name="max" inputmode="numeric" dir="ltr" value="{R._esc(pmax)}" '
                     f'placeholder="{high:f}"{dis}></label></div></fieldset>')
    for key, label, values, chosen in (
            ("brand", "brand", facets.get("brands") or [], {str(b) for b in (query.brands if query else [])}),
            ("cat", "categories", facets.get("categories") or [], {str(c) for c in (query.categories if query else [])})):
        if key not in choices:
            continue
        rows = "".join(
            f'<label class="mz-chk"><input type="checkbox" name="{key}" value="{R._esc(v.get("slug") or v["id"])}"'
            f'{" checked" if v["id"] in chosen else ""}{dis}><bdi>{R._esc(v["name"])}</bdi>'
            f'<span class="mz-n">{int(v["count"])}</span></label>' for v in values[:24])
        parts.append(f'<fieldset><legend>{R._esc(_t(lang, label))}</legend>{rows}</fieldset>')
    if "stock" in choices:
        on = " checked" if query and query.in_stock else ""
        parts.append(f'<fieldset><legend>{R._esc(_t(lang, "availability"))}</legend>'
                     f'<label class="mz-chk"><input type="checkbox" name="stock" value="1"{on}{dis}>'
                     f'{R._esc(_t(lang, "in_stock_only"))}</label></fieldset>')
    reset_items = [(k, v) for k, v in items if k in ("q", "sort")]
    reset = (f'<a class="mz-btn mz-btn-line" href="{R._esc(_qs(reset_items))}">{R._esc(_t(lang, "reset"))}</a>' if choices else "")
    parts.append(f'<div class="mz-filters-acts">{reset}<button class="mz-btn mz-btn-primary" type="submit"{dis}>'
                 f'{R._esc(_t(lang, "apply"))}</button></div></form>')
    return "".join(parts)


def _sort_select(query, lang: str, sid: str, live: bool) -> str:
    current = query.sort if query else "new"
    opts = "".join(f'<option value="{k}"{" selected" if k == current else ""}>{R._esc(_t(lang, "sort_" + k))}</option>'
                   for k in ("new", "price_asc", "price_desc", "name"))
    return f'<select class="mz-in" id="{R._esc(sid)}" name="sort"{"" if live else " disabled"}>{opts}</select>'


def _pager(data: dict, lang: str) -> str:
    page, pages = int(data.get("page") or 1), int(data.get("pages") or 1)
    if pages <= 1:
        return ""
    items = _query_items(data.get("query"))
    shown = sorted({1, pages, page - 1, page, page + 1} & set(range(1, pages + 1)))
    out, last = [], 0
    if page > 1:
        out.append(f'<a class="mz-pg-step" href="{R._esc(_qs(items, page - 1))}" rel="prev" '
                   f'aria-label="{R._esc(_t(lang, "prev"))}">{_g("chev_start")}</a>')
    for n in shown:
        if n - last > 1:
            out.append('<span class="mz-pg-gap">…</span>')
        out.append(f'<span aria-current="page">{n}</span>' if n == page
                   else f'<a href="{R._esc(_qs(items, n))}">{n}</a>')
        last = n
    if page < pages:
        out.append(f'<a class="mz-pg-step" href="{R._esc(_qs(items, page + 1))}" rel="next" '
                   f'aria-label="{R._esc(_t(lang, "next"))}">{_g("chev_end")}</a>')
    return f'<nav class="mz-pager-n" aria-label="{R._esc(_t(lang, "pages"))}">{"".join(out)}</nav>'


def _chips(data: dict, lang: str) -> str:
    query = data.get("query")
    if query is None:
        return ""
    items = _query_items(query)
    facets = data.get("facets") or {}
    names = {("brand", f.get("slug") or f["id"]): f["name"] for f in facets.get("brands") or []}
    names.update({("cat", f.get("slug") or f["id"]): f["name"] for f in facets.get("categories") or []})
    chips = []
    for key, value in items:
        if key == "sort":
            continue
        if key in ("brand", "cat"):
            label = names.get((key, value))
            if not label:
                continue
        elif key == "q":
            label = f"«{value}»" if str(lang).startswith("ar") else f"“{value}”"
        elif key == "min":
            label = f'{_t(lang, "from")} {value}'
        elif key == "max":
            label = f'{_t(lang, "to")} {value}'
        else:
            label = _t(lang, "in_stock_only")
        rest = [(k, v) for k, v in items if (k, v) != (key, value)]
        chips.append(f'<a class="mz-chip" href="{R._esc(_qs(rest))}" aria-label="{R._esc(_t(lang, "remove"))}: '
                     f'{R._esc(label)}"><bdi>{R._esc(label)}</bdi>{_g("x", "mz-sf-ic mz-chip-x")}</a>')
    if not chips:
        return ""
    keep = [(k, v) for k, v in items if k == "sort"]
    return "".join(chips) + f'<a class="mz-lnk" href="{R._esc(_qs(keep))}">{R._esc(_t(lang, "clear_all"))}</a>'


def _empty(icon: str, title: str, line: str, actions: list[tuple[str, str, str]]) -> str:
    acts = "".join(f'<a class="{cls}" href="{R._esc(href)}">{R._esc(label)}</a>' for label, href, cls in actions)
    return (f'<div class="mz-empty"><span class="mz-empty-icon">{R._icon_svg(icon)}</span>'
            f'<h2 dir="auto">{R._esc(title)}</h2><p dir="auto">{R._esc(line)}</p>'
            + (f'<div class="mz-empty-actions">{acts}</div>' if acts else "") + '</div>')


def _listing_empty(data: dict, c: dict, lang: str) -> str:
    query = data.get("query")
    items = _query_items(query)
    if query is not None and query.q:
        actions = [(_t(lang, "clear_search"), _qs([(k, v) for k, v in items if k != "q"]), "mz-empty-secondary")]
        wa = _wa(_t(lang, "ask_query", q=query.q))
        if wa:
            actions.insert(0, (_t(lang, "ask_wa"), wa, "mz-empty-primary"))
        return _empty("Search", _t(lang, "no_results", q=query.q), _t(lang, "no_results_line"), actions)
    if [k for k, _ in items if k != "sort"]:
        return _empty("Search", _t(lang, "no_match"), _t(lang, "no_match_line"),
                      [(_t(lang, "clear_all"), _qs([(k, v) for k, v in items if k == "sort"]), "mz-empty-secondary")])
    message = c.get("empty_message") if isinstance(c.get("empty_message"), str) and c.get("empty_message") else _t(lang, "empty_catalogue")
    wa = _wa(_t(lang, "ask_query", q=""))
    return _empty("Package", message, "", [(_t(lang, "ask_wa"), wa, "mz-empty-primary")] if wa else [])


def listing_html(node: dict, s: dict, c: dict, lang: str) -> str:
    shop = _shop()
    live = shop is not None
    data = (shop.get("blocks") or {}).get(node.get("id")) if live else None
    if live and data is None:
        return ""
    if data is None:
        from app.activities.general.modules.inventory.storefront.catalog import ListingQuery
        sample = _sample_cards(lang, 4)
        data = {"items": sample, "total": 4, "page": 1, "pages": 1, "query": ListingQuery(), "show_price": True,
                "show_availability": True, "scope": None,
                "facets": {"brands": [{"id": "b", "name": _t(lang, "sample_brand"), "count": 3}],
                           "categories": [{"id": "c", "name": _t(lang, "sample_category"), "count": 3}],
                           "price": {"min": "560", "max": "12500", "currency": "EGP"}}}
    nid = re.sub(r"[^a-zA-Z0-9_-]", "", str(node.get("id") or "l"))[:40] or "l"
    query = data.get("query")
    items = _query_items(query)
    choices = _choices(data)
    offered = s.get("filters") is not False
    filters, sortable = offered and bool(choices), int(data.get("total") or 0) > 1
    title = c.get("title") if isinstance(c.get("title"), str) and c.get("title").strip() else ""
    if data.get("scope_name"):
        # A category's page: its listing is named for the category, and so is the document.
        title = str(data["scope_name"])
        if live:
            _ctx()["doc_title"] = title
    said = data.get("scope_name") and _ctx().get("route_said")  # the band over it has the name and the photo
    head = f'<h2 class="mz-lst-title" dir="auto">{R._esc(title.strip())}</h2>' if title and not said else ""
    if isinstance(data.get("scope_image"), dict) and not said:
        head = (f'<div class="mz-lst-head"><span class="mz-cat-plate">{category_plate(data["scope_image"], "112px")}</span>'
                f'{head}</div>')
    pills = ""
    cats = (data.get("facets") or {}).get("categories") or []
    if "cat" in choices and not data.get("scope"):
        chosen = {str(x) for x in (query.categories if query else [])}
        rest = [(k, v) for k, v in items if k not in ("cat",)]
        pills = (f'<nav class="mz-lst-cats" aria-label="{R._esc(_t(lang, "categories"))}">'
                 f'<a class="mz-pill" href="{R._esc(_qs(rest))}"{"" if chosen else " aria-current=\"true\""}>'
                 f'{R._esc(_t(lang, "all"))}</a>'
                 + "".join(f'<a class="mz-pill" href="{R._esc(_qs(rest + [("cat", x.get("slug") or x["id"])]))}"'
                           f'{" aria-current=\"true\"" if chosen == {x["id"]} else ""}><bdi>{R._esc(x["name"])}</bdi>'
                           f' <span class="mz-n">{int(x["count"])}</span></a>' for x in cats[:16]) + '</nav>')
    dis = "" if live else " disabled"
    # A category's own search says where it looks: the header's, right above it on a phone, looks in the whole shop.
    asks = R._esc(_t(lang, "search_in", name=data["scope_name"]) if data.get("scope_name") else _t(lang, "search_results"))
    few = data.get("scope") and int(data.get("in_scope") or 0) < SEARCH_FROM and not (query and query.q)
    search = "" if few else (f'<form class="mz-lst-search" method="get" action="" role="search">{_hidden(items, ("q",))}'
              f'<label class="mz-sr" for="mz-q-{nid}">{asks}</label>'
              f'<input class="mz-in" id="mz-q-{nid}" name="q" type="search" value="{R._esc(query.q or "") if query else ""}" '
              f'placeholder="{asks}"{dis}>'
              f'<button type="submit" aria-label="{R._esc(_t(lang, "search"))}"{dis}>{_g("search")}</button></form>')
    sort = "" if not sortable else (f'<form class="mz-lst-sort" method="get" action="">{_hidden(items, ("sort",))}'
            f'<label class="mz-sr" for="mz-sort-{nid}">{R._esc(_t(lang, "sort"))}</label>'
            + _sort_select(query, lang, f"mz-sort-{nid}", live)
            + f'<button class="mz-btn mz-btn-line" type="submit"{dis}>{R._esc(_t(lang, "apply"))}</button></form>')
    n_active = len([k for k, _ in items if k not in ("q", "sort")])
    sheet = ""
    side = ""
    if offered and (choices or sortable):
        opens = R._esc(_t(lang, "filters" if not sortable else "filter_sort" if choices else "sort"))
        sheet = (f'<details class="mz-lst-sheet"><summary class="mz-btn mz-btn-line" aria-label="{opens}">{_g("sliders")}'
                 f'<span>{opens}</span>'
                 + (f' <span class="mz-n">({n_active})</span>' if n_active else "")
                 + f'</summary><div class="mz-lst-sheet-body">{_filters_form(data, lang, nid + "-m", live, sortable, choices)}</div></details>')
    if filters:
        side = (f'<aside class="mz-lst-side" aria-label="{R._esc(_t(lang, "filters"))}">'
                f'{_filters_form(data, lang, nid + "-s", live, False, choices)}</aside>')
    total = int(data.get("total") or 0)
    page, pages = int(data.get("page") or 1), int(data.get("pages") or 1)
    summary = (f'<p class="mz-lst-sum" aria-live="polite"><b>{R._esc(_count_text(total, lang))}</b>'
               + (f' · {R._esc(_t(lang, "page_of", p=page, n=pages))}' if pages > 1 else "")
               + _chips(data, lang) + '</p>')
    cards = data.get("items") or []
    if cards:
        sizes = GRID_SIZES if filters else PLAIN_GRID_SIZES
        grid = ('<div class="mz-grid">'
                + "".join(card_html(p, lang, eager=i < 4, sizes=sizes) for i, p in enumerate(cards)) + '</div>')
    else:
        grid = _listing_empty(data, c, lang)
    note = "" if live else f'<p class="mz-sample-note">{R._esc(_t(lang, "sample_note"))}</p>'
    if live:
        _listing_seo(data, items)
    return (f'<div class="mz-lst{" mz-lst-plain" if not filters else ""}">{side}<div class="mz-lst-main">{head}{pills}'
            + (f'<div class="mz-lst-tools">{search}{sort}{sheet}</div>' if search or sort or sheet else "") + f'{summary}{_cart_notices(cards)}{grid}'
            f'{_pager(data, lang)}{note}</div></div>')


def repeats_specs(description: str, name: str, specs: list) -> bool:
    """True when a short description says only what the specs table and the name above it already
    say ("24 in · IPS · 1920 × 1080" under that very table, sf2 trial): the section would repeat
    them under «الوصف», so the page leaves it out. A description with anything of its own stays."""
    text = (description or "").strip()
    if not text or len(text) > 160 or not specs:
        return False
    seen = " | ".join([str(name or "")] + [f'{x.get("value", "")}' for x in specs]).casefold()
    parts = [x.strip().casefold() for x in re.split(r"[·•|،,\n]+", text) if x.strip()]
    return bool(parts) and all(part in seen for part in parts)


def _listing_seo(data: dict, items: list) -> None:
    ctx = _ctx()
    if [k for k, _ in items]:
        ctx["noindex"] = True
    urls = [_product_href(p) for p in (data.get("items") or [])[:10]]
    origin = ctx.get("origin") or ""
    urls = [origin + u for u in urls if u]
    if urls:
        ctx.setdefault("jsonld", []).append({
            "@context": "https://schema.org", "@type": "ItemList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": u} for i, u in enumerate(urls)]})


# ---------------------------------------------------------------- the product page (B10)

def _crumbs(lang: str, trail: list[tuple[str, str | None]]) -> str:
    """The way to the product, down to its category: its own name is the heading below."""
    rows = []
    for label, href in trail[:-1]:
        if href:
            rows.append(f'<li><a href="{R._esc(href)}" dir="auto">{R._esc(label)}</a></li>')
        else:
            rows.append(f'<li><span dir="auto">{R._esc(label)}</span></li>')
    return f'<nav aria-label="{R._esc(_t(lang, "crumbs"))}"><ol class="mz-crumbs mz-pd-crumbs">{"".join(rows)}</ol></nav>'


def _is_ar(lang) -> bool:
    return str(lang or "").split("-")[0] == "ar"


def zone_name(zone: dict, lang: str) -> str:
    """A zone's name in the page's language: the English one on an English page when the owner
    wrote it, the Arabic one otherwise."""
    if not _is_ar(lang) and isinstance(zone.get("name_en"), str) and zone["name_en"].strip():
        return zone["name_en"].strip()
    return str(zone.get("name") or "").strip()


_AR_PLACE = ("داخل ", "جوه ", "في ", "خارج ", "برة ", "حول ", "حوالين ", "لحد ", "إلى ", "الى ")
_EN_PLACE = ("inside ", "within ", "in ", "around ", "outside ", "across ", "to ")


def to_zone(name: str, lang: str) -> str:
    """"Delivery …" followed by the zone: «داخل السويس» reads as written, «السويس» becomes
    «للسويس», another name «لـمدينتي»; English "inside Suez" as written, else "to Suez"."""
    name = name.strip()
    if _is_ar(lang):
        if name.startswith(_AR_PLACE):
            return name
        if name.startswith("ال"):
            return "لل" + name[2:]
        return "لـ" + name
    if name.lower().startswith(_EN_PLACE):
        return name[0].lower() + name[1:]
    return "to " + name


def areas_text(n: int, lang: str) -> str:
    """«لمنطقة واحدة», «لمنطقتين», «لـ 3 مناطق», «لـ 11 منطقة»; "to 1 area", "to 3 areas"."""
    if not _is_ar(lang):
        return "to 1 area" if n == 1 else f"to {n} areas"
    if n == 1:
        return "لمنطقة واحدة"
    if n == 2:
        return "لمنطقتين"
    return f"لـ {n} مناطق" if 3 <= n <= 10 else f"لـ {n} منطقة"


def days_text(days_min, days_max, lang: str) -> str:
    """How long a delivery takes (site.delivery.days_text): «يصلك خلال 1–2 أيام»; "" when not set."""
    from app.platform.site.delivery import days_text as _days_text
    return _days_text(days_min, days_max, lang)


def fee_text(zone: dict, lang: str, currency: str = "EGP") -> str:
    """A zone's fee as money, or «مجاني» when it is nothing."""
    try:
        amount = Decimal(str(zone.get("charge", zone.get("fee")) or 0))
    except (InvalidOperation, TypeError, ValueError):
        return ""
    if amount == 0:
        return _t(lang, "free_delivery")
    return _money({"schema": MONEY, "amount": f"{amount:.2f}", "currency": currency}, lang)


def zone_line(zone: dict, lang: str, currency: str = "EGP") -> str:
    """«التوصيل داخل السويس بـ 50 ج.م» / "Delivery inside Suez for 50 EGP"."""
    fee = fee_text(zone, lang, currency)
    where = to_zone(zone_name(zone, lang), lang)
    if _is_ar(lang):
        return f"التوصيل {where} " + (f"بـ {fee}" if fee != _t(lang, "free_delivery") else "مجانًا")
    return f"Delivery {where} " + (f"for {fee}" if fee != _t(lang, "free_delivery") else "free")


def free_above_text(zone: dict, lang: str, currency: str = "EGP") -> str:
    if not zone.get("free_above"):
        return ""
    amount = _money({"schema": MONEY, "amount": f'{Decimal(str(zone["free_above"])):.2f}', "currency": currency}, lang)
    return f"مجاني للطلبات من {amount}" if _is_ar(lang) else f"Free on orders from {amount}"


def _promise_rows(lang: str, p: dict | None) -> list[str]:
    """The warranty and returns lines, each only when the owner wrote it: the product's own
    warranty and the shop's (both: allwirya.live shows «ضمان سنة» and «ضمان مكتوب على الفاتورة»),
    then the returns line; each ends with a link to the policies page when the site has one."""
    shop = _shop()
    lines = (shop.get("promises") if shop else None) or {}
    en = not _is_ar(lang)
    pick = (lambda k: (lines.get(k + "_en") if en and lines.get(k + "_en") else lines.get(k)) or None)
    own = (p or {}).get("warranty") if isinstance((p or {}).get("warranty"), str) else None
    href = shop.get("policies_href") if shop else None
    link = (f' <a class="mz-lnk" href="{R._esc(_link(href))}">{R._esc(_t(lang, "policies"))}</a>'
            if isinstance(href, str) and href.startswith("/") else "")
    texts, rows = [], []
    for icon, text in (("shield", own), ("shield", pick("warranty")), ("returns", pick("returns"))):
        text = text.strip() if isinstance(text, str) else ""
        if text and text not in texts:
            texts.append(text)
            rows.append(f'<div class="mz-pd-row">{_g(icon)}<p dir="auto">{R._esc(text)}{link}</p></div>')
    return rows


def _share(p: dict, lang: str) -> str:
    """The share button (sf2 trial gap d): the phone's share sheet or the link copied, by the
    runtime's `share` module (system/site-runtime); without script, a menu of share links and the
    address itself."""
    ctx = _ctx()
    href = _product_href(p)
    if not href or not ctx.get("origin"):
        return ""
    url = ctx["origin"] + href
    q = quote(url, safe="")
    links = (("WhatsApp", f"https://wa.me/?text={q}"), ("Facebook", f"https://www.facebook.com/sharer/sharer.php?u={q}"),
             ("Telegram", f"https://t.me/share/url?url={q}"), ("X", f"https://x.com/intent/post?url={q}"))
    ctx["share"] = True
    return (f'<details class="mz-share" data-mz-runtime="share"><summary data-mz-share="{R._esc(url)}" data-mz-copied="{R._esc(_t(lang, "link_copied"))}" '
            f'aria-label="{R._esc(_t(lang, "share_named"))}">{_g("share")}<span>{R._esc(_t(lang, "share"))}</span>'
            f'<span class="mz-share-done" role="status"></span></summary><div class="mz-share-menu">'
            + "".join(f'<a href="{R._esc(u)}" target="_blank" rel="noopener noreferrer">{n}</a>' for n, u in links)
            + f'<label><span>{R._esc(_t(lang, "copy_link"))}</span><input class="mz-in" readonly dir="ltr" value="{R._esc(url)}"></label>'
            '</div></details>')


def _delivery_box(lang: str, p: dict | None = None) -> str:
    shop = _shop()
    info = shop.get("delivery") if shop else {
        "zones": 1, "from": "50", "pickup": True,
        "list": [{"name": "داخل المدينة", "name_en": "Inside the city", "fee": "50.00", "days_min": 1, "days_max": 2}]}
    if not isinstance(info, dict):
        rows = _promise_rows(lang, p)
        return (f'<section class="mz-pd-box" aria-label="{R._esc(_t(lang, "delivery_box"))}">{"".join(rows)}</section>'
                if rows else "")
    from app.platform.site.delivery import pickup_days_text, with_lead, zone_count_text, zone_days_text
    currency = (_ctx().get("currency") or "EGP")
    rows = []
    # Sold without stock (sf3 trial): the zone's days plus the product's preparation time, or no
    # day at all when that time was never set.
    lead = (p or {}).get("lead") if isinstance((p or {}).get("lead"), dict) else None
    zones = [with_lead(z, lead) for z in info.get("list") or [] if isinstance(z, dict)]
    if len(zones) == 1:
        z = zones[0]
        small = " · ".join(x for x in (zone_days_text(z, lang), free_above_text(z, lang, currency)) if x)
        # Under the dates, the day count (sf8 trial: allwirya.live shows both).
        count = zone_count_text(z, lang)
        rows.append(f'<div class="mz-pd-row">{_g("truck")}<p dir="auto">{R._esc(zone_line(z, lang, currency))}'
                    + (f'<small>{R._esc(small)}</small>' if small else "")
                    + (f'<small class="mz-pd-days">{R._esc(count)}</small>' if count else "") + '</p></div>')
    elif zones:
        fees = [Decimal(str(z.get("fee") or 0)) for z in zones]
        low = _money({"schema": MONEY, "amount": f"{min(fees):.2f}", "currency": currency}, lang)
        head = (f"التوصيل {areas_text(len(zones), lang)}، من {low}" if _is_ar(lang)
                else f"Delivery {areas_text(len(zones), lang)}, from {low}")
        items = []
        for z in zones:
            extra = " · ".join(x for x in (zone_days_text(z, lang), free_above_text(z, lang, currency)) if x)
            count = zone_count_text(z, lang)
            items.append(f'<li><span dir="auto">{R._esc(zone_name(z, lang))}</span><bdi>{R._esc(fee_text(z, lang, currency))}</bdi>'
                         + (f'<small dir="auto">{R._esc(extra)}</small>' if extra else "")
                         + (f'<small class="mz-pd-days" dir="auto">{R._esc(count)}</small>' if count else "") + '</li>')
        rows.append(f'<div class="mz-pd-row">{_g("truck")}<details class="mz-pd-zones"><summary>{R._esc(head)}</summary>'
                    f'<ul>{"".join(items)}</ul></details></div>')
    if info.get("pickup"):
        address = info.get("pickup_address_en") if not _is_ar(lang) and info.get("pickup_address_en") else info.get("pickup_address")
        ready = pickup_days_text(lead, lang, {"show_ready": info.get("pickup_show_ready") is not False})
        rows.append(f'<div class="mz-pd-row">{_g("store")}<p>{R._esc(_t(lang, "pickup"))}'
                    + (f'<small dir="auto">{R._esc(address)}</small>' if address else "")
                    + (f'<small>{R._esc(ready)}</small>' if ready else "") + '</p></div>')
    rows.append(f'<div class="mz-pd-row">{_g("cash")}<p>{R._esc(_t(lang, "cod"))}</p></div>')
    rows += _promise_rows(lang, p)
    return f'<section class="mz-pd-box" aria-label="{R._esc(_t(lang, "delivery_box"))}">{"".join(rows)}</section>'


def _sample_detail(lang: str) -> dict:
    card = _sample_cards(lang, 1)[0]
    return {**card, "gallery": [], "specs": [{"name": "RAM", "value": "16 GB"}, {"name": "SSD", "value": "512 GB"},
                                              {"name": "CPU", "value": "Core i7"}],
            "description": None, "category": {"id": "c", "name": _t(lang, "sample_category")},
            "related": _sample_cards(lang, 4)}


def detail_html(node: dict, s: dict, c: dict, lang: str) -> str:
    shop = _shop()
    live = shop is not None
    p = (shop.get("blocks") or {}).get(node.get("id")) if live else _sample_detail(lang)
    if not isinstance(p, dict):
        return ""
    ctx = _ctx()
    if p.get("currency"):
        ctx["currency"] = p["currency"]
    nid = re.sub(r"[^a-zA-Z0-9_-]", "", str(node.get("id") or "d"))[:40] or "d"
    name = p.get("name") or ""
    gallery = [g for g in p.get("gallery") or [] if isinstance(g, dict)]
    n = len(gallery)
    if gallery:
        figs = "".join(
            f'<figure id="{nid}-g{i + 1}">'
            # A portrait photo makes its box taller, so it is never drawn narrower than 84% of it.
            + _photo(g["src"], R._esc(name) + ("" if i == 0 else f" ({i + 1})"), PRODUCT_SIZES,
                     ' width="600" height="600"', f' loading="{"eager" if i == 0 else "lazy"}" decoding="async"', 0.84)
            + (f'<span class="mz-pd-count"><bdi>{i + 1} / {n}</bdi></span>' if n > 1 else "")
            + '</figure>' for i, g in enumerate(gallery))
    else:
        figs = f'<figure class="mz-pd-noimg">{R._icon_svg("Package")}</figure>'
    thumbs = ""
    if n > 1:
        thumbs = ('<div class="mz-pd-thumbs">' + "".join(
            f'<a href="#{nid}-g{i + 1}" aria-label="{R._esc(_t(lang, "photo"))} {i + 1}">'
            + _photo(g["src"], "", "52px", ' width="64" height="64"', ' loading="lazy"') + '</a>'
            for i, g in enumerate(gallery)) + '</div>')
    shop_href = ctx.get("shop_href") or _link("/shop")
    brand = ""
    if p.get("brand"):
        if p.get("brand_id") and live:
            brand = (f'<a class="mz-pd-brand" href="{R._esc(shop_href + _qs([("brand", p.get("brand_slug") or p["brand_id"])]))}" dir="auto">'
                     f'{R._esc(p["brand"])}</a>')
        else:
            brand = f'<p class="mz-pd-brand" dir="auto">{R._esc(p["brand"])}</p>'
    specs = [x for x in p.get("specs") or [] if isinstance(x, dict)]
    chips = ("<div class=\"mz-pd-chips\">" + "".join(f'<span dir="auto">{R._esc(x["value"])}</span>' for x in specs[:4])
             + "</div>") if specs else ""
    now, was = _amount(p.get("price")), _amount(p.get("compare_at"))
    price = ""
    if now is not None:
        price = (f'<div class="mz-pd-price"><span class="mz-pd-now"><bdi>{R._esc(_money(p["price"], lang))}</bdi></span>'
                 + (f'<s><bdi>{R._esc(_money(p["compare_at"], lang))}</bdi></s>' if was and was > now else "") + '</div>')
    avail = _avail_html(p.get("availability"), lang)
    form_id = f"mz-buy-{nid}"
    buy = _add_control(p, lang, big=True, form_id=form_id, qty=True)
    # «اشتري دلوقتي» (sf2 trial gap b): the same add, then straight on to the checkout.
    buy_now = ""
    if '<form class="mz-addform"' in buy:
        buy_now = (f'<button class="mz-btn mz-btn-buy" type="submit" form="{form_id}" name="go" value="checkout" '
                   f'aria-label="{R._esc(_t(lang, "buy_now_named") + name)}"><span>{R._esc(_t(lang, "buy_now"))}</span></button>')
    wa_order = ""
    if s.get("whatsapp") is not False and p.get("availability") != "out_of_stock" and not p.get("ask_price") and not p.get("by_prescription"):
        url = (ctx.get("origin") or "") + (_product_href(p) or "")
        wa = _wa(_t(lang, "order_wa_text", name=name, price=_money(p["price"], lang) if now is not None else "", url=url).strip())
        if wa:
            wa_order = (f'<a class="mz-btn mz-btn-wa" href="{R._esc(wa)}">{_g("whatsapp")}'
                        f'<span>{R._esc(_t(lang, "order_wa"))}</span></a>')
    home = ctx.get("home_href") or _link("/")
    trail = [(_t(lang, "home"), home), (_t(lang, "shop"), shop_href)]
    category = p.get("category") if isinstance(p.get("category"), dict) else None
    if category:
        href_for = ctx.get("category_href_for")
        chref = None
        if live:
            chref = (href_for(category["id"]) if callable(href_for) else None) or shop_href + _qs([("cat", category.get("slug") or category["id"])])
        trail.append((category["name"], chref))
    trail.append((name, None))
    table = ""
    if specs:
        rows = "".join(f'<tr><th scope="row" dir="auto">{R._esc(x["name"])}</th><td dir="auto">{R._esc(x["value"])}</td></tr>'
                       for x in specs)
        table = (f'<section class="mz-pd-sec"><h2>{R._esc(_t(lang, "specs"))}</h2>'
                 f'<div class="mz-pd-tbl"><table class="mz-specs">{rows}</table></div></section>')
    desc = ""
    text = rich_text.to_text(p.get("description"))
    if text and not repeats_specs(text, name, specs):
        # Plain text or the editor's sanitized HTML (E1-06). In another language than the page's
        # (an English page whose product has only the Arabic), it says so (ADR-021 D11).
        body = rich_text.to_html(p["description"])
        written = p.get("description_lang")
        if isinstance(written, str) and written in ("ar", "en") and written != lang:
            body = f'<div class="mz-pd-rich" lang="{written}">{body}</div>'
        desc = f'<section class="mz-pd-sec mz-pd-desc"><h2>{R._esc(_t(lang, "description"))}</h2>{body}</section>'
    related = ""
    rel = [x for x in p.get("related") or [] if isinstance(x, dict)]
    if rel and s.get("related") is not False:
        title = c.get("related_title") if isinstance(c.get("related_title"), str) and c.get("related_title").strip() else _t(lang, "related")
        related = (f'<section class="mz-pd-sec mz-pd-related"><h2>{R._esc(title.strip())}</h2>'
                   f'<div class="mz-rail">{"".join(card_html(x, lang) for x in rel)}</div></section>')
    bar = ""
    if live and now is not None:
        bar_btn = ""
        if p.get("availability") != "out_of_stock" and not p.get("by_prescription") and ctx.get("cart_add_base"):
            # With «اشتري دلوقتي» beside it the add is its icon, so both fit a phone's width.
            bar_btn = (f'<button class="mz-btn mz-btn-primary{" mz-btn-icon" if buy_now else ""}" type="submit" '
                       f'form="{form_id}" aria-label="{R._esc(_t(lang, "add_to_cart"))}">{_g("cart_plus")}'
                       f'<span>{R._esc(_t(lang, "add"))}</span></button>' + buy_now)
        bar = (f'<div class="mz-pd-bar"><p class="mz-pd-bar-price"><bdi>{R._esc(_money(p["price"], lang))}</bdi></p>'
               + (wa_order.replace("mz-btn mz-btn-wa", "mz-btn mz-btn-wa mz-btn-icon") if wa_order else "")
               + bar_btn + '</div>')
        ctx["buy_bar"] = True
    # On a phone WhatsApp is on the screen once: in the bar when it has it, else the button here; the header's icon waits.
    ctx["own_wa"] = bool(live and (wa_order or _g("whatsapp") in buy))
    wa_here = wa_order.replace("mz-btn mz-btn-wa", "mz-btn mz-btn-wa mz-pd-wide") if bar else wa_order
    if live:
        _detail_seo(p, trail)
    return (f'<div class="mz-pd">{_crumbs(lang, trail)}<div class="mz-pd-top">'
            f'<div class="mz-pd-gal"><div class="mz-pd-track">{figs}</div>{thumbs}</div>'
            f'<div class="mz-pd-info">{brand}<h1 dir="auto">{name_html(name, lang)}</h1>{chips}{price}'
            + (f'<p class="mz-pd-avail">{avail}</p>' if avail else "")
            + _cart_notices([p]) + f'<div class="mz-pd-buy">{buy}{buy_now}{wa_here}</div>{_delivery_box(lang, p)}'
            + (_share(p, lang) if live else "") + '</div></div>'
            f'{table}{desc}{related}{bar}</div>')


def _seo_text(description) -> str:
    """What a visitor reads, on one line: search engines get the text, never the markup."""
    return " ".join(rich_text.to_text(description).split())


def _detail_seo(p: dict, trail) -> None:
    ctx = _ctx()
    origin = ctx.get("origin") or ""
    url = origin + (_product_href(p) or "")
    images = [origin + g["src"] if g["src"].startswith("/") else g["src"] for g in p.get("gallery") or []]
    product = {"@context": "https://schema.org", "@type": "Product", "name": p.get("name"), "url": url or None,
               "image": images or None, "description": _seo_text(p.get("description"))[:500] or None,
               "brand": {"@type": "Brand", "name": p["brand"]} if p.get("brand") else None}
    if isinstance(p.get("price"), dict):
        availability = "InStoreOnly" if p.get("by_prescription") else {
            "in_stock": "InStock", "on_order": "BackOrder", "out_of_stock": "OutOfStock"}.get(p.get("availability"))
        product["offers"] = {"@type": "Offer", "price": p["price"]["amount"], "priceCurrency": p["price"]["currency"],
                             "url": url or None,
                             "availability": f"https://schema.org/{availability}" if availability else None}
    ctx.setdefault("jsonld", []).append(_clean(product))
    ctx["jsonld"].append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        _clean({"@type": "ListItem", "position": i + 1, "name": label,
                "item": (origin + href if href and href.startswith("/") else href) or None})
        for i, (label, href) in enumerate(trail)]})
    ctx["doc_title"] = p.get("name")
    description = _seo_text(p.get("description"))
    if description:
        cut = description[:155]
        if len(description) > 155 and " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        ctx["description"] = cut
    if images:
        ctx["og_image"] = images[0]


def _clean(value: dict) -> dict:
    out = {}
    for k, v in value.items():
        if isinstance(v, dict):
            v = _clean(v)
        if v is not None:
            out[k] = v
    return out


def jsonld_html(items: list) -> str:
    return "".join('<script type="application/ld+json">'
                   + json.dumps(x, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c") + '</script>'
                   for x in items[:6])


# ---------------------------------------------------------------- rail (B7) and tiles (B6)

def _section_head(c: dict, lang: str, default_more: str, from_price=None) -> str:
    title = c.get("title") if isinstance(c.get("title"), str) else ""
    more_href = R._safe_href(c.get("more_href"))
    more_label = c.get("more_label") if isinstance(c.get("more_label"), str) and c.get("more_label").strip() else default_more
    more = (f'<a class="mz-lnk" href="{R._esc(_link(more_href))}">{R._esc(more_label.strip())} {_g("arrow", "mz-sf-ic mz-flip")}</a>'
            if more_href else "")
    frm = (f'<p class="mz-sec-from">{R._esc(_t(lang, "starts_from"))} <b><bdi>{R._esc(from_price)}</bdi></b></p>'
           if from_price else "")
    if not title.strip() and not more:
        return ""
    return (f'<div class="mz-sec-head"><div>' + (f'<h2 dir="auto">{R._esc(title.strip())}</h2>' if title.strip() else "")
            + f'{frm}</div>{more}</div>')


def rail_html(node: dict, s: dict, c: dict, lang: str) -> str:
    shop = _shop()
    live = shop is not None
    data = (shop.get("blocks") or {}).get(node.get("id")) if live else {"items": _sample_cards(lang, 4)}
    items = [x for x in (data or {}).get("items") or [] if isinstance(x, dict)]
    if live and len(items) < 3:
        return ""
    amounts = [a for a in (_amount(x.get("price")) for x in items) if a is not None]
    low = None
    if amounts:
        cheapest = min(items, key=lambda x: _amount(x.get("price")) if _amount(x.get("price")) is not None else Decimal("1e12"))
        low = _money(cheapest["price"], lang)
    return (f'<section class="mz-rail-sec">{_section_head(c, lang, _t(lang, "see_all"), low)}'
            f'{_cart_notices(items)}<div class="mz-rail">{"".join(card_html(x, lang) for x in items)}</div>'
            + ("" if live else f'<p class="mz-sample-note">{R._esc(_t(lang, "sample_note"))}</p>') + '</section>')


def tiles_html(node: dict, s: dict, c: dict, lang: str) -> str:
    shop = _shop()
    live = shop is not None
    if live:
        items = [x for x in ((shop.get("blocks") or {}).get(node.get("id")) or {}).get("items") or [] if isinstance(x, dict)]
        if len(items) < 3:
            return ""
    else:
        items = [{"id": None, "name": f'{_t(lang, "sample_category")} {i + 1}', "count": 12 - i * 3} for i in range(4)]
    ctx = _ctx()
    href_for = ctx.get("category_href_for")
    shop_href = ctx.get("shop_href") or _link("/shop")
    tiles = []
    pictured = any(isinstance(x.get("image"), dict) for x in items)
    for x in items:
        href = None
        if live and x.get("id"):
            href = (href_for(x["id"]) if callable(href_for) else None) or shop_href + _qs([("cat", x.get("slug") or x["id"])])
        picture = (f'<span class="mz-cat-plate">{category_plate(x.get("image"), TILE_PHOTO_SIZES)}</span>' if pictured
                   else f'<span class="mz-cat-ic">{R._icon_svg(category_icon(x["name"]))}</span>')
        inner = (f'{picture}'
                 f'<span><b dir="auto">{R._esc(x["name"])}</b><small><bdi>{R._esc(_count_text(int(x["count"]), lang))}</bdi></small></span>')
        tiles.append(f'<a class="mz-cat" href="{R._esc(href)}">{inner}</a>' if href else f'<span class="mz-cat">{inner}</span>')
    return (f'<section class="mz-cats-sec">{_section_head(c, lang, _t(lang, "whole_shop"))}'
            f'<div class="mz-cats{" mz-cats-photos" if pictured else ""}">{"".join(tiles)}</div></section>')


# ---------------------------------------------------------------- the home hero

# The kit's own home hero, and the second buttons it wrote there before a repair shop's was «تتبع جهازك».
_HOME_HERO = kit.node_id("home", "banner/hero")
_KIT_SECOND = {words for key in ("hero_whatsapp", "see_services", "contact_us") for words in kit.COPY[key]}


def _with_tracking(c: dict, lang: str) -> dict:
    """The home hero of a shop whose customers follow their devices: following one is its second button, as the kit writes
    it now, on homes it built before too. A second button the owner wrote himself stays."""
    if c.get("secondary_label") not in _KIT_SECOND or "/track" in (c.get("primary_href"), c.get("secondary_href")):
        return c
    return {**c, "secondary_label": kit.COPY["hero_track"][0 if lang.split("-")[0] == "ar" else 1], "secondary_href": "/track"}


def hero_html(node: dict, s: dict, c: dict, lang: str) -> str:
    ctx = _ctx()
    title = c.get("title") if isinstance(c.get("title"), str) else ""
    if not title.strip():
        return ""
    surface = "primary" if s.get("surface") == "primary" else "dark"
    eyebrow = c.get("eyebrow") if isinstance(c.get("eyebrow"), str) else ""
    lead = c.get("lead") if isinstance(c.get("lead"), str) else ""
    acts = []
    if node.get("id") == _HOME_HERO and ctx.get("tracks"):
        c = _with_tracking(c, lang)
    for key, cls in (("primary", "mz-btn mz-btn-primary"), ("secondary", "mz-btn mz-btn-ghost")):
        label, href = c.get(f"{key}_label"), R._safe_href(c.get(f"{key}_href"))
        if isinstance(label, str) and label.strip() and href:
            wa = re.match(r"^https://(?:wa\.me|api\.whatsapp\.com)/", href)
            acts.append(f'<a class="{cls}" href="{R._esc(_link(href))}">' + (_g("whatsapp") if wa else "")
                        + f'{R._esc(label.strip())}</a>')
    feats = []
    for i in range(1, 5):
        ftitle = c.get(f"f{i}_title") if isinstance(c.get(f"f{i}_title"), str) else ""
        if not ftitle.strip():
            continue
        ftext = c.get(f"f{i}_text") if isinstance(c.get(f"f{i}_text"), str) else ""
        icon = s.get(f"f{i}_icon") if s.get(f"f{i}_icon") in R._ICON_MARKUP else "Check"
        href = R._safe_href(c.get(f"f{i}_href"))
        body = (f'<span class="mz-hero-fi">{R._icon_svg(icon)}</span><span><b dir="auto">{R._esc(ftitle.strip())}</b>'
                + (f'<small dir="auto">{R._esc(ftext.strip())}</small>' if ftext.strip() else "") + '</span>')
        feats.append(f'<li><a class="mz-hero-feat" href="{R._esc(_link(href))}">{body}</a></li>' if href
                     else f'<li><div class="mz-hero-feat">{body}</div></li>')
    tag = "h1" if not ctx.get("hero_h1_used") else "h2"
    ctx["hero_h1_used"] = True
    return (f'<section class="mz-hero mz-hero-{surface}"><div class="mz-hero-inner">'
            + (f'<p class="mz-hero-eyebrow">{_g("pin")}<span dir="auto">{R._esc(eyebrow.strip())}</span></p>' if eyebrow.strip() else "")
            + f'<{tag} dir="auto">{R._accented(title.strip())}</{tag}>'
            + (f'<p class="mz-hero-lead" dir="auto">{R._esc(lead.strip())}</p>' if lead.strip() else "")
            + (f'<div class="mz-hero-acts">{"".join(acts)}</div>' if acts else "")
            + (f'<ul class="mz-hero-feats">{"".join(feats)}</ul>' if feats else "")
            + '</div></section>')


# ---------------------------------------------------------------- cart, checkout, confirmation

_COPY.update({
    "delivery_from": ("التوصيل من {fee}، بتختار منطقتك في الخطوة الجاية", "Delivery from {fee}; you choose your area at the next step"),
    "or_pickup": ("، أو استلام من المحل مجانًا", ", or pick it up at the shop for free"),
    "delivery_later_plain": ("التوصيل: بيتحدد في الخطوة الجاية", "Delivery: chosen at the next step"),
    "items": ("المنتجات", "Items"),
    "step_details": ("بياناتك", "Your details"),
    "step_delivery": ("التوصيل أو الاستلام", "Delivery or pickup"),
    "step_payment": ("الدفع", "Payment"),
    "pay_cod": ("الدفع عند الاستلام: كاش للمندوب أو في المحل.", "Pay on delivery: cash to the courier or at the shop."),
    "summary": ("ملخص الطلب", "Order summary"),
    "subtotal": ("المنتجات", "Items"),
    "delivery_fee": ("التوصيل", "Delivery"),
    "total": ("الإجمالي", "Total"),
    "total_goods": ("الإجمالي من غير التوصيل", "Total before delivery"),
    "agree_delivery": ("هنتفق عليه معاك", "We'll agree it with you"),
    "free": ("مجاني", "Free"),
    "order_done": ("طلبك وصلنا", "We have your order"),
    "order_delivered": ("الطلب اتسلّم", "This order was delivered"),
    "order_cancelled": ("الطلب ده اتلغى", "This order was cancelled"),
    "cancelled_reach": ("عندك سؤال عن الإلغاء؟ كلّم المحل.", "Questions about the cancellation? Get in touch with the shop."),
    "cancelled_reach_wa": ("عندك سؤال عن الإلغاء؟ كلّمنا على واتساب.", "Questions about the cancellation? Message us on WhatsApp."),
    "cancelled_reach_call": ("عندك سؤال عن الإلغاء؟ اتصل بينا.", "Questions about the cancellation? Call us."),
    "cancelled_reach_both": ("عندك سؤال عن الإلغاء؟ كلّمنا على واتساب أو اتصل بينا.",
                             "Questions about the cancellation? Message us on WhatsApp or call us."),
    "call_shop": ("اتصل بالمحل", "Call the shop"),
    "order_number": ("رقم الطلب", "Order number"),
    "order_stage": ("حالة الطلب", "Order status"),
    "next_title": ("اللي هيحصل بعد كده", "What happens next"),
    "next_1": ("هنكلمك نأكد الطلب والعنوان.", "We call you to confirm the order and the address."),
    "next_1_agree": ("هنكلمك نأكد الطلب والعنوان، ونتفق على التوصيل ومصاريفه.",
                     "We call you to confirm the order and the address, and agree delivery and its cost."),
    "next_2": ("بنجهّز الطلب ونبعته مع المندوب، أو تستلمه من المحل.", "We prepare it and send it with the courier, or you pick it up at the shop."),
    "next_3": ("بتدفع لما تستلم.", "You pay when you receive it."),
    "zone": ("المنطقة", "Area"),
    "pickup_short": ("استلام من المحل", "Pickup at the shop"),
    "ask_order": ("اسأل عن طلبك على واتساب", "Ask about your order on WhatsApp"),
    "ask_order_text": ("عايز أسأل عن طلبي رقم {n}", "I would like to ask about my order {n}"),
})


def cart_line_photo(line: dict) -> str:
    src = line.get("image") if isinstance(line.get("image"), str) else None
    if src:
        return ('<span class="mz-cart-photo">' + _photo(src, "", "56px", ' width="64" height="64"', ' loading="lazy"')
                + '</span>')
    return f'<span class="mz-cart-photo">{R._icon_svg("Package")}</span>'


def cart_summary(cart: dict, lang: str) -> str:
    """The cart's delivery line: the one zone's name, fee and days when the shop delivers to one
    area, «التوصيل من 50 ج.م» when the visitor still has to choose, and pickup beside either."""
    one = cart.get("delivery_zone")
    fee = cart.get("delivery_from")
    small = ""
    if isinstance(one, dict):
        from app.platform.site.delivery import zone_days_text
        text = zone_line(one, lang, cart.get("currency") or "EGP")
        small = zone_days_text(one, lang, short=True)
    elif isinstance(fee, str) and fee:
        text = _t(lang, "delivery_from", fee=fee)
    elif cart.get("delivery_choice"):
        text = _t(lang, "delivery_later_plain")
    else:
        return ""
    if cart.get("delivery_pickup"):
        text += _t(lang, "or_pickup")
    return (f'<p class="mz-cart-delivery">{_g("truck")}<span dir="auto">{R._esc(text)}'
            + (f'<small>{R._esc(small)}</small>' if small else "") + '</span></p>')


def checkout_choices(delivery) -> list[dict]:
    """The checkout's delivery choices in the order the form lists them (render._delivery_choices):
    the zones, then pickup. Each with what it costs for this cart."""
    if not isinstance(delivery, dict):
        return []
    out = [dict(z) for z in delivery.get("zones") or [] if isinstance(z, dict) and isinstance(z.get("id"), str)]
    if isinstance(delivery.get("pickup"), dict):
        out.append({"pickup": True, "charge": "0"})
    return out


def _summary_aside(summary: dict | None, lang: str, delivery=None) -> str:
    """The order summary beside the checkout: the lines, the items' total, and, when the shop
    has delivery choices, the delivery line and the order's total for each choice. The server
    works both out; only the chosen one shows (CSS :has on the form's radio, no script), and the
    total charged is worked out on the server again when the order is placed."""
    if not isinstance(summary, dict) or not summary.get("lines"):
        return ""
    rows = "".join(f'<li><span dir="auto">{name_html(x["name"], lang)} <small>×&nbsp;{int(x["qty"])}</small></span>'
                   f'<bdi>{R._esc(x["total"])}</bdi></li>' for x in summary["lines"] if isinstance(x, dict))
    items = (f'<p class="mz-co-sum-items"><span>{R._esc(_t(lang, "subtotal"))}</span>'
             f'<bdi>{R._esc(summary.get("total") or "")}</bdi></p>')
    choices = checkout_choices(delivery)
    try:
        subtotal = Decimal(str((delivery or {}).get("subtotal") if isinstance(delivery, dict) else ""))
    except (InvalidOperation, TypeError, ValueError):
        subtotal = None
    if not choices or subtotal is None:
        # No zone and no pickup set: nobody has said what delivery costs (site/delivery.py).
        agree = "" if isinstance(delivery, dict) else (
            f'<p class="mz-co-sum-fee"><span>{R._esc(_t(lang, "delivery_fee"))}</span><bdi>{R._esc(_t(lang, "agree_delivery"))}</bdi></p>')
        return (f'<aside class="mz-co-sum" aria-label="{R._esc(_t(lang, "summary"))}"><h2>{R._esc(_t(lang, "summary"))}</h2>'
                f'<ul>{rows}</ul>{agree}<p class="mz-co-sum-total"><span>{R._esc(_t(lang, "total_goods" if agree else "subtotal"))}</span>'
                f'<bdi>{R._esc(summary.get("total") or "")}</bdi></p></aside>')
    from app.platform.site.delivery import pickup_days_text, zone_days_text
    currency = delivery.get("currency") if isinstance(delivery.get("currency"), str) else "EGP"
    blocks, css = [], [".mz-co-sum-opt{display:none}.mz-co-sum-opt-0{display:block}",
                       ".mz-checkout-sf:has(.mz-delivery input:checked) .mz-co-sum-opt{display:none}"]
    for i, ch in enumerate(choices):
        try:
            charge = Decimal(str(ch.get("charge", ch.get("fee")) or 0))
        except (InvalidOperation, TypeError, ValueError):
            charge = Decimal("0")
        if ch.get("pickup"):
            label = _t(lang, "pickup_short")
        else:
            label = f'{_t(lang, "delivery_fee")} · {zone_name(ch, lang)}'
        fee = (_t(lang, "free") if charge == 0
               else _money({"schema": MONEY, "amount": f"{charge:.2f}", "currency": currency}, lang))
        total = _money({"schema": MONEY, "amount": f"{subtotal + charge:.2f}", "currency": currency}, lang)
        days = (pickup_days_text(delivery.get("lead"), lang, delivery.get("pickup")) if ch.get("pickup")
                else zone_days_text(ch, lang))
        blocks.append(f'<div class="mz-co-sum-opt mz-co-sum-opt-{i}">'
                      f'<p class="mz-co-sum-fee"><span dir="auto">{R._esc(label)}'
                      + (f'<small>{R._esc(days)}</small>' if days else "")
                      + f'</span><bdi>{R._esc(fee)}</bdi></p>'
                      f'<p class="mz-co-sum-total"><span>{R._esc(_t(lang, "total"))}</span><bdi>{R._esc(total)}</bdi></p></div>')
        # Must out-rank the hide rule above (0,4,1): this one is (0,6,0).
        css.append(f".mz-checkout-sf:has(.mz-delivery .mz-dopt-{i}:checked) .mz-co-sum-opt.mz-co-sum-opt-{i}{{display:block}}")
    return (f'<aside class="mz-co-sum" aria-label="{R._esc(_t(lang, "summary"))}" aria-live="polite">'
            f'<style>{"".join(css)}</style><h2>{R._esc(_t(lang, "summary"))}</h2>'
            f'<ul>{rows}</ul>{items}{"".join(blocks)}</aside>')


def checkout_steps(fields: list[str], checkout, lang: str) -> tuple[str, str]:
    """The checkout's fields in three numbered steps (details; delivery, address and notes;
    payment), and the summary aside."""
    details, rest = fields[:2], fields[2:]
    steps = [(_t(lang, "step_details"), "".join(details)), (_t(lang, "step_delivery"), "".join(rest)),
             (_t(lang, "step_payment"), f'<p class="mz-co-pay">{_g("cash")}<span>{R._esc(_t(lang, "pay_cod"))}</span></p>')]
    html = '<ol class="mz-co-steps">' + "".join(
        f'<li class="mz-co-step"><h2 class="mz-co-step-title"><span class="mz-co-num">{i}</span>{R._esc(title)}</h2>'
        f'<div class="mz-co-step-body">{body}</div></li>' for i, (title, body) in enumerate(steps, 1)) + '</ol>'
    summary = checkout.get("summary") if isinstance(checkout, dict) else None
    delivery = checkout.get("delivery") if isinstance(checkout, dict) else None
    return html, _summary_aside(summary, lang, delivery)


def confirmation_html(conf: dict, c: dict, lang: str) -> str:
    rows = "".join(f'<li><span dir="auto">{name_html(x["name"], lang)} <small>×&nbsp;{int(x["qty"])}</small></span>'
                   f'<bdi>{R._esc(x["total"])}</bdi></li>' for x in conf.get("lines") or [] if isinstance(x, dict))
    if conf.get("delivery_type") == "pickup":
        where = _t(lang, "pickup_short") + (f' · {conf["pickup_address"]}' if conf.get("pickup_address") else "")
    else:
        where = zone_name({"name": conf.get("zone_name"), "name_en": conf.get("zone_name_en")}, lang)
    fee = conf.get("fee")
    # Delivery with no zone and no fee: none was set when the order was placed, which isn't the same as free.
    agree = conf.get("delivery_type") != "pickup" and not fee and not conf.get("zone_name")
    totals = (f'<p><span>{R._esc(_t(lang, "subtotal"))}</span><bdi>{R._esc(conf.get("subtotal") or "")}</bdi></p>'
              + (f'<p><span>{R._esc(_t(lang, "delivery_fee"))}' + (f' · <span dir="auto">{R._esc(where)}</span>' if where else "")
                 + f'</span><bdi>{R._esc(fee if fee else _t(lang, "agree_delivery" if agree else "free"))}</bdi></p>')
              + f'<p class="mz-co-sum-total"><span>{R._esc(_t(lang, "total_goods" if agree else "total"))}</span><bdi>{R._esc(conf.get("total") or "")}</bdi></p>')
    stage = conf.get("stage") if isinstance(conf.get("stage"), dict) else None
    stage_name = ((stage.get("name_en") if not _is_ar(lang) and stage.get("name_en") else stage.get("name"))
                  if stage else None)
    stage_html = (f'<p class="mz-order-stage">{R._esc(_t(lang, "order_stage"))}: '
                  f'<b dir="auto">{R._esc(stage_name)}</b></p>') if stage_name else ""
    # What happens next (and the shop's thank-you, which says it) is over once the order is done or cancelled.
    kind = stage.get("kind") if stage else None
    closed = kind in ("done", "cancelled")
    nxt = "".join(f'<li>{_g("check")}<span>{R._esc(_t(lang, k))}</span></li>' for k in ("next_1_agree" if agree else "next_1", "next_2", "next_3"))
    nxt_html = "" if closed else f'<h3>{R._esc(_t(lang, "next_title"))}</h3><ul class="mz-order-next">{nxt}</ul>'
    wa = _wa(_t(lang, "ask_order_text", n=conf.get("number")))
    ask = (f'<a class="mz-btn mz-btn-wa" href="{R._esc(wa)}">{_g("whatsapp")}<span>{R._esc(_t(lang, "ask_order"))}</span></a>'
           if wa else "")
    success = c.get("success_message") if isinstance(c.get("success_message"), str) and not closed else ""
    # The heading says where the order is when the address is opened again: cancelled, delivered (in
    # the shop's own words when it renamed that stage, as the account's orders do), else received.
    heading, mark, end = _t(lang, "order_done"), _g("check"), f"{nxt_html}{ask}"
    if kind == "cancelled":
        # Cancelled: how to reach the shop about it, by WhatsApp or a call when the site has them.
        heading, mark = _t(lang, "order_cancelled"), _g("x")
        tel = _ctx().get("phone") if isinstance(_ctx().get("phone"), str) else None
        how = ("cancelled_reach_both" if wa and tel else "cancelled_reach_wa" if wa
               else "cancelled_reach_call" if tel else "cancelled_reach")
        call = (f'<a class="mz-btn mz-btn-line" href="{R._esc(tel)}">{_g("phone")}'
                f'<span>{R._esc(_t(lang, "call_shop"))}</span></a>') if tel else ""
        end = (f'<p class="mz-order-reach">{R._esc(_t(lang, how))}</p>'
               + (f'<div class="mz-order-actions">{ask}{call}</div>' if ask or call else ""))
    elif kind == "done":
        heading = stage_name if stage.get("renamed") and stage_name else _t(lang, "order_delivered")
    return (f'<div class="mz-form mz-checkout mz-checkout-done mz-order-done{" mz-order-cancelled" if kind == "cancelled" else ""}"'
            f' role="status"><span class="mz-order-mark">{mark}</span><h2>{R._esc(heading)}</h2>'
            + (f'<p class="mz-form-success">{R._esc(success)}</p>' if success else "")
            + f'<p class="mz-checkout-orderno">{R._esc(_t(lang, "order_number"))}: <bdi>{R._esc(conf.get("number") or "")}</bdi></p>'
            + stage_html
            + f'<ul class="mz-order-lines">{rows}</ul><div class="mz-order-totals">{totals}</div>{end}</div>')


def block_html(ntype: str, node: dict, s: dict, c: dict, lang: str) -> str:
    if ntype == "product_listing":
        return listing_html(node, s, c, lang)
    if ntype == "product_detail":
        return detail_html(node, s, c, lang)
    if ntype == "product_rail":
        return rail_html(node, s, c, lang)
    if ntype == "category_tiles":
        return tiles_html(node, s, c, lang)
    if ntype == "shop_hero":
        return hero_html(node, s, c, lang)
    return ""
