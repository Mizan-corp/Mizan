"""Renders a published site page tree plus a theme to HTML (ADR-015 step S2,
docs/builder/page-engine.md).

Platform side only: the SDK ships the validator (app/framework/manifest.py, copied byte for
byte), not this renderer. At v0 every block renders from fixed platform templates. The document wrapper uses sandboxed Jinja2; arbitrary theme
templates are not supported by this experimental slice.

Everything the tree carries is untrusted: text is escaped, rich text and html blocks pass
through the allow-list sanitizer, and iframes exist only for video_embed's allow-listed hosts,
CSP response headers still belong to the future site service (ADR-015 D2), not this module. Blocks without per-device
visibility render on every device; the studio and the API validate with page_problems() before
a tree reaches this renderer.
"""
from __future__ import annotations

import html as _html
import re
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from urllib.parse import urlsplit

import nh3
from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

from app.framework.manifest import PAGE_BLOCKS, PAGE_BORDER, PAGE_LANGUAGE, PAGE_NODE_ID, page_url, page_problems
from app.platform.site import shop_details
from app.platform.site.addresses import LANGUAGES
from app.platform.site.outside_links import trusted_web_link
from app.platform.site.simple.kit import node_id as _kit_node_id
from app.platform.site.spoken import spoken, spoken_content
from app.platform.tenancy import clock

# «كل المنتجات» under a category's list. The kit used to write it in the heaviest style, over the page's own buttons;
# the pages shops already have are drawn in the style it writes now.
_ALL_PRODUCTS_BUTTON = _kit_node_id("category", "more/button")
# «اطلب خدمة» on the home: the only button of its section, and the kit used to write it in the black style.
_REQUEST_SERVICE_BUTTON = _kit_node_id("home", "services/button")

# Order codes the checkout block echoes on its confirmation state: what numbering.code_series gives
# (ORD-2612-0001, an activity's WO-2612-0001), older random codes (ORD-202612-4919) and those v156
# suffixed because they repeated (ORD-202612-4919-2). At most 32 characters, the column's size.
ORDER_NUMBER = re.compile(r"^(?=.{2,32}$)[A-Z](?:[A-Z0-9]|-(?=[A-Z0-9]))*[0-9]$")

# Maintenance tracking (design D5): the standard ladder's bilingual words, the site's standard
# repair ticket stages' names (a test pins the match). A result names its step itself when the
# workspace renamed it or its activity ships its own stages (step_name / step_name_en).
TRACK_STEP_LABELS = {
    "ar": {"received": "تم الاستلام", "diagnosis": "الفحص والتشخيص", "waiting_parts": "بانتظار قطع غيار",
           "repairing": "جارٍ الإصلاح", "ready": "جاهز للاستلام", "delivered": "تم التسليم",
           "cancelled": "ملغي"},
    "en": {"received": "Received", "diagnosis": "Diagnosis", "waiting_parts": "Waiting for parts",
           "repairing": "Repairing", "ready": "Ready for pickup", "delivered": "Delivered",
           "cancelled": "Cancelled"},
}
_TRACK_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TRACK_CODE = re.compile(r"^MNT-[0-9A-HJKMNP-TV-Z]{8}$")
# Under each box of the tracking form: where the customer has the code, and which of his numbers it goes with.
_TRACK_HINTS = {"code": ("مكتوب على إيصال الاستلام، زي {code}.", "It’s on the receipt you got, like {code}."),
                "phone": ("الرقم اللي سبته لما سلّمت الجهاز.", "The number you left with the device.")}
_TRACK_EXAMPLE = '<bdi dir="ltr">MNT-7K3Q9X2M</bdi>'
_TRACK_HINT_CSS = ".mz-track-hint{margin:6px 0 0;font-size:.875em;color:color-mix(in srgb,var(--foreground,#262321) 72%,transparent)}.mz-track-hint bdi{white-space:nowrap}"

# Rich text (the text block) may use these; the html block adds EXTRA_TAGS. No inline styles,
# no event handlers, no scripts: the runtime CSP forbids them, so the sanitizer drops them.
SAFE_TAGS = ("p", "br", "strong", "b", "em", "i", "u", "s", "a", "ul", "ol", "li",
             "blockquote", "code", "pre", "span")
EXTRA_TAGS = ("div", "img", "figure", "figcaption", "table", "thead", "tbody", "tr", "th", "td",
              "h2", "h3", "h4")
VOID_TAGS = ("br", "img", "hr")
# Tags whose whole content is dropped, not just the tag itself.
DROP_CONTENT = ("script", "style", "iframe", "object", "embed", "template", "svg", "math")

RTL = ("ar", "he", "fa", "ur")
# The robots meta of a page whose site asks to be indexed (meta["index"]).
INDEX_ROBOTS = "index, follow, max-image-preview:large"

# An address written into page copy, with or without a mailto: link around it. Used only to decide
# whether a text block needs Cloudflare's email opt-out markers.
_EMAIL_ADDRESS = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def _safe_href(value) -> str | None:
    return value if page_url(value, "href") else None


_NEW_TAB = ' target="_blank" rel="noopener noreferrer"'


def _new_tab(href) -> str:
    """The attributes a trusted outside link (WhatsApp, Google Maps, Facebook, Instagram;
    outside_links.py) carries: it opens in a new tab and tells the other site nothing."""
    return _NEW_TAB if trusted_web_link(href) else ""


_ANCHOR_OPEN = re.compile(r"<a\s([^>]*)>")
_ANCHOR_HREF = re.compile(r'href="([^"]*)"')


def _rich_text_new_tabs(markup: str) -> str:
    """Rich text from the sanitizer: its trusted outside links open in a new tab. The sanitizer
    already adds rel="noopener noreferrer" to every link."""
    def one(m):
        attrs = m.group(1)
        href = _ANCHOR_HREF.search(attrs)
        if not href or "target=" in attrs or not trusted_web_link(_html.unescape(href.group(1))):
            return m.group(0)
        return f'<a {attrs} target="_blank">'
    return _ANCHOR_OPEN.sub(one, markup)


def _safe_src(value) -> str | None:
    return value if page_url(value, "url") else None


def sanitize_html(markup: str, extra: tuple[str, ...] = ()) -> str:
    """HTML5 parser-based allow list. No styles, classes, events, SVG or frames."""
    if not isinstance(markup, str):
        return ""

    def attribute(tag, name, value):
        if name == "href" and not page_url(value, "href"):
            return None
        if name == "src" and not page_url(value, "url"):
            return None
        return value

    return _rich_text_new_tabs(nh3.clean(markup, tags=set(SAFE_TAGS) | set(extra),
                     clean_content_tags=set(DROP_CONTENT),
                     attributes={"a": {"href", "title"}, "img": {"src", "alt"},
                                 "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan"}},
                     attribute_filter=attribute, url_schemes={"https", "http", "mailto", "tel"},
                     strip_comments=True))


def _esc(value) -> str:
    return _html.escape(value if isinstance(value, str) else str(value), quote=True)


_ACCENT = re.compile(r"<mark>([^<]{0,120}?)</mark>")

# The only inline markup a heading may carry: the accent span, bold, italic and a line break.
# The set is fixed here, so a heading can never carry arbitrary HTML.
_INLINE = re.compile(r"<\s*(/?)\s*(mark|strong|b|em|i)\s*>|<\s*br\s*/?\s*>", re.IGNORECASE)


# Inert sample copy for the previews (Studio canvas, signed-in preview, offline render), in the
# page's language so an Arabic page never shows English placeholder text.
_SAMPLE_COPY = {
    "ar": {"recipient": "اسم المستلم &middot; العنوان", "product": "منتج للتجربة", "product2": "منتج تاني للتجربة",
           "service": "خدمة للتجربة", "service2": "خدمة تانية", "service_desc": "سطر عن الخدمة دي.",
           "service2_desc": "اللي بتشمله، بكلامك.", "price": "100 ج.م", "price2": "250 ج.م",
           "services_note": "خدمات للتجربة. الموقع المنشور بيعرض بس اللي تنشره من تاب الموقع."},
    "en": {"recipient": "Sample recipient &middot; Sample address", "product": "Sample product", "product2": "Another sample",
           "service": "Sample service", "service2": "Another service", "service_desc": "One line about this service.",
           "service2_desc": "What it covers, in your own words.", "price": "100 EGP", "price2": "250 EGP",
           "services_note": "Sample services. The published site shows only what you publish from the Website tab."},
}


def _sample(lang: str, key: str) -> str:
    return _SAMPLE_COPY["ar" if str(lang).split("-")[0] == "ar" else "en"][key]


def _accented(text: str) -> str:
    """Escape a heading's text, keeping only the bounded inline set (accent, bold, italic,
    line break). Tags with attributes, and every other tag, escape. The output is always
    balanced: an unmatched closing tag is dropped and anything left open is closed."""
    if not isinstance(text, str):
        return ""
    if "<" not in text:
        return _esc(text)
    out: list[str] = []
    open_tags: list[str] = []
    pos = 0
    for m in _INLINE.finditer(text):
        out.append(_esc(text[pos:m.start()]))
        pos = m.end()
        if m.group(2) is None:  # <br>
            out.append("<br>")
            continue
        closing, name = m.group(1) == "/", m.group(2).lower()
        if not closing:
            open_tags.append(name)
            out.append(f"<{name}>")
        elif name in open_tags:
            while open_tags and open_tags[-1] != name:
                out.append(f"</{open_tags.pop()}>")
            open_tags.pop()
            out.append(f"</{name}>")
        else:
            out.append(_esc(m.group(0)))
    out.append(_esc(text[pos:]))
    while open_tags:
        out.append(f"</{open_tags.pop()}>")
    return "".join(out)


def _settings(node: dict, device: str) -> dict:
    """Per-device settings: the device's own over the desktop defaults."""
    per = node.get("settings") or {}
    merged = dict(per.get("desktop") or {})
    if device != "desktop":
        merged.update(per.get(device) or {})
    return merged


def _content(node: dict, lang: str) -> dict:
    """A node's content in the active language only.

    An element with no variant in the page's language hides on the Arabic page rather
    than printing English, and never prints the block's authoring prompt. The English
    page is the exception the owner chose (ADR-017 Phase 2): copy written only in Arabic
    shows in Arabic there, marked lang="ar" (_render_node_inner, _in_language), the same
    way an interactive block's own title line falls back (_block_copy).
    """
    found = (node.get("content") or {}).get(lang) or {}
    return spoken_content(found)


# Blocks whose visible output is the author's copy in the served language, and the
# content key that copy lives under. A block with no copy in this language hides: its
# element used to render empty and still carry its padding and gap, which on a partly
# translated page is a band of blank space (nine of them on the Arabic home of
# allwirya-rebuild-test). Everything else carries no author copy and must keep
# rendering: an icon, a spacer, a divider, an image with a src or a registered art
# token, and a card holding only children.
_COPY_BLOCKS = {"heading": "text", "text": "html", "html": "html", "icon_list": "items",
                "gallery": "images", "button": "label", "empty_state": "title"}

# Containers lay out their children and hold no copy of their own.
_CONTAINER_BLOCKS = ("section", "columns", "column", "card", "canvas")


def _copy_renders(ntype: str, value) -> bool:
    """Whether a copy-carrying block has anything to show in the active language."""
    if ntype in ("heading", "text", "html", "button", "empty_state"):
        return isinstance(value, str) and bool(value.strip())
    if ntype == "icon_list":
        # The branch draws one row per entry that names an icon; a list of rows with
        # no icon renders nothing at all.
        return any(isinstance(e, dict) and isinstance(e.get("icon"), str) and e.get("icon")
                   for e in value or [])
    if ntype == "gallery":
        return any(isinstance(e, dict) and isinstance(e.get("src"), str) and e.get("src")
                   for e in value or [])
    return True


def _container_emptied(ntype: str, node: dict, kids: str) -> bool:
    """A container whose every child hid goes too, with its padding, gap and
    background, instead of leaving a blank band. A container with no children at all
    still renders, so an empty block the author just dropped in stays visible in the
    Studio."""
    return ntype in _CONTAINER_BLOCKS and bool(node.get("children")) and not kids


# Chrome copy for the interactive blocks: labels a visitor reads that are not the
# author's copy in the tree (a form's field labels, a cart's Total, an address book's
# Save). Each one carries its own default per language instead of printing English on
# an Arabic page. The Arabic here is the Arabic the product already ships elsewhere -
# the source is named beside each entry - and a key whose Arabic is "" has no source
# yet: it stays English and is listed in docs/studio-gap-register.md (entry 26) rather
# than invented here.
_DEFAULT_LABELS: dict[str, dict[str, tuple[str, str]]] = {
    "form": {
        "success_message": ("شكرًا ليك. هنكلمك قريب.", "Thank you."),  # service_request success_message below
        "name_label": ("الاسم", "Name"),  # service_request name_label
        "email_label": ("الإيميل", "Email"),
        "phone_label": ("رقم الموبايل", "Phone"),  # the form block's Arabic default since #390
        # A form with a phone field takes either the phone or the email (round-7 trial wording).
        "contact_needed": ("اكتب رقم موبايلك أو إيميلك", "Enter your phone number or email"),
        "message_label": ("الرسالة", "Message"),  # notifications/emails.py: «هذه الرسالة»
        "submit_label": ("إرسال", "Send"),
    },
    "account": {
        "phone_label": ("رقم الموبايل", "Phone number"),  # maintenance_track phone_label
        "signed_in_message": ("", "You are signed in."),  # gap: no Arabic source yet
        "signout_label": ("تسجيل الخروج", "Sign out"),  # AppShell.tsx: تسجيل الخروج
        "error_text": ("", "That code is not right. Try again."),  # gap: no Arabic source yet
        "code_label": ("الكود", "The code"),  # maintenance_track: «بهذا الكود»
        "verify_label": ("تأكيد", "Verify"),  # translations.ts common.confirm: تأكيد
        "send_label": ("", "Send me a code"),  # gap: no Arabic source yet
    },
    "account_addresses": {
        "label_label": ("", "Label"),  # gap: no Arabic source yet
        "name_label": ("اسم المستلم", "Recipient name"),  # الاسم + المستلم (printing/dispatch.py)
        "phone_label": ("رقم الموبايل", "Phone"),  # maintenance_track phone_label
        "address_label": ("العنوان", "Address"),  # contacts manifest: العنوان
        "default_badge": ("الأساسي", "Default"),  # core manifest: «العملة الافتراضية»
        "save_label": ("حفظ العنوان", "Save address"),  # حفظ (translations.ts) + العنوان (contacts manifest)
        "signin_text": ("", "Sign in to see your addresses."),  # gap: no Arabic source yet
        "saved_text": ("اتحفظ.", "Saved."),
        "full_text": ("", "You can save up to ten addresses."),  # gap: no Arabic source yet
        "error_text": ("", "Check the name, phone and address."),  # gap: no Arabic source yet
        "default_label": ("", "Make default"),  # gap: no Arabic source yet
        "delete_label": ("حذف", "Delete"),  # translations.ts common.delete: حذف
        "empty_text": ("", "You have not saved an address yet."),  # gap: no Arabic source yet
    },
    "account_orders": {
        "signin_text": ("", "Sign in to see your orders."),  # gap: no Arabic source yet
        "empty_text": ("", "You have not placed an order yet."),  # gap: no Arabic source yet
    },
    "wishlist_toggle": {
        "label": ("", "Save for later"),  # gap: no Arabic source yet
    },
    "account_wishlist": {
        "remove_label": ("إزالة", "Remove"),
        "signin_text": ("", "Sign in to see your saved items."),  # gap: no Arabic source yet
        "empty_text": ("", "You have not saved anything yet."),  # gap: no Arabic source yet
    },
    "services_catalog": {
        "starting_price_label": ("يبدأ من", "Starting from"),  # HelpdeskPage.tsx, the same services' screen: «يبدأ من»
        "empty_message": ("مفيش خدمات متاحة دلوقتي.", "No services are listed yet."),
    },
    "cart": {
        "total_label": ("الإجمالي", "Total"),  # as on the invoice
        "empty_message": ("السلة فاضية.", "Your cart is empty."),
        "qty_label": ("الكمية", "Quantity"),  # as on the invoice
        "update_label": ("تحديث", "Update"),  # ErrorBoundary.tsx: «تحديث الصفحة»
        "remove_label": ("إزالة", "Remove"),
        "checkout_link": ("كمّل الطلب", "Proceed to checkout"),
    },
    "add_to_cart": {
        "added_message": ("اتضاف للسلة.", "Added to your cart."),
        "view_cart": ("عرض السلة", "View cart"),  # «عرض الفروع» (branches) pattern + السلة
    },
    "checkout": {
        "success_message": ("طلبك وصلنا!", "Thank you! We will call you to confirm your order."),
        "order_label": ("رقم الطلب", "Order number"),
        # A confirmation address without its order (sf5 trial): true for whoever opens it.
        "unconfirmed_message": ("لو طلبت من المحل، هنكلمك على رقمك نأكد الطلب.",  # shop_render next_1: «هنكلمك نأكد الطلب والعنوان.»
                                "If you ordered from this shop, we will call you on your number to confirm it."),
        "name_label": ("الاسم", "Name"),  # service_request name_label
        "phone_label": ("رقم الموبايل", "Phone"),  # maintenance_track phone_label
        "address_label": ("العنوان", "Address"),  # contacts manifest: العنوان
        "notes_label": ("ملاحظات", "Notes"),  # as on the invoice
        "submit_label": ("تأكيد الطلب", "Place order"),
    },
}


# Every phone input the public renderer draws: the number keypad on a phone, the browser's
# saved number, and digits that read left to right inside an Arabic page.
_TEL_INPUT = ' type="tel" inputmode="tel" autocomplete="tel" dir="ltr"'


def _input_type(kind: str) -> str:
    return _TEL_INPUT if kind == "tel" else f' type="{kind}"'


# The node id of a form block whose post was sent back to the visitor (?form_error=), set by
# render_page for the length of one render. Only the form block reads it.
_FORM_ERROR: ContextVar[str | None] = ContextVar("mz_form_error", default=None)
# What a block may know about the page it sits on (ADR-020): the page title per language, the
# site's home link, the header search, and whether this document is a notice (404, missing
# record) whose empty state is the main heading. Set by render_document; a page rendered on its
# own (the Studio's checks, tests) has none, and the blocks fall back to their own content.
_PAGE_CTX: ContextVar[dict | None] = ContextVar("mz_page_ctx", default=None)
# The published categories' readable addresses (category id -> segment, or None for one that isn't on the site), set by
# the visitor route.
_CATEGORY_SEGMENTS: ContextVar[dict] = ContextVar("mz_category_segments", default={})
_CATEGORY_BY_ID = re.compile(r"^/category/c/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?=$|[?#])")


@contextmanager
def readable_categories(segments: dict | None):
    """While drawing, links to a category's page by its id (/category/c/<id>, what menus and buttons
    store, so a rename never breaks them) come out at its readable address (/category/<segment>)."""
    token = _CATEGORY_SEGMENTS.set(segments or {})
    try:
        yield
    finally:
        _CATEGORY_SEGMENTS.reset(token)


def _label(lang: str, value, block: str, key: str) -> str:
    """The author's own copy when they wrote it, else the block's default in the page's
    language. A key with no Arabic source yet falls back to its English default."""
    if isinstance(value, str) and value:
        return value
    ar, en = _DEFAULT_LABELS.get(block, {}).get(key, ("", ""))
    return ar if lang.split("-")[0] == "ar" and ar else en


# The Studio presets' own title and intro for each interactive block, (ar, en), exactly as
# nativePresets.ts writes them (both(...)); tests/test_preset_default_titles.py keeps the two
# in sync. Blocks inserted before the presets were bilingual carry only the English line, and
# that line is the Studio's default, not copy the owner wrote.
_PRESET_COPY: dict[str, dict[str, tuple[str, str]]] = {
    "cart": {"title": ("سلة التسوق", "Shopping cart")},
    "checkout": {"title": ("إتمام الطلب", "Checkout")},
    "maintenance_track": {"title": ("تتبع جهازك", "Track your device")},
    "account": {"title": ("حسابك", "Your account")},
    "service_request": {"title": ("اطلب خدمة", "Request a service"),
                        "intro": ("قول لنا محتاج إيه وهنكلمك.", "Tell us what you need and we will call you.")},
    "services_catalog": {"title": ("خدماتنا", "Our services")},
    "account_wishlist": {"title": ("محفوظاتي", "Saved items")},
    "account_orders": {"title": ("طلباتي", "Your orders")},
    "account_addresses": {"title": ("دفتر العناوين", "Your addresses")},
    "form": {"title": ("تواصل معنا", "Contact us")},
}


_FIRST_TAG = re.compile(r"^(\s*<[a-zA-Z][a-zA-Z0-9]*)([^>]*)>")


def _in_language(html: str, code: str) -> str:
    """Mark an element rendered in another language than the page's: its own lang, and its
    own direction unless the element already takes it from its text (dir="auto")."""
    match = _FIRST_TAG.match(html)
    if not match:
        return html
    attrs = match.group(2)
    extra = f' lang="{code}"' + ("" if " dir=" in attrs else f' dir="{"rtl" if code == "ar" else "ltr"}"')
    return match.group(1) + extra + attrs + ">" + html[match.end():]


def _block_copy(node: dict, lang: str, key: str, cls: str) -> str:
    """An interactive block's own heading line (its title, a request form's intro).

    It is the author's copy, and the Studio's presets seed it in English only, so an
    Arabic page used to drop "Our services" and leave the block headless while its labels
    read Arabic. Like a card section's plan (card_runtime.plan_for_language), the copy
    falls back to the language the block does have - the requested one first, then the
    other - rather than inventing a translation. A fallback line carries its own lang so
    it lays out in its own direction.

    A fallback that is the Studio preset's own untouched line (_PRESET_COPY) is not the
    author's copy: it renders as the preset's line in the page language instead."""
    langs = node.get("content") or {}
    preset = _PRESET_COPY.get(str(node.get("type")), {}).get(key)
    base = lang.split("-")[0]
    for code in (lang, "en", "ar"):
        value = spoken((langs.get(code) or {}).get(key))
        if isinstance(value, str) and value.strip():
            if code == lang:
                return f'<p class="{cls}">{_esc(value)}</p>'
            if preset and base in ("ar", "en") and value == preset[0 if code == "ar" else 1]:
                return f'<p class="{cls}">{_esc(preset[0 if base == "ar" else 1])}</p>'
            return f'<p class="{cls}" lang="{code}" dir="auto">{_esc(value)}</p>'
    return ""


# Language-neutral references that may fall back across languages: an image's
# src and a button's href. Fallback applies only when the active language never
# set the key; an explicit empty value is respected, so a deliberately blank
# link or image stays blank. Body copy falls back only on the English page, and only to
# Arabic (_render_node_inner); on the Arabic page a copy-carrying block with no Arabic
# hides (_COPY_BLOCKS).
def _content_ref(node: dict, lang: str, key: str):
    langs = node.get("content") or {}
    active = langs.get(lang) or {}
    if key in active:
        return active.get(key)
    for other in ("en", "ar"):
        if other == lang:
            continue
        other_content = langs.get(other) or {}
        if key in other_content:
            return other_content.get(key)
    return None


_SPACER_PX = {"none": 0, "xs": 8, "s": 16, "m": 32, "l": 64, "xl": 128}

# Bounded inline icon set for icon_list blocks: no icon font, no network fetch.
# Mirrored in system/erp/frontend/src/platform/site/studio/nativeIcons.tsx (ICON_MARKUP); keep entries identical.
_ICON_MARKUP = {
    "Wrench": '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18v3h3l6.3-6.3a4 4 0 0 0 5.4-5.4l-2.8 2.8-2-2 2.8-2.8z"/>',
    "Laptop": '<rect x="4" y="5" width="16" height="10" rx="1.5"/><path d="M2 19h20"/>',
    "Smartphone": '<rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18.5h2"/>',
    "ShieldCheck": '<path d="M12 3l7 3v5c0 4.5-3 7.6-7 9-4-1.4-7-4.5-7-9V6l7-3z"/><path d="M9 12l2 2 4-4"/>',
    "Truck": '<path d="M1.5 7H14v9H1.5z"/><path d="M14 10h4l3 3v3h-7"/><circle cx="6" cy="18" r="1.6"/><circle cx="17.5" cy="18" r="1.6"/>',
    "Check": '<path d="M4 12.5l5 5L20 6.5"/>',
    "Star": '<path d="M12 3l2.7 5.6 6.1.8-4.5 4.2 1.1 6-5.4-2.9L6.6 19.6l1.1-6L3.2 9.4l6.1-.8z"/>',
    "Headphones": '<path d="M4 14v-2a8 8 0 0 1 16 0v2"/><path d="M4 14h3v6H6a2 2 0 0 1-2-2v-4z"/><path d="M20 14h-3v6h1a2 2 0 0 0 2-2v-4z"/>',
    "Cpu": '<rect x="7" y="7" width="10" height="10" rx="1.5"/><rect x="10.5" y="10.5" width="3" height="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>',
    "BatteryCharging": '<rect x="2" y="7" width="16" height="10" rx="2"/><path d="M22 11v2"/><path d="M11 9l-2.5 3.5H11l-1 3 4-4.5h-2.5L13 9z"/>',
    "Camera": '<path d="M4 7h3l2-2h6l2 2h3v12H4z"/><circle cx="12" cy="13" r="3.2"/>',
    "Home": '<path d="M3 11l9-8 9 8"/><path d="M5 9.5V20h14V9.5"/>',
    "Mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3.5 7l8.5 6 8.5-6"/>',
    "MapPin": '<path d="M12 21s-6-5.2-6-10a6 6 0 0 1 12 0c0 4.8-6 10-6 10z"/><circle cx="12" cy="11" r="2.2"/>',
    "ArrowRight": '<path d="M4 12h16"/><path d="M13 5l7 7-7 7"/>',
    "Sparkles": '<path d="M12 4l1.7 4.3L18 10l-4.3 1.7L12 16l-1.7-4.3L6 10l4.3-1.7z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
    "Clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "CreditCard": '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20"/>',
    "Package": '<path d="M12 3l8 4v10l-8 4-8-4V7z"/><path d="M4 7l8 4 8-4"/><path d="M12 11v10"/>',
    "Heart": '<path d="M12 20s-7-4.4-9-9a5 5 0 0 1 9-3 5 5 0 0 1 9 3c-2 4.6-9 9-9 9z"/>',
    "ShoppingBag": '<path d="M16 10a4 4 0 0 1-8 0M3.103 6.034h17.794M3.4 5.467a2 2 0 0 0-.4 1.2V20a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6.667a2 2 0 0 0-.4-1.2l-2-2.667A2 2 0 0 0 17 2H7a2 2 0 0 0-1.6.8z"/>',
    "BookOpen": '<path d="M12 5v16M20.001 19A2 2 0 0022 17V5a2 2 0 00-1.999-2L16 3.002A5 5 0 0012 5a5 5 0 00-4-2H4a2 2 0 00-2 2v12a2 2 0 001.999 2H8a5 5 0 014 2 5 5 0 014-2z"/>',
    "Stethoscope": '<path d="M11 2v2M5 2v2M5 3H4a2 2 0 0 0-2 2v4a6 6 0 0 0 12 0V5a2 2 0 0 0-2-2h-1M8 15a6 6 0 0 0 12 0v-3"/><circle cx="20" cy="10" r="2"/>',
    "HardDriveDownload": '<path d="M12 2v8M16 6l-4 4-4-4"/><rect width="20" height="8" x="2" y="14" rx="2"/><path d="M6 18h.01M10 18h.01"/>',
    "MemoryStick": '<path d="M12 12v-2M12 18v-2M16 12v-2M16 18v-2M2 11h1.5M20 18v-2M20.5 11H22M4 18v-2M8 12v-2M8 18v-2"/><rect x="2" y="6" width="20" height="10" rx="2"/>',
    "MonitorCog": '<path d="M12 17v4M14.305 7.53l.923-.382M15.228 4.852l-.923-.383M16.852 3.228l-.383-.924M16.852 8.772l-.383.923M19.148 3.228l.383-.924M19.53 9.696l-.382-.924M20.772 4.852l.924-.383M20.772 7.148l.924.383M22 13v2a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7M8 21h8"/><circle cx="18" cy="6" r="3"/>',
    "Network": '<rect x="16" y="16" width="6" height="6" rx="1"/><rect x="2" y="16" width="6" height="6" rx="1"/><rect x="9" y="2" width="6" height="6" rx="1"/><path d="M5 16v-3a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v3M12 12V8"/>',
    "Globe": '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20M2 12h20"/>',
    "Building2": '<path d="M10 12h4M10 8h4M14 21v-3a2 2 0 0 0-4 0v3M6 10H4a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-2M6 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16"/>',
    "MessageCircle": '<path d="M2.992 16.342a2 2 0 0 1 .094 1.167l-1.065 3.29a1 1 0 0 0 1.236 1.168l3.413-.998a2 2 0 0 1 1.099.092 10 10 0 1 0-4.777-4.719"/>',
    "Banknote": '<rect width="20" height="12" x="2" y="6" rx="2"/><circle cx="12" cy="12" r="2"/><path d="M6 12h.01M18 12h.01"/>',
    "Fan": '<path d="M10.827 16.379a6.082 6.082 0 0 1-8.618-7.002l5.412 1.45a6.082 6.082 0 0 1 7.002-8.618l-1.45 5.412a6.082 6.082 0 0 1 8.618 7.002l-5.412-1.45a6.082 6.082 0 0 1-7.002 8.618l1.45-5.412ZM12 12v.01"/>',
    "KeyRound": '<path d="M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4zM16.5 7.5h.01"/>',
    "Keyboard": '<path d="M10 8h.01M12 12h.01M14 8h.01M16 12h.01M18 8h.01M6 8h.01M7 16h10M8 12h.01"/><rect width="20" height="16" x="2" y="4" rx="2"/>',
    "Monitor": '<rect width="20" height="14" x="2" y="3" rx="2"/><path d="M8 21h8M12 17v4"/>',
    "PlugZap": '<path d="M6.3 20.3a2.4 2.4 0 0 0 3.4 0L12 18l-6-6-2.3 2.3a2.4 2.4 0 0 0 0 3.4ZM2 22l3-3M7.5 13.5 10 11M10.5 16.5 13 14M18 3l-4 4h6l-4 4"/>',
}
_ICON_MARKUP["Search"] = '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>'
_ICON_MARKUP["Phone"] = '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>'
_ICON_FALLBACK = '<circle cx="12" cy="12" r="5"/>'


def _icon_svg(name: str) -> str:
    # Unknown stored names render as a dot; markup values are a fixed allowlist, never user input.
    inner = _ICON_MARKUP.get(name, _ICON_FALLBACK)
    return ('<svg class="mz-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            f"{inner}</svg>")


# A line the contact_form preset used to carry was written to the owner («يرسل الزوار رسائلهم من هذا
# النموذج، وتقرأ كل رسالة في تاب الموقع.»), and pages made from it showed it to visitors. A text block
# whose whole copy is still exactly that line reads as the visitor line the preset carries now.
_OWNER_COPY = {
    "<p>Visitors send a message through this form; you read every message in the Website tab.</p>": "en",
    "<p>Visitors send a message through the form below; you read every message in the Website tab.</p>": "en",
    "<p>يرسل الزوار رسائلهم من هذا النموذج، وتقرأ كل رسالة في تاب الموقع.</p>": "ar",
}
VISITOR_CONTACT_LINE = {
    "en": "<p>Send us your question or what you need, and we will get back to you soon.</p>",
    "ar": "<p>ابعتلنا سؤالك أو اللي محتاجه، وهنرد عليك في أقرب وقت.</p>",
}


def _visitor_copy(html_in, lang: str):
    if isinstance(html_in, str) and html_in.strip() in _OWNER_COPY:
        return VISITOR_CONTACT_LINE[_OWNER_COPY[html_in.strip()]]
    return html_in


_DELIVERY_ERRORS = {
    "zone": ("اختار هتستلم إزاي: التوصيل لمنطقتك أو الاستلام من المحل.",
             "Choose how you get your order: delivery to your area or pickup at the shop."),
    "address": ("اكتب العنوان اللي هنوصّل عليه.", "Write the address we deliver to."),
}


def _delivery_choices(delivery: dict, lang: str, node_id: str, chosen: str | None = None,
                      error: str | None = None) -> str:
    """The checkout's delivery choices (ADR-020 P2-D4): one radio per active zone with what it
    costs for this cart (free when the cart reaches the zone's free-above), and pickup. The fee is
    worked out on the server again when the order is placed; this only tells the visitor."""
    from decimal import Decimal, InvalidOperation

    from app.framework.storefront_runtime import ProjectionInvalid
    from app.framework.storefront_values import money_display, money_value

    ar = lang == "ar"
    currency = delivery.get("currency") if isinstance(delivery.get("currency"), str) else "EGP"

    def amount(value) -> str:
        try:
            return money_display(money_value(Decimal(str(value)), currency), lang)
        except (InvalidOperation, TypeError, ValueError, ProjectionInvalid):
            return str(value)

    options = []
    zones = [z for z in delivery.get("zones") or [] if isinstance(z, dict) and isinstance(z.get("id"), str)]
    for z in zones:
        name = (z.get("name_en") if not ar and z.get("name_en") else z.get("name")) or ""
        charge = z.get("charge", z.get("fee"))
        try:
            free = Decimal(str(charge)) == 0
        except (InvalidOperation, TypeError, ValueError):
            free = False
        cost = ("التوصيل مجاني" if ar else "Free delivery") if free else amount(charge)
        from app.platform.site.delivery import zone_days_text
        notes = [zone_days_text(z, lang)]
        if z.get("free_above") and not free:
            notes.append(f"مجاني للطلبات من {amount(z['free_above'])}" if ar
                         else f"Free on orders from {amount(z['free_above'])}")
        options.append(("zone:" + z["id"], name, cost, " · ".join(n for n in notes if n)))
    shop = delivery.get("pickup")
    if isinstance(shop, dict):
        where = (shop.get("address_en") if not ar and shop.get("address_en") else shop.get("address")) or ""
        from app.platform.site.delivery import pickup_days_text
        options.append(("pickup", "استلام من المحل" if ar else "Pickup at the shop",
                        "من غير مصاريف" if ar else "No fee",
                        " · ".join(n for n in (where, pickup_days_text(delivery.get("lead"), lang, shop)) if n)))
    if not options:
        return ""
    legend = "هتستلم إزاي؟" if ar else "How do you get it?"
    # The visitor's own choice when the form comes back refused (sf7 trial), else the first.
    pick = next((i for i, o in enumerate(options) if o[0] == chosen), 0)
    rows = []
    for i, (value, name, cost, note) in enumerate(options):
        field_id = f"mz-f-{node_id}-delivery-{i}"
        checked = " checked" if i == pick else ""
        if error and i == pick:
            checked += " autofocus"
        # mz-dopt-<i>: the summary beside the form shows option i's fee and total while it is
        # chosen (CSS :has, no script; shop_render.checkout_steps).
        rows.append(f'<label class="mz-delivery-option" for="{_esc(field_id)}">'
                    f'<input type="radio" class="mz-dopt-{i}" id="{_esc(field_id)}" name="delivery" value="{_esc(value)}" required{checked}>'
                    f'<span class="mz-delivery-name" dir="auto">{_esc(name)}</span>'
                    f'<span class="mz-delivery-cost">{_esc(cost)}</span>'
                    + (f'<span class="mz-delivery-note" dir="auto">{_esc(note)}</span>' if note else "")
                    + '</label>')
    if error:
        err_id = f"mz-f-{node_id}-delivery-err"
        return (f'<fieldset class="mz-form-field mz-delivery" role="radiogroup" aria-invalid="true" '
                f'aria-describedby="{_esc(err_id)}"><legend class="mz-form-label">{_esc(legend)}</legend>'
                f'<p class="mz-form-error mz-field-error" id="{_esc(err_id)}">{_esc(error)}</p>'
                + "".join(rows) + '</fieldset>')
    return (f'<fieldset class="mz-form-field mz-delivery"><legend class="mz-form-label">{_esc(legend)}</legend>'
            + "".join(rows) + '</fieldset>')


# The checkout's delivery choices (ADR-020 P2-D4), added to a page only when its checkout offers them.
_DELIVERY_CSS = (".mz-delivery{border:0;padding:0;margin:0;display:grid;gap:8px;min-width:0}"
                 ".mz-delivery legend{padding:0;margin:0 0 6px}"
                 ".mz-delivery-option{display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:2px 10px;"
                 "min-height:52px;padding:10px 14px;border:1px solid color-mix(in srgb,var(--foreground,#262321) 22%,transparent);"
                 "border-radius:var(--radius,8px);background:var(--card,#fff);cursor:pointer}"
                 ".mz-delivery-option:has(input:checked){border-color:var(--primary,#651E2C);"
                 "box-shadow:0 0 0 1px var(--primary,#651E2C) inset}"
                 ".mz-delivery-option input{width:20px;height:20px;margin:0;accent-color:var(--primary,#651E2C)}"
                 ".mz-delivery-name{font-weight:600}.mz-delivery-cost{font-weight:700;font-variant-numeric:tabular-nums}"
                 ".mz-delivery-note{grid-column:2/-1;font-size:14px;color:color-mix(in srgb,var(--foreground,#262321) 70%,transparent)}")


def _updates_question(shop, lang: str, node_id: str, answer: str | None = None) -> str:
    """May the shop write to them about this order (platform/messaging)? It names the shop, comes with
    no answer chosen and may be left blank: that is never read as a yes, and never holds the order."""
    ar = lang == "ar"
    name = f'<bdi>{_esc(shop)}</bdi>' if isinstance(shop, str) and shop.strip() else ("المحل" if ar else "the shop")
    legend = (f"تحب {name} يبعتلك أخبار طلبك على واتساب؟" if ar
              else f"Would you like {name} to send you updates about your order on WhatsApp?")
    options = "".join(
        f'<label class="mz-updates-option" for="{_esc(f"mz-f-{node_id}-updates-{value}")}">'
        f'<input type="radio" id="{_esc(f"mz-f-{node_id}-updates-{value}")}" name="updates" value="{value}"'
        f'{" checked" if answer == value else ""}><span>{label}</span></label>'
        for value, label in (("yes", "أيوه" if ar else "Yes"), ("no", "لأ" if ar else "No")))
    return (f'<fieldset class="mz-form-field mz-updates"><legend class="mz-form-label">{legend}</legend>'
            f'<div class="mz-updates-options">{options}</div></fieldset>')


_UPDATES_CSS = (".mz-updates{border:0;padding:0;margin:0;min-width:0}.mz-updates legend{padding:0;margin:0 0 6px}"
                ".mz-updates-options{display:flex;gap:8px}"
                ".mz-updates-option{display:flex;align-items:center;gap:10px;min-height:44px;padding:8px 18px 8px 14px;"
                "border:1px solid color-mix(in srgb,var(--foreground,#262321) 22%,transparent);"
                "border-radius:var(--radius,8px);background:var(--card,#fff);cursor:pointer}"
                "[dir=rtl] .mz-updates-option{padding:8px 14px 8px 18px}"
                ".mz-updates-option:has(input:checked){border-color:var(--primary,#651E2C);"
                "box-shadow:0 0 0 1px var(--primary,#651E2C) inset}"
                ".mz-updates-option input{width:20px;height:20px;margin:0;accent-color:var(--primary,#651E2C)}")


# The account block's code step (sf9 trial): where the code went, how long it lives, a new one.
_ACCOUNT_CODE_CSS = (".mz-account-sent{margin:0}.mz-account-sent bdi,.mz-account-change{white-space:nowrap}"
                     ".mz-account-hint{margin:0;font-size:14px;"
                     "color:color-mix(in srgb,var(--foreground,#262321) 72%,transparent)}"
                     ".mz-account-change{color:inherit;font-weight:650;text-decoration:underline}"
                     ".mz-account-resend{margin:0}.mz-account-resend .mz-button{margin:0;font:inherit;cursor:pointer}")


def _code_sent_html(sent: dict, lang: str) -> str:
    """«بعتنالك كود على واتساب على +20 100 ••• ••67» when the system sent it; «المحل هيتواصل معاك على
    … ويقولك الكود» when the shop passes it on from its list (the code stays there until it is
    used). Then the code's life, when a new one may be asked for, and the way back to the number."""
    ar = lang.split("-")[0] == "ar"
    number = f'<bdi dir="ltr">{_esc(sent.get("masked") or "")}</bdi>'
    if sent.get("via") == "whatsapp":
        line = f"بعتنالك كود على واتساب على {number}." if ar else f"We sent a code on WhatsApp to {number}."
    else:
        line = (f"المحل هيتواصل معاك على {number} ويقولك الكود." if ar
                else f"The shop will contact you on {number} with your code.")
    minutes = sent.get("minutes") if isinstance(sent.get("minutes"), int) else 5
    life = (f"الكود صالح {minutes} دقايق." if ar else f"The code works for {minutes} minutes.")
    if not sent.get("can_resend"):
        wait = sent.get("resend_after") if isinstance(sent.get("resend_after"), int) else 60
        after = (("دقيقة" if wait == 60 else f"{wait} ثانية") if ar
                 else ("a minute" if wait == 60 else f"{wait} seconds"))
        life += (f" تقدر تطلب كود جديد بعد {after}." if ar else f" You can ask for a new code after {after}.")
    change = "غيّر الرقم" if ar else "Change number"
    return (f'<p class="mz-form-success mz-account-sent" role="status">{line}</p>'
            f'<p class="mz-account-hint">{_esc(life)} '
            f'<a class="mz-account-change" href="?lang={_esc(lang)}">{change}</a></p>')


def _code_resend_html(sent: dict, lang: str, base: str, honeypot: str) -> str:
    """«ابعت تاني» once the request route takes a new code for the number (its cooldown is over)."""
    if not sent.get("can_resend"):
        return ""
    ar = lang.split("-")[0] == "ar"
    return (f'<form class="mz-account-resend" method="post" action="{_esc(base)}/code?lang={_esc(lang)}">'
            f'<input type="hidden" name="phone" value="{_esc(sent.get("phone") or "")}">' + honeypot
            + '<button class="mz-button mz-button-ghost" type="submit">'
            + ("ابعت تاني" if ar else "Send again") + '</button></form>')


# The signed-in account block's way to delete the account, and the step that asks first.
_ACCOUNT_DELETE_CSS = (".mz-account-delete-link{margin:8px 0 0;font-size:14px}"
                       ".mz-account-delete-link a{color:#b42318;text-decoration:underline}"
                       ".mz-account-delete-title{margin:0;font-weight:700;font-size:18px}"
                       ".mz-account-hint{margin:0;font-size:14px;"
                       "color:color-mix(in srgb,var(--foreground,#262321) 72%,transparent)}"
                       ".mz-account-delete{display:flex;flex-wrap:wrap;align-items:center;gap:12px 20px}"
                       ".mz-account-delete .mz-account-delete-yes{margin:0;border:0;cursor:pointer;font:inherit;"
                       "background:#b42318;color:#fff}"
                       ".mz-account-delete-no{color:inherit;font-weight:650;text-decoration:underline;"
                       "min-height:44px;display:inline-flex;align-items:center}")


def _account_delete_confirm_html(lang: str, base: str, honeypot: str) -> str:
    """The account block asking before the visitor deletes their account: what goes, what stays
    with the shop, a POST that says yes and the way back."""
    ar = lang.split("-")[0] == "ar"
    title = "تحذف حسابك؟" if ar else "Delete your account?"
    body = ("هنمسح حسابك ورقمك وعناوينك ومحفوظاتك، وهتخرج من الموقع. الطلبات اللي عملتها هتفضل عند المحل "
            "بالاسم والرقم اللي اتسجلوا عليها." if ar else
            "We'll delete your account, your number, your addresses and your saved products, and sign you "
            "out. Orders you placed stay with the shop, with the name and number they were placed under.")
    yes = "أيوه، احذف حسابي" if ar else "Yes, delete my account"
    no = "لا، ارجع" if ar else "No, go back"
    return (f'<p class="mz-account-delete-title" role="alert">{title}</p><p class="mz-account-hint">{body}</p>'
            f'<form class="mz-account-delete" method="post" action="{_esc(base)}/delete?lang={_esc(lang)}">'
            '<input type="hidden" name="confirm" value="yes">' + honeypot
            + f'<button class="mz-button mz-button-primary mz-account-delete-yes" type="submit">{yes}</button>'
            + f'<a class="mz-account-delete-no" href="?lang={_esc(lang)}">{no}</a></form>')


# A refused checkout (sf7 trial): the reason beside the field it is about, a short summary on top.
_CHECKOUT_ERROR_CSS = (".mz-form-error{margin:0;padding:10px 14px;border-radius:var(--radius,8px);color:#b42318;"
                       "background:#fef3f2;border:1px solid #fecdca;font-size:15px;line-height:1.5}"
                       ".mz-form-summary a{color:inherit;font-weight:700;text-decoration:underline}"
                       ".mz-field-error{padding:0;border:0;background:none;font-size:14px}"
                       ".mz-form-input[aria-invalid=true]{border-color:#d92d20;box-shadow:0 0 0 1px #d92d20 inset}"
                       ".mz-delivery[aria-invalid=true] .mz-delivery-option{border-color:#fda29b}")


# A refused form opens at the field to correct: its label and the page's sticky header stay above it.
# In the one-line form the fields keep their line when one of them has an error under it.
_FORM_REFUSED_CSS = (".mz-form-input{scroll-margin-top:190px}.mz-form-field .mz-form-error{margin-top:8px}"
                     ".mz-form-inline{align-items:flex-start}@media(min-width:1100px){.mz-form-inline .mz-form-submit{margin-top:30px}}")
_FORM_SENT_CSS = ".mz-form-success{scroll-margin-top:190px}"


def _checkout_error(error, lang: str) -> tuple[str | None, str]:
    """A refused checkout's reason (public_cart.CHECKOUT_REFUSALS): the field it is about (None:
    the order as a whole) and what to do, in the page's language. ("", "") for anything else."""
    ar = lang == "ar"
    if error == "phone":
        from app.platform.settings.countries import phone
        return "phone", phone.invalid_message(lang, (_PAGE_CTX.get() or {}).get("country"))
    if error == "name":
        return "name", "اكتب اسمك." if ar else "Write your name."
    if error == "address":
        return "address", _DELIVERY_ERRORS["address"][0 if ar else 1]
    if error == "zone":
        return "delivery", _DELIVERY_ERRORS["zone"][0 if ar else 1]
    if error == "checkout_items":
        # `_blocked_notice` names them; by the time the page is drawn they may be back.
        return None, "الطلب ما اتبعتش. راجعه وابعته تاني." if ar else "Your order wasn't sent. Check it and send it again."
    if error == "empty":
        return None, ("الطلب ما اتبعتش: السلة فاضية. اختار منتج الأول." if ar
                      else "Your order wasn't sent: your cart is empty. Choose a product first.")
    if error == "busy":
        return None, ("حاولت كتير ورا بعض. استنى دقيقة وجرّب تاني." if ar
                      else "Too many tries in a row. Wait a minute and try again.")
    return None, ""


# In place of every way to order a medicine sold by prescription (inventory/storefront/medicines.py).
BY_PRESCRIPTION = ("بيتصرف بروشتة من الصيدلية", "Sold at the pharmacy, with a prescription")

# What the shop can't sell now, in the cart and on the checkout; only on pages that say it.
_BLOCKED_CSS = (".mz-cart-line-out .mz-cart-name{opacity:.7}.mz-cart-line:has(.mz-cart-out) .mz-button{margin:0}"
                # Above the storefront checkout's summary too, which a phone draws before the form.
                ".mz-checkout-sf>.mz-blocked{grid-column:1/-1;order:-2}"
                ".mz-cart-out{flex-basis:100%;margin:0;color:#b42318;font-size:14px;line-height:1.5}"
                ".mz-blocked{display:grid;gap:10px;padding:14px;border-radius:var(--radius,8px);color:#7a271a;"
                "background:#fef3f2;border:1px solid #fecdca;font-size:15px;line-height:1.55}"
                ".mz-blocked p{margin:0}.mz-blocked-title{font-weight:700}"
                ".mz-blocked ul{margin:0;padding:0;list-style:none;display:grid;gap:8px}"
                ".mz-blocked b{display:block;overflow-wrap:anywhere}"
                ".mz-blocked-ways{display:flex;flex-wrap:wrap;align-items:center;gap:6px 16px}"
                ".mz-blocked-ways .mz-button{margin:0;border:0;min-height:44px;font:inherit;font-weight:650;cursor:pointer}"
                ".mz-blocked-ways a{display:inline-flex;align-items:center;min-height:44px;color:inherit;font-weight:650;"
                "text-decoration:underline}")
_BLOCKED_WHY = {
    "gone": ("مبقاش معروض في المتجر", "No longer in the shop"),
    "price": ("من غير سعر دلوقتي", "Has no price right now"),
    "prescription": BY_PRESCRIPTION,
    "sold_out": ("خلص من عندنا", "Sold out"),
    "too_many": ("طلبت {n}، والمتاح {left} بس", "You asked for {n}, and only {left} left"),
}
_BLOCKED_NAMELESS = ("منتج اتشال من المتجر", "A product removed from the shop")


def _says_blocked(cart, checkout) -> bool:
    return bool(isinstance(checkout, dict) and checkout.get("blocked")) or (
        isinstance(cart, dict) and bool(cart.get("unavailable") or any(x.get("problem") for x in cart.get("lines") or [])))


def _blocked_why(line: dict, ar: bool) -> str:
    why = _BLOCKED_WHY.get(line.get("problem")) or _BLOCKED_WHY["gone"]
    return why[0 if ar else 1].replace("{n}", str(line.get("qty") or "")).replace("{left}", str(line.get("left") or ""))


def _blocked_notice(checkout, refused: bool, lang: str, link_base: str | None, link_lang: str | None, form_id: str) -> str:
    """What in the cart the shop can't sell now: each product and why, then the ways on (buttons of the form
    itself, so what the visitor typed goes with them): with as many as there are, without those products, and
    the cart. "" when all of it can be ordered."""
    lines = checkout.get("blocked") if isinstance(checkout, dict) else None
    if not lines:
        return ""
    ar = lang.split("-")[0] == "ar"
    fewer = [x for x in lines if x.get("problem") == "too_many"]
    if len(fewer) == len(lines):
        title = "المتاح أقل من اللي طلبته:" if ar else "There is less than you asked for:"
        if refused:
            title = ("الطلب ما اتبعتش. " if ar else "Your order wasn't sent. ") + title
    elif refused:
        title = "الطلب ما اتبعتش. فيه حاجة في سلتك مش متاحة:" if ar else "Your order wasn't sent. Something in your cart isn't available:"
    else:
        title = "فيه حاجة في سلتك مش متاحة دلوقتي:" if ar else "Something in your cart isn't available right now:"
    items = "".join(f'<li><b dir="auto">{_esc(x.get("name") or _BLOCKED_NAMELESS[0 if ar else 1])}</b>'
                    f'{_esc(_blocked_why(x, ar))}</li>' for x in lines)
    ways, rest, one = "", "", len(lines) == 1

    def way(name: str, value: str, words: str) -> str:
        return (f'<button class="mz-button mz-button-{"ghost" if ways else "primary"}" type="submit" form="{_esc(form_id)}" '
                f'name="{name}" formnovalidate value="{_esc(value)}">{words}</button>')

    if checkout.get("can_go_on"):
        if fewer:
            ways += way("left", ",".join(f'{x["id"]}:{x["left"] if x in fewer else 0}' for x in lines),
                        (f'كمّل الطلب بالمتاح ({lines[0]["left"]})' if one else "كمّل الطلب بالمتاح") if ar
                        else (f'Order with the {lines[0]["left"]} left' if one else "Order with what is left"))
        if checkout.get("can_go_without"):
            ways += way("without", ",".join(x["id"] for x in lines),
                        ("كمّل الطلب من غيره" if one else "كمّل الطلب من غيرهم") if ar
                        else ("Order without it" if one else "Order without them"))
    else:
        rest = f'<p>{"مفيش حاجة تانية في السلة تتطلب." if ar else "There is nothing else in your cart to order."}</p>'
        ways = f'<a href="{_esc(_site_link("/", link_base, link_lang))}">{"ارجع للمتجر" if ar else "Back to the shop"}</a>'
    href = checkout.get("cart_href")
    if isinstance(href, str) and href.startswith("/") and not href.startswith("//"):
        ways += f'<a href="{_esc(_site_link(href, link_base, link_lang))}">{"افتح السلة" if ar else "Open your cart"}</a>'
    return (f'<div class="mz-blocked" role="alert"><p class="mz-blocked-title">{title}</p><ul>{items}</ul>{rest}'
            f'<div class="mz-blocked-ways">{ways}</div></div>')


def _phone_notice(lang: str) -> str:
    """The country profile's "write a number like this" (E1-03): a site form whose phone the
    profile refused answers with it, in the page's language and the page's workspace country."""
    from app.platform.settings.countries import phone

    text = phone.invalid_message(lang, (_PAGE_CTX.get() or {}).get("country"))
    return f'<p class="mz-form-error" role="alert">{_esc(text)}</p>'


def _cart_notice(cart, lang: str, code: str = "stock") -> str:
    """The visitor-facing reason a cart action was refused.

    Only a reason code this backend set can produce it - the value never comes
    from the visitor's request, so nothing here is reflected input.

    `code` is which refusal this block answers for: "stock" is an add,
    "cart_stock" a quantity changed in the cart. One refusal gets one notice: the block that holds the button
    the visitor pressed says it, and the other blocks on the page stay quiet
    instead of repeating it. A refused checkout answers on its own form
    (`_checkout_error`).
    """
    if not isinstance(cart, dict):
        return ""
    error = cart.get("error")
    if error == code == "cart_stock":
        message = ("الكمية اللي طلبتها أكتر من المتاح، فسيبناها زي ما كانت." if lang == "ar"
                   else "You asked for more than we have, so the quantity stays as it was.")
        return f'<p class="mz-form-error" role="alert">{_esc(message)}</p>'
    if error == "price" and code == "stock":
        message = ("المنتج ده لسه من غير سعر. كلّمنا نقولك سعره." if lang == "ar"
                   else "This product has no price yet. Contact us for it.")
        return f'<p class="mz-form-error" role="alert">{_esc(message)}</p>'
    if error == "prescription" and code == "stock":
        return f'<p class="mz-form-error" role="alert">{_esc(BY_PRESCRIPTION[0 if lang == "ar" else 1])}</p>'
    if error != code:
        return ""
    message = ("الكمية المطلوبة أكتر من المتاح في المخزن." if lang == "ar"
               else "The requested quantity is more than we have in stock.")
    return f'<p class="mz-form-error" role="alert">{_esc(message)}</p>'


def _added_notice(cart, product, lang: str, link_base: str | None, link_lang: str | None) -> str:
    """The confirmation an accepted add leaves beside the button that was pressed.

    The cart router redirects back with the product id it just added; the visitor route
    passes it on as cart["added"] only after checking it is a canonical uuid, and only
    the add block for that same product answers, so a listing of many add buttons says
    it once, in the right place. The copy is fixed, never request text. The link to the
    cart page is the site's own published cart page, chosen by the server.
    """
    if not isinstance(cart, dict) or not isinstance(product, str) or cart.get("added") != product:
        return ""
    message = _esc(_label(lang, None, "add_to_cart", "added_message"))
    href = cart.get("cart_href")
    link = ""
    if isinstance(href, str) and href.startswith("/") and not href.startswith("//"):
        link = (f' <a class="mz-addcart-viewcart" href="{_esc(_site_link(href, link_base, link_lang))}">'
                f'{_esc(_label(lang, None, "add_to_cart", "view_cart"))}</a>')
    return f'<p class="mz-form-success mz-addcart-added" role="status">{message}{link}</p>'


# A repair's price in a tracking result, with the page that shows one (every other page stays as it was).
_TRACK_PRICE_CSS = (".mz-track-price{margin-top:14px;padding:14px 16px;border:1px solid color-mix(in srgb,var(--foreground,#262321) 18%,transparent);"
                    "border-radius:var(--radius,8px)}.mz-track-price p{margin:0 0 8px}.mz-track-price p:last-child{margin-bottom:0}"
                    ".mz-track-amount{font-weight:700;font-size:1.15em}.mz-track-answer{display:flex;flex-wrap:wrap;gap:10px;margin:0}"
                    ".mz-track-answer .mz-button{min-height:44px;margin:0;font:inherit;font-weight:600;border:0;cursor:pointer}")


def _track_day(value: object, lang: str) -> str:
    """A day in a tracking result («2026-12-29») as it is written, «29 ديسمبر 2026»; "" for anything else."""
    from app.platform.printing.sheet import day

    try:
        return day(value, lang) if isinstance(value, str) and _TRACK_DATE.fullmatch(value) else ""
    except ValueError:
        return ""


def _track_branch(result: dict, lang: str) -> str:
    """Which of the shop's branches to collect it from, when the module says (`branch`: name, address, phone)."""
    where = result.get("branch")
    name, address, phone = ((where.get(k) or "") if isinstance(where, dict) else "" for k in ("name", "address", "phone"))
    if not name:
        return ""
    lines = [f'<b>{"الاستلام من" if lang == "ar" else "Collect it from"}: <bdi>{_esc(name)}</bdi></b>']
    if address:
        lines.append(f"<bdi>{_esc(address)}</bdi>")
    if dial := re.sub(r"[^0-9+]", "", phone):
        lines.append(f'<a href="tel:{dial}"><bdi dir="ltr">{_esc(phone)}</bdi></a>')
    return f'<p class="mz-track-branch">{"<br>".join(lines)}</p>'


def _track_warranty(result: dict, lang: str) -> str:
    """The last day a repair's warranty covers, when the module says (`warranty`: until, over)."""
    cover = result.get("warranty")
    until = _track_day(cover.get("until"), lang) if isinstance(cover, dict) else ""
    if not until:
        return ""
    if cover.get("over"):
        what = "انتهى ضمان الإصلاح يوم" if lang == "ar" else "The repair warranty ended on"
    else:
        what = "ضمان الإصلاح حتى" if lang == "ar" else "Repair warranty until"
    return f'<p class="mz-track-warranty">{what} <b><bdi>{_esc(until)}</bdi></b></p>'


def _track_paid(result: dict, lang: str) -> str:
    """What the customer paid so far and what is left of the price, when the module says (`paid`: amount, left, currency)."""
    from app.platform.settings.countries import money

    paid = result.get("paid")
    if not isinstance(paid, dict):
        return ""
    ar = lang == "ar"

    def line(what: str, amount) -> str:
        return f"{what}: <bdi>{_esc(money.format(amount, lang, paid.get('currency')))}</bdi>"
    try:
        said, left = f'<p>{line("دفعت" if ar else "Paid", paid.get("amount"))}</p>', paid.get("left")
        if left is None:
            return said
        if left == 0:
            stands = "مدفوع بالكامل" if ar else "Paid in full"
        else:
            stands = line("الباقي عليك" if ar else "Left to pay", left) if left > 0 else line("ليك عندنا" if ar else "We owe you", -left)
        return f'{said}<p class="mz-track-amount">{stands}</p>'  # what they came to read, as heavy as the price
    except ValueError:
        return ""


def _track_price(result: dict, track, lang: str) -> str:
    """The price in a tracking result: what the repair costs and, while the shop waits for the answer,
    the two buttons that give it (a one-time token names this exact price: public_track.answer_price)."""
    from app.platform.settings.countries import money

    price, paid = result.get("price"), _track_paid(result, lang)
    if not isinstance(price, dict):
        return f'<div class="mz-track-price">{paid}</div>' if paid else ""
    ar = lang == "ar"
    try:
        amount = money.format(price.get("amount"), lang, price.get("currency"))
    except ValueError:
        return ""
    parts = []
    if isinstance(track, dict) and track.get("price_changed") is True:
        parts.append(f'<p role="alert">{"السعر اتغيّر قبل ما ردك يتسجل. ده السعر دلوقتي." if ar else "The price changed before your answer was saved. This is the current one."}</p>')
    inspection = price.get("purpose") == "inspection"
    what = ("تكلفة الكشف" if inspection else "تكلفة الإصلاح") if ar else ("Inspection cost" if inspection else "Repair cost")
    parts.append(f'<p class="mz-track-amount">{_esc(what)}: <bdi>{_esc(amount)}</bdi></p>')
    if (part := price.get("inspection")) is not None:  # one the customer had agreed to before the repair
        shown = money.format(part, lang, price.get("currency"))
        parts.append(f'<p>{_esc(f"منها {shown} للكشف" if ar else f"Including {shown} for the inspection")}</p>' if part else
                     f'<p>{"الكشف محسوب في المبلغ ده" if ar else "The inspection is included in this amount"}</p>')
    note = price.get("note")
    if isinstance(note, str) and note:
        parts.append(f'<p class="mz-track-covers">{_esc(note)}</p>')
    parts.append(paid)
    on = _track_day(price.get("on"), lang)
    state, token = price.get("state"), result.get("answer_token")
    base = track.get("post_base") if isinstance(track, dict) else None
    if state == "approved":
        parts.append(f'<p>{"موافقتك على هذا السعر مسجّلة بتاريخ" if ar else "You approved this price on"} <bdi>{_esc(on)}</bdi></p>')
    elif state == "declined":
        parts.append(f'<p>{"رفضك لهذا السعر مسجّل بتاريخ" if ar else "You declined this price on"} <bdi>{_esc(on)}</bdi>. '
                     f'{"إن غيّرت رأيك فتواصل معنا." if ar else "If you change your mind, contact us."}</p>')
    elif state == "asked" and base and isinstance(token, str):
        approve = f"موافق على {amount}" if ar else f"I approve {amount}"
        parts.append(f'<form class="mz-track-answer" method="post" action="{_esc(str(base).rstrip("/"))}/answer?lang={_esc(lang)}">'
                     f'<input type="hidden" name="token" value="{_esc(token)}">'
                     f'<button class="mz-button mz-button-primary" type="submit" name="answer" value="approved">{_esc(approve)}</button>'
                     f'<button class="mz-button mz-button-ghost" type="submit" name="answer" value="declined">{"غير موافق" if ar else "I decline"}</button></form>')
    return f'<div class="mz-track-price">{"".join(parts)}</div>'


def _render_node_inner(node: dict, lang: str, device: str, link_base: str | None = None,
                       form_action_base: str | None = None, form_sent: str | None = None,
                       cart: dict | None = None, cart_add_base: str | None = None,
                       checkout: dict | None = None, track: dict | None = None,
                       account: dict | None = None, services: dict | None = None,
                       link_lang: str | None = None) -> str:
    ntype = node.get("type")
    if ntype not in PAGE_BLOCKS:
        return ""
    # Visibility is decided by the _render_node wrapper (per-device overrides
    # become CSS classes on the single-render visitor route); inner renders content.
    s = _settings(node, device)
    c = _content(node, lang)
    # An element whose copy is not written in the served language hides, so a partly
    # translated page reads as a shorter page instead of bands of empty elements.
    copy_key = _COPY_BLOCKS.get(ntype)
    if copy_key is not None and not _copy_renders(ntype, c.get(copy_key)):
        # The owner's decision (ADR-017 Phase 2): on the English page, text written only in
        # Arabic shows in Arabic instead of hiding, so a half-translated shop never loses its
        # words. The Arabic page keeps hiding English-only copy.
        if lang.split("-")[0] != "en" or not _copy_renders(ntype, _content(node, "ar").get(copy_key)):
            return ""
        return _in_language(_render_node_inner(node, "ar", device, link_base, form_action_base, form_sent, cart,
                                               cart_add_base, checkout, track, account, services, link_lang), "ar")
    if services and services.get("off") and (ntype in ("services_catalog", "service_request") or ntype == "button"
                                             and _content_ref(node, lang, "href") == "/services"):
        return ""  # the owner doesn't show his services (simple/service.py, hide_services)
    kids = "".join(_render_node(k, lang, device, link_base, form_action_base, form_sent, cart, cart_add_base, checkout, track, account, services,
                                link_lang)
                   for k in node.get("children") or [] if isinstance(k, dict))
    if _container_emptied(ntype, node, kids):
        return ""

    if ntype == "section":
        # The wrapper div also carries the padding class, but the inner section's
        # own default padding would still apply inside it, so the token is echoed
        # here where the generated .mz-padding-* rules override the default.
        pad = s.get("padding")
        pad_cls = f" mz-padding-{pad}" if isinstance(pad, str) and pad in _SPACER_PX else ""
        # Same echo for the section gap token: the wrapper's class would apply
        # `gap` to the block wrapper itself (a no-op), while the author means
        # the spacing BETWEEN the section's rows.
        gap = s.get("gap")
        gap_cls = f" mz-gap-{gap}" if isinstance(gap, str) and gap in _SPACER_PX else ""
        return f'<section class="mz-section{pad_cls}{gap_cls}">{kids}</section>'
    if ntype == "columns":
        declared = s.get("columns")
        count = declared if isinstance(declared, int) and not isinstance(declared, bool) else 0
        count = count or len(node.get("children") or []) or 1
        stack = " mz-stack" if s.get("stack") else ""
        # Free divider-drag ratio: numeric fr weights only, never arbitrary CSS. Mobile
        # still collapses to a single column via the .mz-cols-custom media rule.
        tracks = s.get("tracks")
        ncols = len(node.get("children") or [])
        track_cls = ""
        track_style = ""
        if (isinstance(tracks, list) and ncols >= 2 and len(tracks) == ncols
                and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0.2 <= v <= 8 for v in tracks)):
            weights = " ".join(f"{v:g}fr" for v in tracks)
            track_cls = " mz-cols-custom"
            track_style = f' style="--mz-tracks:{weights}"'
        # A mobile-segment ratio travels as its own var; the narrow-viewport rule
        # uses it instead of collapsing (see the .mz-cols-custom media rule).
        m_tracks = ((node.get("settings") or {}).get("mobile") or {}).get("tracks")
        if (track_cls and isinstance(m_tracks, list) and len(m_tracks) == ncols
                and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0.2 <= v <= 8 for v in m_tracks)):
            m_weights = " ".join(f"{v:g}fr" for v in m_tracks)
            track_style = f' style="--mz-tracks:{weights};--mz-tracks-m:{m_weights}"'
        elif (not track_cls and isinstance(m_tracks, list) and len(m_tracks) == ncols
                and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0.2 <= v <= 8 for v in m_tracks)):
            m_weights = " ".join(f"{v:g}fr" for v in m_tracks)
            track_cls = " mz-cols-custom-m"
            track_style = f' style="--mz-tracks-m:{m_weights}"'
        if s.get("reverse") is True:
            kids = "".join(_render_node(k, lang, device, link_base, form_action_base, form_sent, cart, cart_add_base,
                                        checkout, track, account, services, link_lang)
                           for k in reversed(node.get("children") or []) if isinstance(k, dict))
        from app.platform.site.storefront.shop import category_row
        cats = " mz-cat-row" if category_row(node) else ""
        return f'<div class="mz-columns mz-columns-{int(count)}{stack}{track_cls}{cats}"{track_style}>{kids}</div>'
    if ntype == "column":
        return f'<div class="mz-column">{_category_photo_html(node)}{kids}</div>'
    if ntype == "card":
        # A card draws its own surface: border, background, corner radius and padding sit on
        # the element inside the wrapper, so a card that is one link (content href) has its
        # whole surface clickable, padding included. The wrapper keeps visibility, animation
        # and the hover/shadow treatments, which already act on a block's first child.
        card_classes = ["mz-card"]
        background = s.get("background")
        if isinstance(background, str) and background in PAGE_BLOCKS["card"]["settings"]["background"][1]:
            card_classes.append(f"mz-background-{background}")
        if s.get("rounded") is True:
            card_classes.append("mz-rounded")
        pad = s.get("padding")
        if isinstance(pad, str) and pad in _SPACER_PX:
            card_classes.append(f"mz-padding-{pad}")
        border = s.get("border")
        if isinstance(border, str) and border in PAGE_BORDER:
            card_classes.append(f"mz-border-{border}")
        card_class = _esc(" ".join(card_classes))
        href = _content_ref(node, lang, "href")
        # _site_link, like the button: a card whose author typed "/services" is a page of this
        # site, and the published page lives under /site/<slug>. Without it the card's link
        # dropped the site prefix and left the site (the button branch already did this).
        link = _site_link(_safe_href(href), link_base, link_lang) if isinstance(href, str) and _safe_href(href) else None
        if link:
            return f'<a class="{card_class}" href="{_esc(link)}"{_new_tab(link)}>{kids}</a>'
        return f'<div class="{card_class}">{kids}</div>'
    if ntype == "canvas":
        return f'<div class="mz-canvas">{kids}</div>'
    if ntype == "heading":
        level = s.get("level")
        if not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 6:
            level = 2
        icon = s.get("icon")
        prefix = ""
        if isinstance(icon, str) and icon in _ICON_MARKUP:
            prefix = f'<span class="mz-heading-icon" aria-hidden="true">{_icon_svg(icon)}</span>'
        # dir="auto": a heading's base direction comes from its own text, not the
        # page's. A bound value in a script other than the page language (an
        # Arabic product name on the English render, card titles included) then
        # keeps its logical order instead of reordering its Latin run and digits.
        body = f'{prefix}{_accented(c.get("text", ""))}'
        # A heading can be one link: a product card's name is the way to that product's own
        # page, so the anchor sits inside the heading and the heading keeps its own box.
        href = _content_ref(node, lang, "href")
        if isinstance(href, str) and page_url(href, "href"):
            body = f'<a class="mz-link-plain" href="{_esc(_site_link(href, link_base, link_lang))}"{_new_tab(href)}>{body}</a>'
        ctx = _PAGE_CTX.get()
        if ctx and ctx.get("promote_h1") and ctx["promote_h1"] == node.get("id"):
            # The product's name is the main heading of its page (render_document, route_kind "p").
            return f'<h1 class="mz-heading mz-heading-product" dir="auto">{body}</h1>'
        return f'<h{level} class="mz-heading" dir="auto">{body}</h{level}>'
    if ntype == "text":
        variant = s.get("variant") if s.get("variant") in ("eyebrow", "note", "check_list",
                                                           "bullet_list", "number_list") else ""
        cls = f"mz-text mz-text-{variant}" if variant else "mz-text"
        tag = _TEXT_LIST_TAGS.get(variant or "")
        html_in = _visitor_copy(c.get("html", ""), lang)
        body = _isolate_phones_html(_text_list_html(html_in, tag) if tag else sanitize_html(html_in))
        # Cloudflare's email obfuscation rewrites every address it finds into
        # /cdn-cgi/l/email-protection with a "[email protected]" placeholder, and the page then
        # shows that placeholder to anyone the script does not reach. It rewrites a plain-text
        # address as readily as a mailto link - the contact page on the rebuilt shop published the
        # address as text and the edge replaced it - so both shapes are wrapped in Cloudflare's
        # opt-out markers.
        if "mailto:" in body or _EMAIL_ADDRESS.search(body):
            body = "<!--email_off-->" + body + "<!--/email_off-->"
        return f'<div class="{cls}">{body}</div>'
    if ntype == "image":
        src = _safe_src(_content_ref(node, lang, "src"))
        if src is None:
            # Registered decorative art, a durable settings token in the tree - never
            # silently dropped media. "none" renders nothing, as before.
            art = s.get("art") if s.get("art") in ("sculpture", "sculpture_alt") else ""
            if not art:
                return ""
            cls = "mz-art mz-art-" + art.replace("_", "-")
            return (f'<div class="{cls}" role="img" aria-label="{_esc(c.get("alt", ""))}">'
                    f'<div class="mz-art-orb"></div><div class="mz-art-plinth"></div></div>')
        img = f'<img class="mz-image" src="{_esc(src)}" alt="{_esc(c.get("alt", ""))}" loading="lazy">'
        # A picture can be the second way into a product's own page. The frame stays the
        # picture's box, so a linked picture lines up exactly like an unlinked one.
        href = _content_ref(node, lang, "href")
        if isinstance(href, str) and page_url(href, "href"):
            img = f'<a class="mz-link-plain" href="{_esc(_site_link(href, link_base, link_lang))}"{_new_tab(href)}>{img}</a>'
        # The frame is the picture's box: a square tile with the picture contained inside
        # it, so pictures of different shapes still line up across a row of cards.
        if s.get("frame") == "square":
            return f'<div class="mz-frame mz-frame-square">{img}</div>'
        return img
    if ntype == "gallery":
        mode = s.get("mode") if s.get("mode") in ("grid", "slider") else "grid"
        imgs = []
        for entry in c.get("images") or []:
            if not isinstance(entry, dict):
                continue
            src = _safe_src(entry.get("src"))
            if src is not None:
                imgs.append(f'<img src="{_esc(src)}" alt="{_esc(entry.get("alt", ""))}" loading="lazy">')
        return f'<div class="mz-gallery" data-mode="{mode}">{"".join(imgs)}</div>'
    if ntype == "video_embed":
        url = c.get("url")
        if not page_url(url, "embed"):
            return ""
        return (f'<div class="mz-embed" data-aspect="{_esc(s.get("aspect", "16:9"))}">'
                f'<iframe src="{_esc(url)}" loading="lazy" allowfullscreen '
                f'referrerpolicy="strict-origin-when-cross-origin"></iframe></div>')
    if ntype == "button":
        # A link with no visible label in the active language is unusable: the copy guard
        # above hid an untranslated button, or on the English page drew it in Arabic.
        href = _safe_href(_content_ref(node, lang, "href"))
        if href is None:
            return ""
        href = _site_link(href, link_base, link_lang)
        style = s.get("style") if s.get("style") in ("primary", "secondary", "ghost", "soft") else "primary"
        if style == "secondary" and node.get("id") == _ALL_PRODUCTS_BUTTON:
            style = "ghost"
        if style == "secondary" and node.get("id") == _REQUEST_SERVICE_BUTTON:
            style = "primary"
        return f'<a class="mz-button mz-button-{style}" href="{_esc(href)}"{_new_tab(href)}>{_esc(c.get("label", ""))}</a>'
    if ntype == "icon_list":
        items = []
        for entry in c.get("items") or []:
            if isinstance(entry, dict) and isinstance(entry.get("icon"), str):
                items.append(f'<li>{_icon_svg(entry["icon"])}<span>{_esc(entry.get("text", ""))}</span></li>')
        return f'<ul class="mz-icon-list">{"".join(items)}</ul>'
    if ntype == "icon":
        name = s.get("icon")
        if not isinstance(name, str) or name not in _ICON_MARKUP:
            return ""
        return f'<span class="mz-icon-badge" aria-hidden="true">{_icon_svg(name)}</span>'
    if ntype == "form":
        # A native POST form, wired only when a hosting runtime passes the action
        # base for this page (the public visitor route). In previews and exports
        # the block renders its fields inert so it can never post anywhere.
        align_cls = " mz-form-center" if s.get("align") == "center" else ""
        # layout "inline": one row (message input + submit), like a request band. The message
        # field becomes a single-line input; email stays unless field_email is explicitly false.
        inline = s.get("layout") == "inline"
        if inline:
            align_cls += " mz-form-inline"
        node_id = node.get("id") if isinstance(node.get("id"), str) else ""
        parts = [_block_copy(node, lang, "title", "mz-form-title")]
        if form_sent and form_sent == node_id:
            parts.append(f'<p class="mz-form-success" id="mz-f-{_esc(node_id)}-sent" role="status">'
                         f'{_esc(_label(lang, c.get("success_message"), "form", "success_message"))}</p>')
        # With a phone field the visitor gives the phone or the email, at least one
        # (public_forms.py checks it): neither is required on its own, a line above them
        # says so, and a post that left both empty comes back with it as the error.
        either = bool(s.get("field_phone")) and s.get("field_email") is not False
        hint_id = f"mz-f-{node_id}-contact"
        refused = _FORM_ERROR.get() == node_id and form_sent != node_id
        ctx = _PAGE_CTX.get() or {}
        bad_phone = refused and ctx.get("form_field") == "phone"
        typed = ctx.get("form_typed") or {}
        typed = typed if refused and typed.get("node") == node_id else {}
        controls = []
        if s.get("field_name"):
            controls.append(("name", _label(lang, c.get("name_label"), "form", "name_label"), "text", 120, False))
        if s.get("field_email") is not False:
            controls.append(("email", _label(lang, c.get("email_label"), "form", "email_label"), "email", 254, not either))
        if s.get("field_phone"):  # with no email to answer on, the phone is needed
            controls.append(("phone", _label(lang, c.get("phone_label"), "form", "phone_label"), "tel", 40, not either))
        controls.append(("message", _label(lang, c.get("message_label"), "form", "message_label"), "text" if inline else "textarea", 2000, True))
        for fname, flabel, fkind, fmax, frequired in controls:
            field_id = f"mz-f-{node_id}-{fname}"
            label_html = f'<label class="mz-form-label" for="{_esc(field_id)}">{_esc(flabel)}</label>'
            if either and fname == "email":
                needed = _esc(_label(lang, None, "form", "contact_needed"))
                if refused and not bad_phone:
                    parts.append(f'<p class="mz-form-error" id="{_esc(hint_id)}" role="alert">{needed}</p>')
                else:
                    parts.append(f'<p class="mz-form-note" id="{_esc(hint_id)}">{needed}</p>')
            described, said = f' aria-describedby="{_esc(hint_id)}"' if either and fname in ("email", "phone") else "", ""
            if fname == "phone" and bad_phone:
                from app.platform.settings.countries import phone
                described = f' aria-invalid="true" aria-describedby="{_esc(field_id)}-err"'
                said = (f'<p class="mz-form-error" id="{_esc(field_id)}-err" role="alert">'
                        f'{_esc(phone.uncallable(ctx.get("country"))["ar" if lang.split("-")[0] == "ar" else "en"])}</p>')
            was = _esc(typed.get(fname) or "")
            if fkind == "textarea":
                control = (f'<textarea class="mz-form-input" id="{_esc(field_id)}" name="{fname}" '
                           f'maxlength="{fmax}" rows="4" required>{was}</textarea>')
            else:
                req = " required" if frequired else ""
                value = f' value="{was}"' if was else ""
                control = (f'<input class="mz-form-input" id="{_esc(field_id)}" name="{fname}"'
                           f'{_input_type(fkind)} maxlength="{fmax}"{value}{req}{described}>{said}')
            parts.append(f'<div class="mz-form-field">{label_html}{control}</div>')
        submit = _esc(_label(lang, c.get("submit_label"), "form", "submit_label"))
        if form_action_base and PAGE_NODE_ID.fullmatch(node_id):
            # lang rides the action URL so the post-submit redirect can return
            # the visitor to the same language.
            action = f"{form_action_base.rstrip('/')}/{node_id}?lang={lang}"
            honeypot = ('<div class="mz-form-hp" aria-hidden="true"><label>Website'
                        '<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>')
            return (f'<form class="mz-form{align_cls}" method="post" action="{_esc(action)}">'
                    + "".join(parts) + honeypot
                    + f'<button class="mz-button mz-button-primary mz-form-submit" type="submit">{submit}</button></form>')
        return (f'<div class="mz-form mz-form-inert{align_cls}">'
                + "".join(parts)
                + f'<button class="mz-button mz-button-primary mz-form-submit" type="button" disabled>{submit}</button></div>')
    if ntype == "account":
        # D11: one block, three states on the published runtime - signed out (phone
        # form), code entry, signed in. The visitor route passes `account`; in
        # previews and exports it is absent, so the block renders a signed-out
        # sample that can never post, the same rule as the form and cart blocks.
        # No phone number rides in a URL: the code-entry state asks for it again.
        parts = [_block_copy(node, lang, "title", "mz-form-title")]
        honeypot = ('<div class="mz-form-hp" aria-hidden="true"><label>Website'
                    '<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>')
        node_id = node.get("id") if isinstance(node.get("id"), str) else ""
        info = account if isinstance(account, dict) else None
        state = info.get("state") if info else None
        base = str((info or {}).get("post_base") or "").rstrip("/")
        phone_label = _label(lang, c.get("phone_label"), "account", "phone_label")
        phone_field = (
            f'<div class="mz-form-field"><label class="mz-form-label" for="mz-acct-{_esc(node_id)}-phone">'
            f'{_esc(phone_label)}</label>'
            f'<input class="mz-form-input" id="mz-acct-{_esc(node_id)}-phone" name="phone"{_TEL_INPUT}'
            f' maxlength="32" required></div>')
        if state == "signed_in":
            if info.get("marker") == "delete":
                return ('<div class="mz-form mz-account mz-account-in">' + "".join(parts)
                        + _account_delete_confirm_html(lang, base, honeypot) + '</div>')
            who = info.get("name") or info.get("phone") or ""
            greeting = _label(lang, c.get("signed_in_message"), "account", "signed_in_message")
            action = f"{base}/signout?lang={lang}"
            return ('<div class="mz-form mz-account mz-account-in">' + "".join(parts)
                    + f'<p class="mz-form-success" role="status">{_esc(greeting)}</p>'
                    + (f'<p class="mz-account-who">{_esc(who)}</p>' if who else "")
                    + f'<form method="post" action="{_esc(action)}">' + honeypot
                    + '<button class="mz-button mz-button-primary mz-form-submit" type="submit">'
                    + f'{_esc(_label(lang, c.get("signout_label"), "account", "signout_label"))}</button></form>'
                    # Deleting the account asks first (a page of its own, the delete is its POST).
                    + f'<p class="mz-account-delete-link"><a href="?account=delete&amp;lang={_esc(lang)}">'
                    + ("احذف حسابي" if lang.split("-")[0] == "ar" else "Delete my account") + '</a></p></div>')
        if state == "code_entry":
            action = f"{base}/verify?lang={lang}"
            error = ""
            if info.get("error") is True:
                error = ('<p class="mz-form-error" role="alert">'
                         + _esc(_label(lang, c.get("error_text"), "account", "error_text")) + '</p>')
            code_field = (
                f'<div class="mz-form-field"><label class="mz-form-label" for="mz-acct-{_esc(node_id)}-code">'
                + _esc(_label(lang, c.get("code_label"), "account", "code_label")) + '</label>'
                f'<input class="mz-form-input" id="mz-acct-{_esc(node_id)}-code" name="code" type="text"'
                ' inputmode="numeric" autocomplete="one-time-code" maxlength="6" required></div>')
            sent = info.get("code") if isinstance(info.get("code"), dict) else None
            if sent:
                # Where the code went (sf9 trial); the number it went to rides with the code, so the
                # form no longer asks for it again.
                phone_field = f'<input type="hidden" name="phone" value="{_esc(sent.get("phone") or "")}">'
                return ('<div class="mz-form mz-account mz-account-code">' + "".join(parts) + error
                        + _code_sent_html(sent, lang)
                        + f'<form method="post" action="{_esc(action)}">' + phone_field + code_field + honeypot
                        + '<button class="mz-button mz-button-primary mz-form-submit" type="submit">'
                        + f'{_esc(_label(lang, c.get("verify_label"), "account", "verify_label"))}</button></form>'
                        + _code_resend_html(sent, lang, base, honeypot) + '</div>')
            if info.get("marker") == "wait":  # asked for again within the minute (public_accounts.py)
                parts.append('<p class="mz-form-success" role="status">'
                             + ("فيه كود اتطلب للرقم ده من شوية. اكتبه هنا، أو اطلب كود جديد بعد دقيقة."
                                if lang.split("-")[0] == "ar" else
                                "A code was asked for this number a moment ago. Enter it here, or ask for a new one "
                                "in a minute.") + '</p>')
            return ('<div class="mz-form mz-account mz-account-code">' + "".join(parts) + error
                    + f'<form method="post" action="{_esc(action)}">' + phone_field + code_field + honeypot
                    + '<button class="mz-button mz-button-primary mz-form-submit" type="submit">'
                    + f'{_esc(_label(lang, c.get("verify_label"), "account", "verify_label"))}</button></form></div>')
        if info is None:
            return ('<div class="mz-form mz-form-inert mz-account">' + "".join(parts)
                    + f'<div class="mz-form-field"><label class="mz-form-label">{_esc(phone_label)}</label>'
                      f'<input class="mz-form-input"{_TEL_INPUT} disabled></div>'
                    + '<button class="mz-button mz-button-primary mz-form-submit" type="button" disabled>'
                    + f'{_esc(_label(lang, c.get("send_label"), "account", "send_label"))}</button></div>')
        action = f"{base}/code?lang={lang}"
        refused = _phone_notice(lang) if info.get("marker") == "phone" else ""
        # What the visitor just did, said (sf10 trial: signing out showed nothing).
        done = {"out": ("خرجت من حسابك.", "You're signed out."),
                "deleted": ("اتمسح حسابك. طلباتك اللي اتعملت فاضلة عند المحل.",
                            "Your account is deleted. Orders you placed stay with the shop.")}.get(info.get("marker"))
        if done:
            refused = ('<p class="mz-form-success" role="status">'
                       + (done[0] if lang.split("-")[0] == "ar" else done[1]) + '</p>')
        return ('<div class="mz-form mz-account mz-account-out">' + "".join(parts) + refused
                + f'<form method="post" action="{_esc(action)}">' + phone_field + honeypot
                + '<button class="mz-button mz-button-primary mz-form-submit" type="submit">'
                + f'{_esc(_label(lang, c.get("send_label"), "account", "send_label"))}</button></form></div>')
    if ntype == "account_addresses":
        # D8: the visitor's address book. Each address is editable in place and
        # every write is its own native form posting to the account address
        # routes. Previews, exports and the Studio canvas get an inert sample.
        info = account if isinstance(account, dict) else None
        base = str((info or {}).get("post_base") or "").rstrip("/")
        node_id = node.get("id") if isinstance(node.get("id"), str) else ""
        honeypot = ('<div class="mz-form-hp" aria-hidden="true"><label>Website'
                    '<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>')
        title_html = _block_copy(node, lang, "title", "mz-form-title")

        def labelled(name: str, label: object, value: str, kind: str, maxlength: int) -> str:
            ident = f"mz-addr-{_esc(node_id)}-{name}"
            if kind == "textarea":
                control = (f'<textarea class="mz-form-input" id="{ident}" name="{name}"'
                           f' maxlength="{maxlength}" rows="3" required>{_esc(value)}</textarea>')
            else:
                control = (f'<input class="mz-form-input" id="{ident}" name="{name}"{_input_type(kind)}'
                           f' value="{_esc(value)}" maxlength="{maxlength}" required>')
            return (f'<div class="mz-form-field"><label class="mz-form-label" for="{ident}">'
                    f'{_esc(label)}</label>{control}</div>')

        def address_fields(a: dict | None) -> str:
            a = a or {}
            return "".join([
                labelled("label", _label(lang, c.get("label_label"), "account_addresses", "label_label"),
                         str(a.get("label") or ""), "text", 40),
                labelled("recipient", _label(lang, c.get("name_label"), "account_addresses", "name_label"),
                         str(a.get("recipient_name") or ""), "text", 120),
                labelled("phone", _label(lang, c.get("phone_label"), "account_addresses", "phone_label"),
                         str(a.get("phone_e164") or ""), "tel", 32),
                labelled("address", _label(lang, c.get("address_label"), "account_addresses", "address_label"),
                         str(a.get("address_text") or ""), "textarea", 500),
            ])

        if info is None:
            return ('<div class="mz-form mz-form-inert mz-addresses">' + title_html
                    + '<div class="mz-address-row"><span class="mz-address-badge">'
                    + _esc(_label(lang, c.get("default_badge"), "account_addresses", "default_badge")) + '</span>'
                    + f'<p class="mz-address-line">{_sample(lang, "recipient")}</p></div>'
                    + '<div class="mz-address-row">'
                    + '<div class="mz-form-field"><label class="mz-form-label">'
                    + _esc(_label(lang, c.get("name_label"), "account_addresses", "name_label")) + '</label>'
                    + '<input class="mz-form-input" type="text" disabled></div>'
                    + '<div class="mz-form-field"><label class="mz-form-label">'
                    + _esc(_label(lang, c.get("address_label"), "account_addresses", "address_label")) + '</label>'
                    + '<textarea class="mz-form-input" rows="3" disabled></textarea></div>'
                    + '<button class="mz-button mz-button-primary mz-form-submit" type="button" disabled>'
                    + _esc(_label(lang, c.get("save_label"), "account_addresses", "save_label")) + '</button></div></div>')

        if info.get("state") != "signed_in":
            return ('<div class="mz-form mz-addresses">' + title_html
                    + '<p class="mz-form-note">'
                    + _esc(_label(lang, c.get("signin_text"), "account_addresses", "signin_text")) + '</p></div>')

        marker = info.get("marker")
        message = ""
        if marker == "addr_ok":
            message = ('<p class="mz-form-success" role="status">'
                       + _esc(_label(lang, c.get("saved_text"), "account_addresses", "saved_text")) + '</p>')
        elif marker == "addr_full":
            message = ('<p class="mz-form-error" role="alert">'
                       + _esc(_label(lang, c.get("full_text"), "account_addresses", "full_text")) + '</p>')
        elif marker in ("addr_bad", "addr_out"):
            message = ('<p class="mz-form-error" role="alert">'
                       + _esc(_label(lang, c.get("error_text"), "account_addresses", "error_text")) + '</p>')

        rows = []
        for a in info.get("addresses") or []:
            aid = _esc(str(a.get("id") or ""))
            badge = ('<span class="mz-address-badge">'
                     + _esc(_label(lang, c.get("default_badge"), "account_addresses", "default_badge")) + '</span>'
                     if a.get("is_default") else "")
            actions = ('' if a.get("is_default") else
                       f'<form method="post" action="{_esc(base)}/address/default?lang={lang}">'
                       + f'<input type="hidden" name="id" value="{aid}">' + honeypot
                       + '<button class="mz-button mz-button-ghost" type="submit">'
                       + _esc(_label(lang, c.get("default_label"), "account_addresses", "default_label")) + '</button></form>')
            actions += (f'<form method="post" action="{_esc(base)}/address/delete?lang={lang}">'
                        + f'<input type="hidden" name="id" value="{aid}">' + honeypot
                        + '<button class="mz-button mz-button-ghost" type="submit">'
                        + _esc(_label(lang, c.get("delete_label"), "account_addresses", "delete_label")) + '</button></form>')
            rows.append('<div class="mz-address-row">' + badge
                        + f'<form method="post" action="{_esc(base)}/address/save?lang={lang}">'
                        + f'<input type="hidden" name="id" value="{aid}">' + honeypot
                        + address_fields(a)
                        + '<button class="mz-button mz-button-secondary mz-form-submit" type="submit">'
                        + _esc(_label(lang, c.get("save_label"), "account_addresses", "save_label")) + '</button></form>'
                        + '<div class="mz-address-actions">' + actions + '</div></div>')

        empty = ("" if rows else
                 '<p class="mz-form-note">'
                 + _esc(_label(lang, c.get("empty_text"), "account_addresses", "empty_text")) + '</p>')
        add = ('<div class="mz-address-row mz-address-new">'
               + f'<form method="post" action="{_esc(base)}/address/save?lang={lang}">' + honeypot
               + address_fields(None)
               + '<button class="mz-button mz-button-primary mz-form-submit" type="submit">'
               + _esc(_label(lang, c.get("save_label"), "account_addresses", "save_label")) + '</button></form></div>')
        return ('<div class="mz-form mz-addresses">' + title_html + message
                + "".join(rows) + empty + add + '</div>')
    if ntype == "account_orders":
        # D7: the signed-in visitor's own orders. Read-only, no prices recomputed
        # here - the row carries the total it was placed with. Previews, exports
        # and the Studio canvas get an inert sample.
        info = account if isinstance(account, dict) else None
        title_html = _block_copy(node, lang, "title", "mz-form-title")

        def status_label(status: object) -> str:
            key = str(status or "pending")
            return str(c.get(f"status_{key}") or key.replace("_", " ").capitalize())

        def when(value: object) -> str:
            return clock.local_date(value).isoformat() if hasattr(value, "strftime") else ""

        def order_row(number: str, status: str, total: str, date: str, sample: bool) -> str:
            return ('<div class="mz-order-row">'
                    f'<span class="mz-order-number">{_esc(number)}</span>'
                    f'<span class="mz-order-status">{_esc(status)}</span>'
                    f'<span class="mz-order-total">{_esc(total)}</span>'
                    + ("" if not date else f'<span class="mz-order-date">{_esc(date)}</span>')
                    + '</div>')

        if info is None:
            return ('<div class="mz-form mz-form-inert mz-orders">' + title_html
                    + order_row("ORD-2026-1042", status_label("pending"), "0.00", "", True)
                    + order_row("ORD-2026-1038", status_label("completed"), "0.00", "", True)
                    + '</div>')

        if info.get("state") != "signed_in":
            return ('<div class="mz-form mz-orders">' + title_html
                    + '<p class="mz-form-note">'
                    + _esc(_label(lang, c.get("signin_text"), "account_orders", "signin_text")) + '</p></div>')

        orders = info.get("orders") or []
        if not orders:
            return ('<div class="mz-form mz-orders">' + title_html
                    + '<p class="mz-form-note">'
                    + _esc(_label(lang, c.get("empty_text"), "account_orders", "empty_text")) + '</p></div>')
        from app.platform.settings.countries import money

        rows = []
        for order in orders:
            total = order.get("total_amount")
            # Written as the shop writes money ("265 ج.م", "265.50 EGP"; sf5): the order keeps no
            # currency, so the workspace country's.
            try:
                total_text = money.format(total, lang) if isinstance(total, (int, float, Decimal)) else ""
            except ValueError:
                total_text = ""
            renamed = (order.get("status_names") or {}).get("ar" if str(lang).split("-")[0] == "ar" else "en")
            rows.append(order_row(str(order.get("order_number") or ""),
                                  renamed or status_label(order.get("status_shown") or order.get("status")),
                                  total_text, when(order.get("created_at")), False))
        return '<div class="mz-form mz-orders">' + title_html + "".join(rows) + '</div>'
    if ntype == "wishlist_toggle":
        # Projection-generated save-for-later entry on product cards (design D9).
        # Live only for a signed-in visitor on the public runtime, which is what
        # the account dict says; everywhere else an inert disabled button.
        style = s.get("style") if s.get("style") in ("primary", "secondary", "ghost", "soft") else "ghost"
        info = account if isinstance(account, dict) else None
        product = c.get("product")
        label = _esc(_label(lang, c.get("label"), "wishlist_toggle", "label"))
        if (info and info.get("state") == "signed_in" and isinstance(product, str)
                and 1 <= len(product) <= 80):
            base = str(info.get("post_base") or "").rstrip("/")
            honeypot = ('<div class="mz-form-hp" aria-hidden="true"><label>Website'
                        '<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>')
            return (f'<form class="mz-wish" method="post"'
                    f' action="{_esc(base)}/wishlist/add?lang={lang}">'
                    f'<input type="hidden" name="product" value="{_esc(product)}">' + honeypot
                    + f'<button class="mz-button mz-button-{style} mz-wish-submit" type="submit">{label}</button></form>')
        return ('<div class="mz-wish mz-wish-inert">'
                f'<button class="mz-button mz-button-{style} mz-wish-submit" type="button" disabled>{label}</button></div>')

    if ntype == "account_wishlist":
        # D9: the signed-in visitor's saved products. The rows were already
        # filtered for exposability before they reached this block.
        info = account if isinstance(account, dict) else None
        title_html = _block_copy(node, lang, "title", "mz-form-title")
        honeypot = ('<div class="mz-form-hp" aria-hidden="true"><label>Website'
                    '<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>')
        base = str((info or {}).get("post_base") or "").rstrip("/")
        if info is None:
            return ('<div class="mz-form mz-form-inert mz-wishlist">' + title_html
                    + f'<div class="mz-wish-row"><span class="mz-wish-name">{_esc(_sample(lang, "product"))}</span>'
                    + '<button class="mz-button mz-button-ghost" type="button" disabled>'
                    + _esc(_label(lang, c.get("remove_label"), "account_wishlist", "remove_label")) + '</button></div></div>')
        if info.get("state") != "signed_in":
            return ('<div class="mz-form mz-wishlist">' + title_html
                    + '<p class="mz-form-note">'
                    + _esc(_label(lang, c.get("signin_text"), "account_wishlist", "signin_text")) + '</p></div>')
        items = info.get("wishlist") or []
        if not items:
            return ('<div class="mz-form mz-wishlist">' + title_html
                    + '<p class="mz-form-note">'
                    + _esc(_label(lang, c.get("empty_text"), "account_wishlist", "empty_text")) + '</p></div>')
        rows = []
        for item in items:
            product = _esc(str(item.get("product_id") or ""))
            rows.append('<div class="mz-wish-row">'
                        + f'<span class="mz-wish-name">{_esc(str(item.get("name") or ""))}</span>'
                        + f'<form method="post" action="{_esc(base)}/wishlist/remove?lang={lang}">'
                        + f'<input type="hidden" name="product" value="{product}">' + honeypot
                        + '<button class="mz-button mz-button-ghost" type="submit">'
                        + _esc(_label(lang, c.get("remove_label"), "account_wishlist", "remove_label")) + '</button></form></div>')
        return '<div class="mz-form mz-wishlist">' + title_html + "".join(rows) + '</div>'

    if ntype == "services_catalog":
        # Help Desk services the merchant published for this site (the module owns
        # that consent, and only consented fields ever reach here). No form and no
        # price commitment: the starting amount is a presentation floor, never a
        # payable total. Previews and exports get a static sample of two rows.
        title_html = _block_copy(node, lang, "title", "mz-form-title")
        price_label = _label(lang, c.get("starting_price_label"), "services_catalog", "starting_price_label")
        info = services if isinstance(services, dict) else None
        if info is None:
            sample = [(_sample(lang, "service"), _sample(lang, "service_desc"), _sample(lang, "price")),
                      (_sample(lang, "service2"), _sample(lang, "service2_desc"), _sample(lang, "price2"))]
            rows = "".join(
                '<div class="mz-service">'
                f'<p class="mz-service-name">{_esc(name)}</p>'
                f'<p class="mz-service-desc">{_esc(desc)}</p>'
                f'<p class="mz-service-price">{_esc(str(price_label))}: {_esc(price)}</p></div>'
                for name, desc, price in sample)
            return ('<div class="mz-services mz-services-inert">' + title_html + rows
                    + f'<p class="mz-services-note">{_esc(_sample(lang, "services_note"))}</p></div>')
        items = info.get("items") if isinstance(info.get("items"), list) else []
        if not items:
            return ('<div class="mz-services">' + title_html
                    + '<p class="mz-services-empty">'
                    + _esc(_label(lang, c.get("empty_message"), "services_catalog", "empty_message")) + '</p></div>')
        rows = []
        for item in items:
            name = str(item.get("name") or "") if isinstance(item, dict) else ""
            if not name:
                continue
            # A fixed price isn't "starting from".
            says = "" if item.get("price_kind") == "fixed" else f"{_esc(str(price_label))}: "
            rows.append('<div class="mz-service">'
                        f'<p class="mz-service-name">{_esc(name)}</p>'
                        + (f'<p class="mz-service-desc">{_esc(str(item["description"]))}</p>'
                           if isinstance(item.get("description"), str) and item["description"] else "")
                        + (f'<p class="mz-service-price">{says}{_esc(str(item["starting_price"]))}</p>'
                           if isinstance(item.get("starting_price"), str) and item["starting_price"] else "")
                        + '</div>')
        if not rows:
            return ('<div class="mz-services">' + title_html
                    + '<p class="mz-services-empty">'
                    + _esc(_label(lang, c.get("empty_message"), "services_catalog", "empty_message")) + '</p></div>')
        return '<div class="mz-services">' + title_html + "".join(rows) + '</div>'

    if ntype == "service_request":
        # A visitor request for one published Help Desk service. The visitor route
        # passes `services` (the published selection, each with its opaque key);
        # previews, exports and the Studio canvas pass none and get a disabled
        # sample that can never post. The service list shows names only: no price
        # rides in this form and nothing here is payable.
        node_id = node.get("id") if isinstance(node.get("id"), str) else ""
        ar = lang == "ar"
        # Default copy follows the page language; anything the merchant typed wins.
        copy = {"success_message": ("شكرًا ليك. هنكلمك قريب.", "Thank you. We will contact you soon."),
                "reference_label": ("رقم طلبك", "Your request number"),
                "error_message": ("الطلب ما اتبعتش. راجع الاسم ورقم الموبايل والخدمة وجرّب تاني.",
                                  "We could not send your request. Check your name, phone number and service, then try again."),
                "submit_label": ("ابعت الطلب", "Send request"),
                "name_label": ("الاسم", "Your name"),
                "phone_label": ("رقم الموبايل", "Phone number"),
                "service_label": ("الخدمة", "Service"),
                "choose_label": ("اختار الخدمة", "Choose a service"),
                "note_label": ("محتاج إيه؟", "What do you need?"),
                "empty_message": ("مفيش خدمات متاحة للطلب دلوقتي.", "No services are available to request yet.")}

        def text(key):
            value = c.get(key)
            return value if isinstance(value, str) and value else copy[key][0 if ar else 1]
        parts = [_block_copy(node, lang, "title", "mz-form-title"),
                 _block_copy(node, lang, "intro", "mz-form-note")]
        info = services if isinstance(services, dict) else None
        if form_sent and form_sent == node_id:
            parts.append(f'<p class="mz-form-success" id="mz-f-{_esc(node_id)}-sent" role="status">'
                         f'{_esc(text("success_message"))}</p>')
            sent_ref = info.get("sent_ref") if info else None
            if isinstance(sent_ref, str) and re.fullmatch(r"ENQ-[0-9A-F]{10}", sent_ref):
                parts.append(f'<p class="mz-form-ref">{_esc(text("reference_label"))}: '
                             f'<bdi dir="ltr">{_esc(sent_ref)}</bdi></p>')
        submit = _esc(text("submit_label"))
        if info and form_sent != node_id and info.get("error_node") == node_id:
            parts.append(_phone_notice(lang) if info.get("error_field") == "phone" else
                         f'<p class="mz-form-error" role="alert">{_esc(text("error_message"))}</p>')
        labels = (("name", text("name_label")), ("phone", text("phone_label")),
                  ("service", text("service_label")), ("note", text("note_label")))
        label_for = dict(labels)

        def field(fname, control):
            fid = f"mz-sr-{node_id}-{fname}"
            return (f'<div class="mz-form-field"><label class="mz-form-label" for="{_esc(fid)}">'
                    f'{_esc(label_for[fname])}</label>{control}</div>')

        def control(fname, kind, options=""):
            fid = _esc(f"mz-sr-{node_id}-{fname}")
            if kind == "select":
                return (f'<select class="mz-form-input" id="{fid}" name="service" required>'
                        f'{options}</select>')
            if kind == "textarea":
                return (f'<textarea class="mz-form-input" id="{fid}" name="note" maxlength="2000" '
                        'rows="4"></textarea>')
            maxlen = 120 if fname == "name" else 40
            return (f'<input class="mz-form-input" id="{fid}" name="{fname}"{_input_type(kind)} '
                    f'maxlength="{maxlen}" required>')

        if info is None:
            opts = f'<option>{_esc(_sample(lang, "service"))}</option><option>{_esc(_sample(lang, "service2"))}</option>'
            body = "".join((field("name", control("name", "text")),
                            field("phone", control("phone", "tel")),
                            field("service", control("service", "select", opts)),
                            field("note", control("note", "textarea"))))
            return ('<div class="mz-form mz-form-inert mz-service-request">' + "".join(parts) + body
                    + f'<button class="mz-button mz-button-primary mz-form-submit" type="button" '
                      f'disabled>{submit}</button></div>')
        items = info.get("items") if isinstance(info.get("items"), list) else []
        chosen = info.get("preselect") if isinstance(info.get("preselect"), str) else None
        # Nothing is chosen for the visitor: a form sent without looking must not ask for the first service.
        choose = f'<option value="">{_esc(text("choose_label"))}</option>'
        options = "".join(
            f'<option value="{_esc(str(i["key"]))}"'
            + (' selected' if chosen is not None and str(i["key"]) == chosen else '')
            + f'>{_esc(str(i["name"]))}</option>'
            for i in items if isinstance(i, dict) and i.get("key") and i.get("name"))
        if not options:
            return ('<div class="mz-form mz-service-request">' + "".join(parts)
                    + '<p class="mz-services-empty">'
                    + _esc(text("empty_message"))
                    + '</p></div>')
        if form_action_base and PAGE_NODE_ID.fullmatch(node_id) and "/forms/" in form_action_base:
            base = form_action_base.replace("/forms/", "/requests/", 1).rstrip("/")
            action = f"{base}/{node_id}?lang={lang}"
            honeypot = ('<div class="mz-form-hp" aria-hidden="true"><label>Website'
                        '<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>')
            body = "".join((field("name", control("name", "text")),
                            field("phone", control("phone", "tel")),
                            field("service", control("service", "select", choose + options)),
                            field("note", control("note", "textarea"))))
            return (f'<form class="mz-form mz-service-request" method="post" action="{_esc(action)}">'
                    + "".join(parts) + body + honeypot
                    + f'<button class="mz-button mz-button-primary mz-form-submit" type="submit">{submit}</button></form>')
        return ('<div class="mz-form mz-form-inert mz-service-request">' + "".join(parts)
                + f'<button class="mz-button mz-button-primary mz-form-submit" type="button" '
                  f'disabled>{submit}</button></div>')

    if ntype == "cart":
        parts = [_block_copy(node, lang, "title", "mz-cart-title")]
        honeypot = ('<div class="mz-form-hp" aria-hidden="true"><label>Website'
                    '<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>')
        if not isinstance(cart, dict):
            # Inert sample everywhere but the visitor route (Studio canvas,
            # signed-in preview, offline render): sample lines that can never
            # post, mirroring the form block's inert variant.
            rows = "".join(
                f'<div class="mz-cart-line"><span class="mz-cart-name">{_esc(name)}</span>'
                f'<span class="mz-cart-unit">{unit}</span>'
                f'<span class="mz-cart-qtysample">{qty}</span>'
                f'<span class="mz-cart-total">{total}</span></div>'
                for name, unit, qty, total in (
                    (_sample(lang, "product"), "0.00", 1, "0.00"), (_sample(lang, "product2"), "0.00", 2, "0.00")))
            grand = (f'<div class="mz-cart-totalrow"><span>{_esc(_label(lang, c.get("total_label"), "cart", "total_label"))}</span>'
                     '<span class="mz-cart-grand">0.00</span></div>')
            # The way on to checkout, as a sample: on the live site it is a link to the
            # site's published checkout page whenever the cart has something in it.
            onward = (f'<span class="mz-button mz-button-primary mz-cart-checkout" aria-disabled="true">'
                      f'{_esc(_label(lang, None, "cart", "checkout_link"))}</span>')
            return '<div class="mz-cart mz-cart-inert">' + "".join(parts) + rows + grand + onward + '</div>'
        lines = cart.get("lines") if isinstance(cart.get("lines"), list) else []
        # What the shop can't sell now stays listed until the visitor takes it out: it is still
        # in the cart, and the cart's number counts it.
        out = cart.get("unavailable") if isinstance(cart.get("unavailable"), list) else []
        # A refused change comes back as a redirect with a reason code, never as a
        # silent no-op: the visitor has to know why the button did nothing. The
        # router sets cart["error"]; nothing else can. The add button and the
        # checkout form say their own.
        parts.append(_cart_notice(cart, lang, "cart_stock"))
        if not lines and not out:
            # The empty state is the block's, not the page's: a hand-written "your cart is empty"
            # paragraph beside a live cart block keeps saying it after something is in the cart.
            # Its wording follows the page's language rather than falling back to English.
            empty = _esc(_label(lang, c.get("empty_message"), "cart", "empty_message"))
            return ('<div class="mz-cart">' + "".join(parts)
                    + f'<p class="mz-cart-empty">{empty}</p></div>')
        # line ids are canonical uuid strings and unit/total are server-priced
        # display text, all built by the visitor route; everything is still
        # escaped as plain text here.
        set_action = f"{str(cart.get('set_base') or '').rstrip('/')}?lang={lang}"
        ar = lang.split("-")[0] == "ar"

        def remove_form_of(line: dict) -> str:
            return (
                f'<form class="mz-cart-rmform" method="post" action="{_esc(set_action)}">'
                f'<input type="hidden" name="product" value="{_esc(line["id"])}">'
                f'<input type="hidden" name="qty" value="0">'
                + honeypot
                + f'<button class="mz-button mz-cart-removebtn" type="submit">{_esc(_label(lang, c.get("remove_label"), "cart", "remove_label"))}</button></form>')

        rows = []
        for line in lines:
            qty_form = (
                f'<form class="mz-cart-qtyform" method="post" action="{_esc(set_action)}">'
                f'<input type="hidden" name="product" value="{_esc(line["id"])}">'
                + honeypot
                + f'<label class="mz-cart-qtylabel">{_esc(_label(lang, c.get("qty_label"), "cart", "qty_label"))}'
                  f'<input class="mz-cart-qty" type="number" name="qty" min="0" max="999" value="{line["qty"]}"></label>'
                  f'<button class="mz-button mz-cart-update" type="submit">{_esc(_label(lang, c.get("update_label"), "cart", "update_label"))}</button></form>')
            rows.append(
                f'<div class="mz-cart-line"><span class="mz-cart-name">{_esc(line["name"])}</span>'
                f'<span class="mz-cart-unit">{_esc(line["unit"])}</span>'
                + qty_form
                + f'<span class="mz-cart-total">{_esc(line["total"])}</span>'
                + remove_form_of(line)
                + (f'<p class="mz-cart-out">{_esc(_blocked_why(line, ar))}</p>' if line.get("problem") else "") + '</div>')
        for line in out:
            rows.append(
                '<div class="mz-cart-line mz-cart-line-out">'
                f'<span class="mz-cart-name" dir="auto">{_esc(line.get("name") or _BLOCKED_NAMELESS[0 if ar else 1])}</span>'
                f'<span class="mz-cart-unit">{_esc(_label(lang, c.get("qty_label"), "cart", "qty_label"))}: {line["qty"]}</span>'
                + remove_form_of(line)
                + f'<p class="mz-cart-out">{"مش متاح دلوقتي" if ar else "Not available now"} · {_esc(_blocked_why(line, ar))}</p></div>')
        grand = (f'<div class="mz-cart-totalrow"><span>{_esc(_label(lang, c.get("total_label"), "cart", "total_label"))}</span>'
                 f'<span class="mz-cart-grand">{_esc(str(cart.get("total") or ""))}</span></div>')
        if (_PAGE_CTX.get() or {}).get("storefront"):
            # The storefront's cart (ADR-020 P2-D3): photos on the lines and a summary that says
            # what delivery will cost before the checkout asks.
            from app.platform.site import shop_render
            rows = [row.replace('<span class="mz-cart-name"', shop_render.cart_line_photo(line) + '<span class="mz-cart-name"', 1)
                    for line, row in zip(lines + out, rows)]
            grand = shop_render.cart_summary(cart, lang) + grand
        if not lines:
            grand = ""  # nothing to pay for: no total, no delivery, no way on to the checkout
        # A cart with something in it leads on to checkout: the visitor route passes the
        # address of the site's published checkout page (root-relative, chosen by the
        # server, never from the request), and it goes through _site_link like every
        # other internal link so the site prefix and the visitor's ?lang= ride along.
        onward = ""
        checkout_href = cart.get("checkout_href")
        if lines and isinstance(checkout_href, str) and checkout_href.startswith("/") and not checkout_href.startswith("//"):
            onward = (f'<a class="mz-button mz-button-primary mz-cart-checkout" '
                      f'href="{_esc(_site_link(checkout_href, link_base, link_lang))}">'
                      f'{_esc(_label(lang, None, "cart", "checkout_link"))}</a>')
        if (_PAGE_CTX.get() or {}).get("storefront"):
            return ('<div class="mz-cart mz-cart-sf">' + "".join(parts) + '<div class="mz-cart-lines">' + "".join(rows)
                    + '</div>' + (f'<aside class="mz-cart-side">{grand}{onward}</aside>' if lines else "") + '</div>')
        return '<div class="mz-cart">' + "".join(parts) + "".join(rows) + grand + onward + '</div>'
    if ntype == "add_to_cart":
        # Projection-generated product purchase entry (card sections). Live only
        # when a hosting runtime passes the cart add-action base (the public
        # visitor route); otherwise an inert disabled button that can never post.
        style = s.get("style") if s.get("style") in ("primary", "secondary", "ghost", "soft") else "primary"
        align_cls = " mz-align-center" if s.get("align") == "center" else (" mz-align-end" if s.get("align") == "end" else "")
        label = _esc(c.get("label") or ("أضف للسلة" if lang == "ar" else "Add to cart"))
        # The product id is a language-neutral reference, not copy: a translated
        # label alone used to hide it (the active-language content object wins as
        # a whole), which turned the button inert on an Arabic page whose block
        # carried only its Arabic label. Read it with the per-field fallback the
        # renderer already uses for an image source or a link.
        product = _content_ref(node, lang, "product")
        if s.get("by_prescription"):  # set on the finished page (mark_prescriptions), never by an editor
            return f'<p class="mz-addcart mz-rx{align_cls}">{_esc(BY_PRESCRIPTION[0 if lang == "ar" else 1])}</p>'
        if cart_add_base and isinstance(product, str) and 1 <= len(product) <= 80:
            # lang rides the action URL so the post-add redirect returns the
            # visitor to the same language (same contract as the cart endpoints).
            action = f"{cart_add_base.rstrip('/')}?lang={lang}"
            honeypot = ('<div class="mz-form-hp" aria-hidden="true"><label>Website'
                        '<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>')
            return (_cart_notice(cart, lang, "stock") + _added_notice(cart, product, lang, link_base, link_lang)
                    + f'<form class="mz-addcart{align_cls}" method="post" action="{_esc(action)}">'
                    f'<input type="hidden" name="product" value="{_esc(product)}">' + honeypot
                    + f'<button class="mz-button mz-button-{style} mz-addcart-submit" type="submit">{label}</button></form>')
        return (f'<div class="mz-addcart mz-addcart-inert{align_cls}">'
                f'<button class="mz-button mz-button-{style} mz-addcart-submit" type="button" disabled>{label}</button></div>')

    if ntype == "checkout":
        # A native POST checkout form, wired only when a hosting runtime passes
        # the checkout dict for this page (the public visitor route). In previews
        # and exports the block renders its fields inert so it can never post
        # anywhere - the same rule as the contact form block.
        node_id = node.get("id") if isinstance(node.get("id"), str) else ""
        parts = [_block_copy(node, lang, "title", "mz-form-title")]
        ordered = checkout.get("ordered") if isinstance(checkout, dict) else None
        confirmation = checkout.get("confirmation") if isinstance(checkout, dict) else None
        if isinstance(ordered, str) and ORDER_NUMBER.fullmatch(ordered):
            if not (isinstance(confirmation, dict) and confirmation.get("number") == ordered):
                # No order found for this browser (no cart, no token, another order's): a number in
                # an address is neither repeated nor confirmed (sf5 trial).
                note = _label(lang, None, "checkout", "unconfirmed_message")
                return ('<div class="mz-form mz-checkout mz-checkout-unconfirmed">' + "".join(parts)
                        + f'<p class="mz-form-success" role="status">{_esc(note)}</p></div>')
            if (_PAGE_CTX.get() or {}).get("storefront"):
                # The order's own confirmation (ADR-020 P2-D3, B17), for the browser that placed it.
                from app.platform.site import shop_render
                return shop_render.confirmation_html(confirmation, c, lang)
            success = _label(lang, c.get("success_message"), "checkout", "success_message")
            order_label = _label(lang, c.get("order_label"), "checkout", "order_label")
            return ('<div class="mz-form mz-checkout mz-checkout-done">' + "".join(parts)
                    + f'<p class="mz-form-success" role="status">{_esc(success)}</p>'
                    + f'<p class="mz-checkout-orderno">{_esc(order_label)}: {_esc(ordered)}</p></div>')
        bad_field, bad_text = _checkout_error(cart.get("error") if isinstance(cart, dict) else None, lang)
        fields = [("name", _label(lang, c.get("name_label"), "checkout", "name_label"), "text", 128, True),
                  ("phone", _label(lang, c.get("phone_label"), "checkout", "phone_label"), "tel", 32, True),
                  ("address", _label(lang, c.get("address_label"), "checkout", "address_label"), "textarea", 1000, False),
                  ("notes", _label(lang, c.get("notes_label"), "checkout", "notes_label"), "textarea", 1000, False)]
        # A signed-in visitor's default address arrives as prefill (design D8). It
        # only fills the fields: the posted values are still what becomes the order.
        prefill = checkout.get("prefill") if isinstance(checkout, dict) else None
        if not isinstance(prefill, dict):
            prefill = {}
        # A refused checkout comes back with what the visitor sent (sf7 trial), over any prefill.
        draft = checkout.get("draft") if isinstance(checkout, dict) else None
        if not isinstance(draft, dict):
            draft = {}
        prefill = {**prefill, **{k: v for k, v in draft.items() if k != "delivery"}}
        delivery = checkout.get("delivery") if isinstance(checkout, dict) else None
        blocked = _blocked_notice(checkout, isinstance(cart, dict) and cart.get("error") == "checkout_items",
                                  lang, link_base, link_lang, f"mz-co-{node_id}")
        if blocked and not checkout.get("can_go_on"):
            # Nothing to order: why and the ways out, no form. What was typed waits in the visitor's browser.
            return f'<div class="mz-form mz-checkout">{"".join(parts)}{blocked}</div>'
        if bad_field == "delivery" and not isinstance(delivery, dict):
            bad_field = None  # no choices drawn to point at: the summary says it
        if bad_field:
            # One short line on top for screen readers and a link to the field; the reason itself
            # sits beside the field, which takes the focus.
            target = f"mz-f-{node_id}-delivery-0" if bad_field == "delivery" else f"mz-f-{node_id}-{bad_field}"
            label = (("هتستلم إزاي" if lang == "ar" else "How you get it") if bad_field == "delivery"
                     else next(f[1] for f in fields if f[0] == bad_field))
            lead = "الطلب ما اتبعتش. راجع:" if lang == "ar" else "Your order wasn't sent. Check:"
            parts.append(f'<div class="mz-form-error mz-form-summary" role="alert">{_esc(lead)} '
                         f'<a href="#{_esc(target)}">{_esc(label)}</a></div>')
        above = ""
        if blocked and (_PAGE_CTX.get() or {}).get("storefront"):
            above = blocked  # over the form and its summary aside
        elif blocked:
            parts.append(blocked)
        elif bad_text and not bad_field:
            parts.append(f'<p class="mz-form-error" role="alert">{_esc(bad_text)}</p>')
        stepped = bool((_PAGE_CTX.get() or {}).get("storefront"))
        updates = checkout.get("updates") if isinstance(checkout, dict) else None
        fields_at = len(parts)
        for fname, flabel, fkind, fmax, frequired in fields:
            if fname == "address" and isinstance(delivery, dict):
                parts.append(_delivery_choices(delivery, lang, node_id, draft.get("delivery"),
                                               bad_text if bad_field == "delivery" else None))
            elif fname == "address" and isinstance(checkout, dict) and not stepped:
                # No zone and no pickup set (site/delivery.py). The stepped checkout says it in its summary.
                parts.append("<p>" + ("هنتفق معاك على التوصيل ومصاريفه بعد الطلب." if lang == "ar"
                                      else "We'll agree delivery and its cost with you after you order.") + "</p>")
            field_id = f"mz-f-{node_id}-{fname}"
            label_html = f'<label class="mz-form-label" for="{_esc(field_id)}">{_esc(flabel)}</label>'
            req = " required" if frequired else ""
            value = prefill.get(fname)
            # A value that would not fit the field whole is dropped rather than
            # truncated: half a phone number is a wrong number.
            value = value if isinstance(value, str) and len(value) <= fmax else ""
            said = ""
            if fname == bad_field:
                # The refused field: marked, described by its reason, and focused on load.
                req += f' aria-invalid="true" aria-describedby="{_esc(field_id)}-err" autofocus'
                said = f'<p class="mz-form-error mz-field-error" id="{_esc(field_id)}-err">{_esc(bad_text)}</p>'
            if fkind == "textarea":
                control = (f'<textarea class="mz-form-input" id="{_esc(field_id)}" name="{fname}" '
                           f'maxlength="{fmax}" rows="3"{req}>{_esc(value)}</textarea>')
            else:
                filled = f' value="{_esc(value)}"' if value else ""
                control = (f'<input class="mz-form-input" id="{_esc(field_id)}" name="{fname}"'
                           f'{_input_type(fkind)} maxlength="{fmax}"{req}{filled}>')
            field = f'<div class="mz-form-field">{label_html}{control}{said}</div>'
            if fname == "phone" and isinstance(updates, dict):
                field += _updates_question(updates.get("shop"), lang, node_id, draft.get("updates"))
            parts.append(field)
        aside = ""
        if stepped:
            # The storefront's checkout (ADR-020 P2-D3): three numbered steps and a summary aside.
            from app.platform.site import shop_render
            steps, aside = shop_render.checkout_steps(parts[fields_at:], checkout, lang)
            parts = parts[:fields_at] + [steps]
        submit = _esc(_label(lang, c.get("submit_label"), "checkout", "submit_label"))
        post_base = checkout.get("post_base") if isinstance(checkout, dict) else None
        if post_base:
            # lang rides the action URL so the post-checkout redirect returns the
            # visitor to the same language; the honeypot matches the form block's.
            action = f"{str(post_base).rstrip('/')}?lang={lang}"
            honeypot = ('<div class="mz-form-hp" aria-hidden="true"><label>Website'
                        '<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>')
            form_id = f' id="mz-co-{_esc(node_id)}"' if blocked else ""
            form = (f'<form class="mz-form mz-checkout"{form_id} method="post" action="{_esc(action)}">'
                    + "".join(parts) + honeypot
                    + f'<button class="mz-button mz-button-primary mz-form-submit" type="submit">{submit}</button></form>')
            return f'<div class="mz-checkout-sf">{above}{form}{aside}</div>' if stepped else form
        inert = ('<div class="mz-form mz-form-inert mz-checkout">' + "".join(parts)
                 + f'<button class="mz-button mz-button-primary mz-form-submit" type="button" disabled>{submit}</button></div>')
        return f'<div class="mz-checkout-sf">{inert}{aside}</div>' if stepped else inert
    if ntype == "maintenance_track":
        # Repair tracking lookup (design D4/D6). Live POST form only when a hosting
        # runtime passes the track dict (the public visitor route); previews and
        # exports render the same fields inert so it can never post anywhere. A
        # spent lookup token shows only the public view: device label with the
        # ticket's code, step position, public note and update date.
        node_id = node.get("id") if isinstance(node.get("id"), str) else ""
        labels = TRACK_STEP_LABELS.get(lang) or TRACK_STEP_LABELS["en"]
        ar = lang == "ar"
        parts = [_block_copy(node, lang, "title", "mz-form-title")]
        result = track.get("result") if isinstance(track, dict) else None
        name = None
        if isinstance(result, dict):
            own, own_en = (v if isinstance(v, str) and v.strip() else None
                           for v in (result.get("step_name"), result.get("step_name_en")))
            ladder = labels.get(result["step_key"]) if isinstance(result.get("step_key"), str) else None
            # The workspace's name for the stage; in English its English name, else the ladder's
            # English words, else its Arabic name.
            name = (own or ladder) if ar else (own_en or ladder or own)
        if isinstance(result, dict) and name and isinstance(result.get("device_label"), str):
            key = result.get("step_key")
            pos, total = result.get("step_position"), result.get("step_total")
            step_text = name
            if (key != "cancelled" and isinstance(pos, int) and not isinstance(pos, bool)
                    and isinstance(total, int) and not isinstance(total, bool) and 1 <= pos <= total <= 20):
                step_text = (f"الخطوة {pos} من {total}" if ar else f"Step {pos} of {total}") + f" · {name}"
            code = result.get("tracking_code")
            code_html = (f' · <bdi class="mz-track-code" dir="ltr">{_esc(code)}</bdi>'
                         if isinstance(code, str) and _TRACK_CODE.fullmatch(code) else "")
            parts.append(f'<p class="mz-track-device"><bdi>{_esc(result["device_label"])}</bdi>{code_html}</p>')
            parts.append(f'<p class="mz-track-step" role="status">{_esc(step_text)}</p>')
            parts.append(_track_branch(result, lang))
            parts.append(_track_warranty(result, lang))
            note = result.get("public_note")
            if isinstance(note, str) and note:
                parts.append(f'<p class="mz-track-note">{_esc(note)}</p>')
            if updated := _track_day(result.get("updated_on"), lang):
                parts.append(f'<p class="mz-track-updated">{"آخر تحديث" if ar else "Last update"}: {_esc(updated)}</p>')
            parts.append(_track_price(result, track, lang))
            return '<div class="mz-form mz-track mz-track-result">' + "".join(parts) + '</div>'
        if isinstance(track, dict) and track.get("not_found") is True:
            msg = c.get("not_found_text") or (
                "ما لقيناش جهاز بالكود ورقم الموبايل دول. راجعهم وجرّب تاني." if ar
                else "We could not find a repair for that code and phone number. Check both and try again.")
            parts.append(f'<p class="mz-form-error" role="alert">{_esc(msg)}</p>')
        elif isinstance(track, dict) and track.get("expired") is True:
            msg = ("الصفحة فضلت مفتوحة كتير وردك ما اتسجلش. اكتب الكود ورقم الموبايل تاني عشان تشوف آخر حالة." if ar
                   else "This page ran out of time before your answer was saved. Enter the code and phone number again "
                        "to see where things stand.")
            parts.append(f'<p class="mz-form-error" role="alert">{_esc(msg)}</p>')
        fields = [("code", c.get("code_label") or ("كود التتبع" if ar else "Tracking code"), "text", 12),
                  ("phone", c.get("phone_label") or ("رقم الموبايل" if ar else "Phone"), "tel", 32)]
        for fname, flabel, fkind, fmax in fields:
            field_id = f"mz-f-{node_id}-{fname}"
            label_html = f'<label class="mz-form-label" for="{_esc(field_id)}">{_esc(flabel)}</label>'
            extra = ' autocapitalize="characters" spellcheck="false" autocomplete="off"' if fname == "code" else ""
            hint = _TRACK_HINTS[fname][0 if ar else 1].format(code=_TRACK_EXAMPLE)
            control = (f'<input class="mz-form-input" id="{_esc(field_id)}" name="{fname}"'
                       f'{_input_type(fkind)} maxlength="{fmax}" required{extra} aria-describedby="{_esc(field_id)}-hint">'
                       f'<p class="mz-track-hint" id="{_esc(field_id)}-hint">{hint}</p>')
            parts.append(f'<div class="mz-form-field">{label_html}{control}</div>')
        submit = _esc(c.get("submit_label") or ("تتبع جهازي" if ar else "Track my device"))
        post_base = track.get("post_base") if isinstance(track, dict) else None
        if post_base:
            action = f"{str(post_base).rstrip('/')}?lang={lang}"
            honeypot = ('<div class="mz-form-hp" aria-hidden="true"><label>Website'
                        '<input type="text" name="website" tabindex="-1" autocomplete="off"></label></div>')
            return (f'<form class="mz-form mz-track" method="post" action="{_esc(action)}">'
                    + "".join(parts) + honeypot
                    + f'<button class="mz-button mz-button-primary mz-form-submit" type="submit">{submit}</button></form>')
        return ('<div class="mz-form mz-form-inert mz-track">' + "".join(parts)
                + f'<button class="mz-button mz-button-primary mz-form-submit" type="button" disabled>{submit}</button></div>')
    if ntype == "module_strip":
        from app.platform.site.module_pages import strip_html
        return strip_html(node, c, lang)
    if ntype == "page_band":
        return _page_band_html(s, c, lang, link_lang)
    if ntype in _SHOP_TYPES:
        from app.platform.site import shop_render
        return shop_render.block_html(ntype, node, s, c, lang)
    if ntype == "empty_state":
        return _empty_state_html(s, c, lang, link_base, link_lang)
    if ntype == "spacer":
        return '<div class="mz-spacer" aria-hidden="true"></div>'
    if ntype == "divider":
        style = s.get("style") if s.get("style") in ("solid", "dashed", "dotted") else "solid"
        return f'<hr class="mz-divider mz-divider-{style}">'
    if ntype == "html":
        return f'<div class="mz-html">{sanitize_html(c.get("html", ""), EXTRA_TAGS)}</div>'
    return ""


_BAND_SURFACES = ("dark", "primary", "card")
_CRUMBS_LABEL = {"ar": "مسار الصفحة", "en": "Breadcrumb"}
_HOME_LABEL = {"ar": "الرئيسية", "en": "Home"}


def _ui(lang: str, pair: dict) -> str:
    return pair["ar"] if lang.split("-")[0] == "ar" else pair["en"]


def _page_band_html(s: dict, c: dict, lang: str, link_lang: str | None) -> str:
    """The page title band (ADR-020 D6): breadcrumbs, the page's level-1 heading, a lead and an
    optional photo on the far side. An empty title is the page's own title in this language."""
    ctx = _PAGE_CTX.get() or {}
    title = c.get("title") if isinstance(c.get("title"), str) else ""
    title = title.strip() or str(ctx.get("title") or "").strip()
    if not title:
        return ""
    surface = s.get("surface") if s.get("surface") in _BAND_SURFACES else "dark"
    classes = ["mz-band", f"mz-band-{surface}"]
    if s.get("size") == "compact":
        classes.append("mz-band-compact")
    crumbs = ""
    # Under another page (a guide), the way ends at that one: the heading right below says this page's title.
    home, crumb = ctx.get("home_href"), ctx.get("crumb")
    if s.get("crumbs") is not False and isinstance(home, str) and home and not ctx.get("is_home"):
        crumbs = (f'<nav aria-label="{_esc(_ui(lang, _CRUMBS_LABEL))}"><ol class="mz-crumbs">'
                  f'<li><a href="{_esc(home)}">{_esc(_ui(lang, _HOME_LABEL))}</a></li>'
                  + (f'<li><a href="{_esc(_site_link(crumb[1], ctx.get("link_base"), ctx.get("link_lang")))}">{_esc(crumb[0])}</a></li>'
                     if crumb else f'<li><span aria-current="page" dir="auto">{_esc(title)}</span></li>') + '</ol></nav>')
    photo = plate = ""
    image = _safe_src(c.get("image"))
    if title == ctx.get("route_title"):
        # A category's page: its name is said here, with its photo, and not again over its products (listing_html).
        ctx["route_said"] = True
        if isinstance(ctx.get("route_image"), dict):
            from app.platform.site.shop_render import category_plate
            image = None
            plate = f'<span class="mz-band-cat mz-cat-plate">{category_plate(ctx["route_image"], "(max-width:768px) 104px, 176px", eager=True)}</span>'
            classes.append("mz-band-has-cat")
    if image:
        alt = c.get("image_alt") if isinstance(c.get("image_alt"), str) else ""
        photo = (f'<figure class="mz-band-photo"><img src="{_esc(image)}" alt="{_esc(alt.strip()[:120])}" '
                 f'decoding="async"></figure>')
        classes.append("mz-band-has-photo")
    lead = c.get("lead") if isinstance(c.get("lead"), str) else ""
    lead_html = f'<p class="mz-band-lead" dir="auto">{_esc(lead.strip())}</p>' if lead.strip() else ""
    words = f'{crumbs}<h1 dir="auto">{_esc(title)}</h1>{lead_html}'
    return (f'<section class="{" ".join(classes)}">{photo}<div class="mz-band-inner">'
            + (f'<div class="mz-band-words">{words}</div>{plate}' if plate else words) + '</div></section>')


_EMPTY_SEARCH_LABEL = {"ar": "ابحث في الموقع", "en": "Search the site"}


def _empty_state_html(s: dict, c: dict, lang: str, link_base: str | None, link_lang: str | None) -> str:
    """A state with nothing to show (ADR-020 D7): icon, title, line, the site search when the
    header has one, and up to two ways on. The main heading of a notice page, else a level 2."""
    ctx = _PAGE_CTX.get() or {}
    title = c.get("title") if isinstance(c.get("title"), str) else ""
    text = c.get("text") if isinstance(c.get("text"), str) else ""
    icon = s.get("icon") if isinstance(s.get("icon"), str) and s.get("icon") in _ICON_MARKUP else "Package"
    tag = "h1" if ctx.get("notice") else "h2"
    parts = [f'<span class="mz-empty-icon">{_icon_svg(icon)}</span>',
             f'<{tag} dir="auto">{_esc(title.strip())}</{tag}>']
    if text.strip():
        parts.append(f'<p dir="auto">{_esc(text.strip())}</p>')
    search = ctx.get("search")
    if s.get("search") is True and isinstance(search, dict):
        label = search.get("placeholder") or _ui(lang, _EMPTY_SEARCH_LABEL)
        hidden = (f'<input type="hidden" name="lang" value="{_esc(link_lang)}">' if link_lang else "")
        parts.append(f'<form class="mz-empty-search" role="search" action="{_esc(search["action"])}" method="get">'
                     f'<input type="search" name="q" placeholder="{_esc(label)}" aria-label="{_esc(label)}">{hidden}'
                     f'<button type="submit" aria-label="{_esc(label)}">{_header_icon("search")}</button></form>')
    links = []
    for key, cls in (("primary", "mz-empty-primary"), ("secondary", "mz-empty-secondary")):
        label = c.get(f"{key}_label")
        href = _safe_href(c.get(f"{key}_href"))
        if isinstance(label, str) and label.strip() and href is not None:
            links.append(f'<a class="{cls}" href="{_esc(_site_link(href, link_base, link_lang))}">{_esc(label.strip())}</a>')
    if links:
        parts.append(f'<div class="mz-empty-actions">{"".join(links)}</div>')
    return f'<div class="mz-empty">{"".join(parts)}</div>'


def _render_node(node: dict, lang: str, device: str, link_base: str | None = None,
                 form_action_base: str | None = None, form_sent: str | None = None,
                 cart: dict | None = None, cart_add_base: str | None = None,
                 checkout: dict | None = None, track: dict | None = None,
                 account: dict | None = None, services: dict | None = None,
                 link_lang: str | None = None) -> str:
    # Per-device visibility on the single-render visitor route: the page is
    # rendered once (desktop settings) and narrow viewports adapt through media
    # queries, so a mobile `visible` override becomes a CSS class instead of a
    # second render pass. A node hidden everywhere is still skipped entirely.
    device_visibility_class = ""
    if _settings(node, device).get("visible") is False:
        if device == "desktop" and ((node.get("settings") or {}).get("mobile") or {}).get("visible") is True:
            device_visibility_class = "mz-show-mobile"
        else:
            return ""
    elif device == "desktop" and ((node.get("settings") or {}).get("mobile") or {}).get("visible") is False:
        device_visibility_class = "mz-hide-mobile"
    rendered = _render_node_inner(node, lang, device, link_base, form_action_base, form_sent, cart, cart_add_base,
                                  checkout, track, account, services, link_lang)
    if not rendered:
        return ""
    if device_visibility_class:
        classes = [device_visibility_class]
    else:
        classes = []
    # Only registry enum tokens become classes, never arbitrary CSS from the tree.
    settings = _settings(node, device)
    schema = PAGE_BLOCKS[node["type"]]["settings"]
    # A card draws its background, padding, corner radius and edge on the element inside the
    # wrapper (see its branch in _render_node_inner). A section echoes its padding on the
    # inner <section> for the same reason. Either way the token must not also land on the
    # wrapper, or the box would be padded twice.
    surface_owned = node["type"] == "card"
    inner_owned = {"card": ("background", "padding", "border"), "section": ("padding",)}.get(node["type"], ())
    for key, value in settings.items():
        if key in inner_owned:
            continue
        spec = schema.get(key)
        if isinstance(spec, tuple) and spec[0] in ("choice", "border") and value in spec[1]:
            classes.append("mz-" + key.replace("_", "-") + "-" + value)
    if settings.get("rounded") is True and not surface_owned:
        classes.append("mz-rounded")
    if settings.get("bleed") is True and node["type"] == "columns":
        classes.append("mz-bleed")
    if settings.get("background_fit") == "end_band" and settings.get("background_image"):
        classes.append("mz-bg-band")
    mobile_seg = (node.get("settings") or {}).get("mobile") or {}
    width_pct = settings.get("width_pct")
    width_ok = isinstance(width_pct, int) and not isinstance(width_pct, bool) and 10 <= width_pct <= 100
    width_m = mobile_seg.get("width_pct")
    width_m_ok = isinstance(width_m, int) and not isinstance(width_m, bool) and 10 <= width_m <= 100
    if width_ok or width_m_ok:
        classes.append("mz-width-custom")
    min_h = settings.get("min_height_px")
    min_h_ok = isinstance(min_h, int) and not isinstance(min_h, bool) and 40 <= min_h <= 1200
    min_h_m = mobile_seg.get("min_height_px")
    min_h_m_ok = isinstance(min_h_m, int) and not isinstance(min_h_m, bool) and 40 <= min_h_m <= 1200
    if min_h_ok or min_h_m_ok:
        classes.append("mz-minh-custom")
    bg_style = _background_image_style(node["type"], settings, lang)
    if bg_style:
        classes.append("mz-bg-image")
    # Numeric px only (validated above); the class applies it to the element inside.
    style = bg_style or ""
    if min_h_ok:
        style = (style + ";" if style else "") + f"--mz-minh:{min_h}px"
    if width_ok:
        style = (style + ";" if style else "") + f"--mz-width:{width_pct}%"
    if min_h_m_ok:
        style = (style + ";" if style else "") + f"--mz-minh-m:{min_h_m}px"
    if width_m_ok:
        style = (style + ";" if style else "") + f"--mz-width-m:{width_m}%"
    class_value = _esc(" ".join(classes))
    style_attr = f' style="{style}"' if style else ""
    return f'<div id="{_esc(node["id"])}" class="mz-node {class_value}"{style_attr}>{rendered}</div>'


_DEVICE_QUERIES = {"tablet": "(min-width:769px) and (max-width:1024px)", "mobile": "(max-width:768px)"}


def _device_override_css(tree: dict) -> str:
    """Per-device settings the single desktop render cannot express as a class.

    The visitor page is rendered once from desktop settings. `visible` travels as a class and
    width/min-height as a custom property, but padding, gap and column count decide the shape
    of the box itself, so a declared tablet/mobile value becomes one id-scoped rule per node
    under the matching breakpoint (docs/builder/responsive-publish.md). Only registry enum
    tokens and whole column counts are emitted, never CSS from the tree, and the id selector
    outranks the base `.mz-*` classes, so a device value wins wherever the cascade puts it.
    A node that declares nothing for a device inherits the desktop value, exactly as the
    studio's per-device preview merges settings."""
    rules: dict[str, list[str]] = {"tablet": [], "mobile": []}

    def walk(node) -> None:
        if not isinstance(node, dict):
            return
        nid, ntype = node.get("id"), node.get("type")
        declared = node.get("settings") if isinstance(node.get("settings"), dict) else {}
        if isinstance(nid, str) and nid and PAGE_NODE_ID.fullmatch(nid) and ntype in PAGE_BLOCKS:
            for device in ("tablet", "mobile"):
                segment = declared.get(device) if isinstance(declared.get(device), dict) else {}
                if not segment:
                    continue
                out = rules[device]
                pad = segment.get("padding")
                gap = segment.get("gap")
                if ntype == "section":
                    # Padding and gap sit on the inner <section>, the box the desktop render
                    # already echoes the token onto.
                    if isinstance(pad, str) and pad in _SPACER_PX:
                        out.append(f"#{nid}>.mz-section{{padding:{_SPACER_PX[pad]}px}}")
                    if isinstance(gap, str) and gap in _SPACER_PX:
                        out.append(f"#{nid}>.mz-section{{gap:{_SPACER_PX[gap]}px}}")
                elif ntype == "columns":
                    stack = segment.get("stack")
                    count = segment.get("columns")
                    if stack is True:
                        out.append(f"#{nid}>.mz-columns{{grid-template-columns:1fr}}")
                    elif isinstance(count, int) and not isinstance(count, bool) and 1 <= count <= 12:
                        out.append(f"#{nid}>.mz-columns{{grid-template-columns:repeat({count},minmax(0,1fr))}}")
                    if isinstance(gap, str) and gap in _SPACER_PX:
                        out.append(f"#{nid}>.mz-columns{{gap:{_SPACER_PX[gap]}px}}")
                elif ntype == "column":
                    if isinstance(pad, str) and pad in _SPACER_PX:
                        out.append(f"#{nid}{{padding:{_SPACER_PX[pad]}px}}")
                elif ntype == "card":
                    if isinstance(pad, str) and pad in _SPACER_PX:
                        out.append(f"#{nid}>.mz-card{{padding:{_SPACER_PX[pad]}px}}")
        for child in node.get("children") or []:
            walk(child)

    walk(tree)
    return "".join(f"@media{_DEVICE_QUERIES[device]}{{{''.join(rules[device])}}}"
                   for device in ("tablet", "mobile") if rules[device])


def _background_image_style(node_type: str, settings: dict, lang: str = "ar") -> str:
    """Validated background-image layer for section/column bands. The URL is a registry
    "url" setting (page_url rules, no CSS-significant characters), dim is a fixed choice
    layering a theme-dark scrim; the value never carries arbitrary CSS.
    background_fit "end_band" pins the image to the inline-end edge at 40% width,
    full height, no repeat - the source-composition card pattern of a content card
    with a photo occupying its end side; the edge follows the page direction."""
    if node_type not in ("section", "column"):
        return ""
    url = settings.get("background_image")
    if not isinstance(url, str) or not url:
        return ""
    if not page_url(url, "url") or any(ch in url for ch in "();"):
        return ""
    layers = []
    dim = settings.get("background_dim")
    if dim in ("soft", "strong"):
        pct = "45%" if dim == "soft" else "72%"
        scrim = f"color-mix(in srgb, var(--dark, #20303C) {pct}, transparent)"
        layers.append(f"linear-gradient({scrim}, {scrim})")
    layers.append(f'url(&quot;{_esc(url)}&quot;)')
    style = "background-image:" + ", ".join(layers)
    if settings.get("background_fit") == "end_band":
        # The band renders as a ::before side panel (see _BASE_CSS .mz-bg-band),
        # not as the element's own background: exact 40% width, cover-cropped
        # (never distorted), direction-aware edge, hidden on small viewports.
        return f'--mz-bg:url(&quot;{_esc(url)}&quot;)'
    return style


# A plain link keeps the surface it sits on: a linked product name reads as the name and not
# as a coloured underline, and the whole picture is a target without a border around it.
_BASE_CSS = (".mz-link-plain{color:inherit;text-decoration:none}"
             ".mz-order-row{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 16px;padding:10px 0;border-bottom:1px solid color-mix(in srgb,currentColor 12%,transparent)}"
             ".mz-order-number{font-weight:700;direction:ltr;unicode-bidi:isolate}.mz-order-status{opacity:.8}.mz-order-total{margin-inline-start:auto;font-variant-numeric:tabular-nums}"
             ".mz-link-plain:hover{text-decoration:underline}"
             ".mz-frame-square>a{display:block;width:100%;height:100%}")
_BASE_CSS += """
*{box-sizing:border-box}body{margin:0;background:var(--background,#FAF6F0);color:var(--foreground,#262321);font:18px/1.6 system-ui,sans-serif}
.mz-section{padding:32px;max-width:1200px;margin:auto}.mz-columns{display:grid;gap:24px}.mz-columns-1{grid-template-columns:1fr}.mz-columns-2{grid-template-columns:repeat(2,minmax(0,1fr))}.mz-columns-3{grid-template-columns:repeat(3,minmax(0,1fr))}.mz-columns-4{grid-template-columns:repeat(4,minmax(0,1fr))}.mz-columns-5{grid-template-columns:repeat(5,minmax(0,1fr))}.mz-columns-6{grid-template-columns:repeat(6,minmax(0,1fr))}.mz-columns-7{grid-template-columns:repeat(7,minmax(0,1fr))}.mz-columns-8{grid-template-columns:repeat(8,minmax(0,1fr))}.mz-columns-9{grid-template-columns:repeat(9,minmax(0,1fr))}.mz-columns-10{grid-template-columns:repeat(10,minmax(0,1fr))}.mz-columns-11{grid-template-columns:repeat(11,minmax(0,1fr))}.mz-columns-12{grid-template-columns:repeat(12,minmax(0,1fr))}.mz-stack{grid-template-columns:1fr}
.mz-heading{line-height:1.15;margin:0 0 24px;font-weight:750}.mz-heading mark{background:none;color:var(--primary,#651E2C)}h1{font-size:clamp(32px,4.8vw,64px)}h2.mz-heading{font-size:clamp(26px,3vw,38px)}h3.mz-heading{font-size:clamp(21px,2.2vw,27px)}.mz-text p{margin:0 0 24px}.mz-image{display:block;width:100%;height:auto}.mz-frame{display:block;border-radius:inherit;overflow:hidden}.mz-frame-square{aspect-ratio:1/1;display:flex;align-items:center;justify-content:center;background:var(--card,#fff)}.mz-frame-square .mz-image{width:100%;height:100%;object-fit:contain}.mz-rounded{border-radius:var(--radius,16px)}.mz-site-header nav{flex-wrap:wrap;min-width:0}.mz-site-header nav a,.mz-site-footer a{min-height:44px;display:inline-flex;align-items:center}.mz-rounded img{border-radius:var(--radius,16px)}.mz-node:has(>.mz-button){display:inline-block;vertical-align:top}.mz-node:has(>.mz-image):where(.mz-width-half,.mz-width-third,.mz-width-two_thirds){display:inline-block;vertical-align:top}.mz-button{display:inline-block;margin:0 0 24px;margin-inline-end:12px;padding:12px 24px;border-radius:var(--radius,8px);text-decoration:none;background:var(--primary,#651E2C);color:var(--primary-foreground,#FAF6F0)}.mz-button-secondary{background:var(--foreground,#262321);color:var(--background,#FAF6F0)}.mz-button-ghost{background:none;color:var(--primary,#651E2C);outline:1px solid currentColor}.mz-icon-list{list-style:none;padding-inline-start:0;margin:24px 0;display:grid;gap:12px}.mz-icon-list li{display:flex;align-items:center;gap:10px}.mz-icon-list .mz-icon{width:1.25em;height:1.25em;flex:none;color:var(--primary,#651E2C)}.mz-gallery{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.mz-gallery img{width:100%}.mz-gallery[data-mode=slider]{display:flex;overflow:auto;scroll-snap-type:x mandatory}.mz-gallery[data-mode=slider] img{flex:0 0 85%;scroll-snap-align:start}.mz-embed iframe{width:100%;aspect-ratio:16/9;border:0}.mz-embed[data-aspect="4:3"] iframe{aspect-ratio:4/3}.mz-embed[data-aspect="1:1"] iframe{aspect-ratio:1}.mz-divider-dashed{border-style:dashed}.mz-divider-dotted{border-style:dotted}.mz-align-start{text-align:start}.mz-align-center{text-align:center}.mz-align-end{text-align:end}.mz-background-background{background:var(--background,#FAF6F0);color:var(--foreground,#262321)}.mz-background-card{background:var(--card,#fff);color:var(--foreground,#262321)}.mz-background-primary{background:var(--primary,#651E2C);color:var(--primary-foreground,#FAF6F0)}.mz-background-dark{background:var(--dark,#20303C);color:var(--dark-foreground,#F3EEE4)}.mz-background-dark-raised,.mz-background-dark_raised{background:var(--dark-raised,color-mix(in srgb,var(--dark,#20303C) 88%,#fff));color:var(--dark-foreground,#F3EEE4)}.mz-background-dark .mz-button-ghost,.mz-background-dark-raised .mz-button-ghost,.mz-background-dark_raised .mz-button-ghost{color:var(--dark-foreground,#F3EEE4)}.mz-button-soft{background:var(--background,#FAF6F0);color:var(--foreground,#262321);outline:1px solid color-mix(in srgb,var(--foreground,#262321) 22%,transparent)}.mz-icon-badge{display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:var(--radius,8px);color:var(--primary,#651E2C);margin:0 0 16px}.mz-icon-badge .mz-icon{width:55%;height:55%}.mz-size-s .mz-icon-badge{width:32px;height:32px}.mz-size-l .mz-icon-badge{width:56px;height:56px}.mz-tone-primary .mz-icon-badge{background:var(--primary,#651E2C);color:var(--primary-foreground,#FAF6F0)}.mz-tone-dark .mz-icon-badge{background:var(--dark,#20303C);color:var(--primary,#651E2C)}.mz-tone-card .mz-icon-badge{background:var(--card,#fff);color:var(--primary,#651E2C);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--foreground,#262321) 14%,transparent)}.mz-size-s .mz-heading{font-size:clamp(19px,2vw,24px)}.mz-size-m .mz-heading{font-size:clamp(26px,3.2vw,40px)}.mz-size-l .mz-heading{font-size:clamp(30px,4vw,52px)}.mz-wrap-balance .mz-heading{text-wrap:balance}.mz-heading-icon{display:inline-flex;align-items:center;justify-content:center;width:1.6em;height:1.6em;margin-inline-end:.4em;vertical-align:-.35em;color:var(--primary,#651E2C);background:color-mix(in srgb,var(--dark,#20303C) 92%,#000);border-radius:calc(var(--radius,8px)*.6)}.mz-heading-icon .mz-icon{width:62%;height:62%}.mz-max-width-narrow{max-width:720px;margin:auto}.mz-max-width-normal{max-width:1000px;margin:auto}.mz-max-width-wide{max-width:1400px;margin:auto}.mz-max-width-full{max-width:none}.mz-width-auto{width:auto}.mz-width-full{width:100%}.mz-width-half{width:50%}.mz-width-third{width:33.333%}.mz-width-two_thirds{width:66.666%}.mz-width-three_fifths{width:60%}.mz-min-height-s{min-height:240px}.mz-min-height-m{min-height:480px}.mz-min-height-l{min-height:720px}.mz-cols-custom{grid-template-columns:var(--mz-tracks)}.mz-node.mz-minh-custom>:first-child{min-height:var(--mz-minh,0)}.mz-node.mz-width-custom{width:var(--mz-width,100%);display:inline-block;vertical-align:top}.mz-node.mz-width-fit{width:fit-content;display:inline-block;vertical-align:top}
/* Visual effects: bounded theme-token treatments on the block surface (the wrapper's
   first child), registry tokens only, never arbitrary CSS from the tree. */
.mz-node.mz-shadow-s>:first-child{box-shadow:0 1px 3px rgb(0 0 0/.12),0 1px 2px rgb(0 0 0/.08)}
.mz-node.mz-shadow-m>:first-child{box-shadow:0 6px 16px rgb(0 0 0/.12),0 2px 6px rgb(0 0 0/.08)}
.mz-node.mz-shadow-l>:first-child{box-shadow:0 18px 44px rgb(0 0 0/.18),0 6px 14px rgb(0 0 0/.10)}
.mz-node.mz-gradient-soft>:first-child{background-image:linear-gradient(160deg,color-mix(in srgb,var(--card,#fff) 82%,transparent),color-mix(in srgb,var(--background,#FAF6F0) 55%,var(--card,#fff)))}
.mz-node.mz-gradient-brand>:first-child{background-image:linear-gradient(140deg,color-mix(in srgb,var(--primary,#007DA6) 16%,transparent),color-mix(in srgb,var(--primary,#007DA6) 42%,transparent))}
.mz-node.mz-gradient-dark>:first-child{background-image:linear-gradient(160deg,color-mix(in srgb,var(--dark-raised,#003459) 88%,transparent),var(--dark,#20303C))}
.mz-node.mz-hover-lift>:first-child{transition:transform .18s ease,box-shadow .18s ease}
.mz-node.mz-hover-lift:hover>:first-child{transform:translateY(-3px);box-shadow:0 10px 24px rgb(0 0 0/.14)}
.mz-node.mz-hover-glow>:first-child{transition:box-shadow .18s ease}
.mz-node.mz-hover-glow:hover>:first-child{box-shadow:0 0 0 2px color-mix(in srgb,var(--primary,#007DA6) 55%,transparent),0 8px 28px color-mix(in srgb,var(--primary,#007DA6) 35%,transparent)}
@media(prefers-reduced-motion:reduce){.mz-node.mz-hover-lift:hover>:first-child{transform:none}}.mz-canvas{position:relative;display:flex;flex-wrap:wrap;gap:16px}.mz-bg-image{background-size:cover;background-position:center}.mz-bg-band{position:relative}.mz-bg-band::before{content:"";position:absolute;inset-block:0;inset-inline-end:0;width:40%;background-image:var(--mz-bg);background-size:cover;background-position:center;border-start-end-radius:inherit;border-end-end-radius:inherit}.mz-bg-band>*{position:relative}@media(max-width:768px){.mz-bg-band::before{display:none}}.mz-content-width-three_fifths>.mz-column{width:60%}@media(max-width:768px){.mz-content-width-three_fifths>.mz-column{width:100%}}html{overflow-x:clip}.mz-site{overflow-x:clip}.mz-node.mz-bleed{margin-inline:calc(50% - 50vw);padding-inline:max(calc(50vw - 50%),16px)}.mz-show-mobile{display:none}@media(max-width:768px){.mz-show-mobile{display:block}.mz-hide-mobile{display:none}}.mz-site-header-dark{background:var(--dark,#20303C);color:var(--dark-foreground,#F3EEE4);border-bottom-color:color-mix(in srgb,var(--dark-foreground,#F3EEE4) 8%,transparent)}
.mz-art{min-height:320px;height:100%;display:flex;align-items:center;justify-content:center;position:relative;overflow:hidden;background:radial-gradient(ellipse at 45% 25%,#f2f4e8,transparent 65%),#d9e3d5}.mz-art-orb{width:150px;height:195px;border-radius:48% 48% 38% 38%;background:linear-gradient(115deg,#c0caac,#718463 75%,#516a50);box-shadow:inset -18px -10px 30px #344a3229,20px 25px 30px #40543f30;position:relative;z-index:2;transform:rotate(-12deg) translateY(-20px)}.mz-art-orb:before{content:'';display:block;width:60px;height:14px;background:#536b49;border-radius:50%;margin:15px auto;box-shadow:inset 0 5px 8px #182d1b66}.mz-art-plinth{position:absolute;width:220px;height:120px;background:linear-gradient(90deg,#ececdb,#b9c4ae);bottom:35px;border-radius:50% 50% 8% 8%;box-shadow:0 20px 30px #6879602a}.mz-art-sculpture-alt{background:radial-gradient(ellipse at 45% 25%,#f2f4e8,transparent 65%),#d8d4c7}.mz-art-sculpture-alt .mz-art-orb{border-radius:50%;width:185px;height:185px;background:linear-gradient(115deg,#e5d1a8,#ad8f60);transform:rotate(15deg) translateY(-20px)}
.mz-text ul{list-style:disc;padding-inline-start:1.4em;margin:0 0 24px}.mz-text ol{list-style:decimal;padding-inline-start:1.4em;margin:0 0 24px}.mz-text li{margin:0 0 10px}.mz-text li>p{margin:0}.mz-text,.mz-text p,.mz-text li{unicode-bidi:plaintext}
.mz-text-eyebrow p{text-transform:uppercase;letter-spacing:.14em;font-size:13px;opacity:.75}.mz-text-check_list ul{list-style:none;padding-inline-start:0}.mz-text-check_list li{position:relative;padding-inline-start:30px;margin-bottom:10px}.mz-text-check_list li::before{content:"";position:absolute;inset-inline-start:7px;top:4px;width:6px;height:12px;border:solid var(--primary,#651E2C);border-width:0 2.5px 2.5px 0;transform:rotate(45deg)}.mz-text-bullet_list ul{list-style:disc;padding-inline-start:1.35em}.mz-text-number_list ol{list-style:decimal;padding-inline-start:1.35em}.mz-text-bullet_list li,.mz-text-number_list li{margin-bottom:8px}.mz-text-note p{text-transform:uppercase;letter-spacing:.1em;font-size:12px;opacity:.55}
.mz-site-header{display:flex;align-items:center;justify-content:space-between;gap:24px;padding:16px 32px;border-bottom:1px solid color-mix(in srgb,currentColor 8%,transparent)}.mz-site-header nav{display:flex;gap:20px}.mz-site-header a{color:inherit;text-decoration:none}.mz-site-brand{font-weight:750;font-size:20px}.mz-site-header .mz-site-actions{display:flex;gap:16px;font-size:15px}
.mz-site-header.mz-sticky{position:sticky;top:0;z-index:30;background:var(--background,#FAF6F0)}.mz-site-header.mz-sticky.mz-site-header-dark{background:var(--dark,#20303C)}
.mz-node:has(>.mz-heading).mz-tone-primary,.mz-node:has(>.mz-text).mz-tone-primary{color:var(--primary,#651E2C)}.mz-node:has(>.mz-heading).mz-tone-muted,.mz-node:has(>.mz-text).mz-tone-muted{color:color-mix(in srgb,currentColor 62%,transparent)}.mz-node:has(>.mz-heading).mz-tone-on_dark,.mz-node:has(>.mz-text).mz-tone-on_dark{color:var(--dark-foreground,#F3EEE4)}.mz-background-dark .mz-node.mz-tone-primary,.mz-background-dark-raised .mz-node.mz-tone-primary,.mz-background-dark_raised .mz-node.mz-tone-primary{color:color-mix(in srgb,var(--primary,#651E2C) 40%,var(--dark-foreground,#F3EEE4))}
.mz-site-footer{padding:32px;border-top:1px solid color-mix(in srgb,currentColor 12%,transparent);display:flex;gap:24px;flex-wrap:wrap;justify-content:space-between;font-size:15px;opacity:.8}
@media (max-width:768px){.mz-site-header{flex-wrap:wrap;gap:12px;padding:12px 16px}.mz-site-header nav{order:3;width:100%;justify-content:space-between}}

@media(max-width:768px){.mz-site-header nav{gap:8px}.mz-site-header nav a{font-size:15px}}

.mz-background-primary .mz-button-primary{background:var(--primary-foreground,#fff);color:var(--primary,#007DA6)}
/* Responsive collapse: the visitor route renders the desktop settings once, so
   narrow-viewport stacking and gutter tightening live in real media queries
   instead of device-rendered classes. Mirrors the editor's own mobile intent
   (toPageTree sets stack on multi-column blocks for mobile). */
@media(max-width:1024px){.mz-columns-4,.mz-columns-5,.mz-columns-6,.mz-columns-7,.mz-columns-8,.mz-columns-9,.mz-columns-10,.mz-columns-11,.mz-columns-12{grid-template-columns:repeat(2,minmax(0,1fr))}}

"""
# Card surface (docs/builder/card-block.md). Border, background, corner radius and padding
# are drawn on the element inside the wrapper, so a card that is one link has the whole
# surface clickable. Every value is a theme token or a registry enum token; the border
# tokens are the ones PAGE_BORDER declares and nothing else is expressible.
_BASE_CSS += """
.mz-card{display:flex;flex-direction:column;min-width:0;padding:32px;border:1px solid transparent;border-radius:var(--radius,16px)}
:where(.mz-card){color:inherit}
a.mz-card{text-decoration:none}
a.mz-card:focus-visible{outline:2px solid var(--primary,#651E2C);outline-offset:2px}
.mz-border-none{border:0}
.mz-border-hairline{border:1px solid color-mix(in srgb,currentColor 16%,transparent)}
.mz-border-strong{border:1px solid color-mix(in srgb,currentColor 45%,transparent)}
.mz-border-brand{border:1px solid var(--primary,#651E2C)}
/* Equal height across a row: the grid stretches the cell, the cell hands its height to the
   column inside it, and the column hands it on to the card. The grid item is the column's own
   wrapper (the .mz-node that carries the column's padding), not the .mz-column element, so the
   wrapper has to stretch too: flex rather than height:100%, which would not resolve inside the
   wrapper's padding. Only columns that actually hold a card change. */
.mz-node:has(>.mz-column > .mz-node > .mz-card){display:flex;flex-direction:column}
.mz-node:has(>.mz-column > .mz-node > .mz-card)>.mz-column{flex:1 0 auto;min-height:0}
.mz-column:has(>.mz-node>.mz-card){display:flex;flex-direction:column}
.mz-column>.mz-node:has(>.mz-card){display:flex;flex-direction:column;flex:1 0 auto;min-height:0}
.mz-column>.mz-node:has(>.mz-card)>.mz-card{flex:1 0 auto}
"""
_BASE_CSS += """
/* One seam between two padded bands (docs/builder/responsive-publish.md). Padding is the only
   thing that separates one row from the next, so two padded rows used to sit 64px apart when
   each column carried 32px. A row that follows another row gives up the top padding of its
   columns, so the seam is one padding instead of two. A column that paints its own background
   keeps its full box, and a card is untouched: its padding lives on the surface inside the
   wrapper. */
.mz-section>.mz-node+.mz-node>.mz-columns>.mz-node[class*="mz-padding-"]:not([class*="mz-background-"]),
.mz-canvas>.mz-node+.mz-node>.mz-columns>.mz-node[class*="mz-padding-"]:not([class*="mz-background-"]){padding-top:0}
"""
_BASE_CSS += """
.mz-node{--mz-duration:.6s;--mz-delay:0s}.mz-animation-fade{animation:mz-fade var(--mz-duration,.6s) ease-out var(--mz-delay,0s) both}.mz-animation-rise{animation:mz-rise var(--mz-duration,.6s) ease-out var(--mz-delay,0s) both}.mz-animation-slide{animation:mz-slide var(--mz-duration,.6s) ease-out var(--mz-delay,0s) both}.mz-animation-zoom{animation:mz-zoom var(--mz-duration,.6s) ease-out var(--mz-delay,0s) both}.mz-animation-speed-quick{--mz-duration:.3s}.mz-animation-speed-normal{--mz-duration:.6s}.mz-animation-speed-slow{--mz-duration:1s}.mz-animation-delay-none{--mz-delay:0s}.mz-animation-delay-short{--mz-delay:.15s}.mz-animation-delay-long{--mz-delay:.35s}@keyframes mz-fade{from{opacity:0}to{opacity:1}}@keyframes mz-rise{from{opacity:0;transform:translateY(24px)}to{opacity:1;transform:none}}@keyframes mz-slide{from{opacity:0;transform:translateX(-24px)}to{opacity:1;transform:none}}@keyframes mz-zoom{from{opacity:0;transform:scale(.94)}to{opacity:1;transform:none}}@media(prefers-reduced-motion:reduce){.mz-animation-fade,.mz-animation-rise,.mz-animation-slide,.mz-animation-zoom{animation:none!important;opacity:1;transform:none}}
"""
_BASE_CSS += (".mz-node.mz-rounded.mz-shadow-s{box-shadow:0 1px 3px rgb(0 0 0/.12),0 1px 2px rgb(0 0 0/.08)}"
              ".mz-node.mz-rounded.mz-shadow-m{box-shadow:0 6px 16px rgb(0 0 0/.12),0 2px 6px rgb(0 0 0/.08)}"
              ".mz-node.mz-rounded.mz-shadow-l{box-shadow:0 18px 44px rgb(0 0 0/.18),0 6px 14px rgb(0 0 0/.10)}"
              ".mz-node.mz-rounded.mz-shadow-s>:first-child,.mz-node.mz-rounded.mz-shadow-m>:first-child,"
              ".mz-node.mz-rounded.mz-shadow-l>:first-child{box-shadow:none}")
_BASE_CSS += ".mz-site-footer.mz-site-footer-dark{background:var(--dark,#20303C);color:var(--dark-foreground,#F3EEE4);border-top-color:color-mix(in srgb,var(--dark-foreground,#F3EEE4) 14%,transparent)}.mz-site-footer-dark a{color:inherit}"
_BASE_CSS += ".mz-header-centered{flex-direction:column;text-align:center}.mz-footer-stacked{flex-direction:column;align-items:center;text-align:center}"
_BASE_CSS += ".mz-header-rich{display:block;padding:0;position:relative}.mz-header-rich .mz-header-main{display:flex;align-items:center;gap:14px;padding:12px 40px;flex-wrap:wrap}.mz-header-search{flex:1;min-width:200px;max-width:672px;min-height:52px;margin-inline:auto;display:flex;align-items:center;gap:8px;padding:4px;padding-inline-start:16px;border-radius:999px;background:#fff;color:#00171f}.mz-header-search input{flex:1;min-width:0;border:0;background:none;font:inherit;font-size:15px;color:#00171f;outline:none}.mz-header-search input::placeholder{color:#475a64}.mz-header-search button{flex:none;width:36px;height:36px;border:0;border-radius:999px;display:grid;place-items:center;cursor:pointer;background:none;color:#475a64}.mz-header-search button:hover{background:color-mix(in srgb,#00171f 8%,transparent)}.mz-header-search button svg{width:18px;height:18px}.mz-header-icons{display:flex;align-items:center;gap:2px}.mz-header-icon{width:40px;height:40px;display:grid;place-items:center;border-radius:50%;color:inherit}.mz-header-icon:hover{background:color-mix(in srgb,currentColor 10%,transparent)}.mz-header-icon svg{width:20px;height:20px}.mz-header-menu{display:none}.mz-header-bar{display:flex;align-items:center;gap:10px;padding:6px 40px;min-height:49px;border-top:1px solid color-mix(in srgb,currentColor 10%,transparent)}.mz-header-bar nav{display:flex;align-items:center;gap:2px;flex:1;min-width:0;overflow-x:auto;scrollbar-width:none}.mz-header-bar nav a{white-space:nowrap;font-size:15px;min-height:36px;display:inline-flex;align-items:center;padding:0 12px;border-radius:999px;color:color-mix(in srgb,currentColor 82%,transparent)}.mz-header-bar nav a:hover{background:color-mix(in srgb,currentColor 10%,transparent);color:inherit}.mz-header-bar nav a:first-child{background:color-mix(in srgb,currentColor 10%,transparent);color:inherit;font-weight:600}.mz-header-cta{white-space:nowrap;background:var(--primary,#651E2C);color:var(--primary-foreground,#FAF6F0);padding:8px 16px;border-radius:999px;font-size:14px;font-weight:600;text-decoration:none}.mz-site-header a.mz-header-cta{color:var(--primary-foreground,#FAF6F0)}@media(max-width:768px){.mz-header-rich .mz-header-main{padding:8px 14px;gap:8px}.mz-header-rich .mz-site-brand{font-size:18px}.mz-header-search{order:9;flex-basis:100%;max-width:none}.mz-header-bar{display:none}.mz-header-main>nav,.mz-header-main>.mz-site-actions,.mz-site-header>nav,.mz-site-header>.mz-site-actions{display:none}.mz-site-header{position:relative}.mz-header-menu{display:block;margin-inline-start:auto}.mz-header-menu summary{list-style:none;width:40px;height:40px;display:grid;place-items:center;border-radius:50%;cursor:pointer}.mz-header-menu summary::-webkit-details-marker{display:none}.mz-header-menu summary svg{width:22px;height:22px}.mz-header-menu summary .mz-menu-close{display:none}.mz-header-menu[open] summary .mz-menu-close{display:block}.mz-header-menu[open] summary .mz-menu-open{display:none}.mz-header-menu nav{position:absolute;inset-inline:0;top:100%;z-index:20;display:flex;flex-direction:column;gap:2px;padding:8px 14px 14px;background:var(--background,#FAF6F0);color:var(--foreground,#262321);border-top:1px solid color-mix(in srgb,currentColor 12%,transparent)}.mz-site-header-dark .mz-header-menu nav{background:var(--dark,#20303C);color:var(--dark-foreground,#F3EEE4)}.mz-header-menu nav a{padding:10px 12px;border-radius:8px;text-decoration:none;color:inherit}.mz-header-menu nav a:hover{background:color-mix(in srgb,currentColor 8%,transparent)}.mz-header-menu nav .mz-header-cta{margin-top:8px;text-align:center}}"
_BASE_CSS += ".mz-header-band .mz-header-main>nav,.mz-header-band .mz-header-main>.mz-site-actions{display:none}.mz-header-band .mz-header-search{flex:1 1 auto;max-width:672px;margin-inline:0}.mz-header-band .mz-header-bar{gap:16px}.mz-header-band .mz-header-bar nav{flex:1;min-width:0}.mz-header-band .mz-header-bar nav a:first-child{background:none;font-weight:500;color:color-mix(in srgb,currentColor 82%,transparent)}.mz-header-band .mz-header-bar nav a:first-child:hover{color:inherit}.mz-header-band .mz-header-cta{margin-inline-start:auto;flex:none}"
_BASE_CSS += ".mz-header-icon{position:relative}.mz-header-icon-count{position:absolute;top:1px;inset-inline-end:1px;min-width:18px;height:18px;padding:0 5px;border-radius:999px;display:grid;place-items:center;font-size:11px;font-weight:700;line-height:1;font-variant-numeric:tabular-nums;background:var(--primary,#651E2C);color:var(--primary-foreground,#FAF6F0)}"
_BASE_CSS += ".mz-search-outline .mz-header-search{background:transparent;border:1px solid color-mix(in srgb,currentColor 35%,transparent);color:inherit}.mz-search-outline .mz-header-search input{color:inherit}.mz-search-outline .mz-header-search input::placeholder{color:color-mix(in srgb,currentColor 55%,transparent)}.mz-bar-plain .mz-header-bar{border-top:0}.mz-bar-plain .mz-header-bar nav a{border-radius:6px;min-height:32px}.mz-bar-plain .mz-header-bar nav a:first-child{background:none;font-weight:500;color:color-mix(in srgb,currentColor 82%,transparent)}.mz-bar-plain .mz-header-bar nav a:first-child:hover{color:inherit}.mz-density-compact .mz-header-main{padding:6px 32px;gap:10px}.mz-density-compact .mz-header-search{max-width:560px}.mz-density-compact .mz-header-search button{width:30px;height:30px}.mz-density-compact .mz-header-icon{width:34px;height:34px}.mz-density-compact .mz-header-bar{padding:4px 32px;min-height:40px}.mz-density-compact .mz-header-bar nav a{min-height:30px;font-size:14px}@media(max-width:768px){.mz-density-compact .mz-header-main{padding:4px 14px}}"
_BASE_CSS += ".mz-row-start .mz-header-main{justify-content:flex-start}.mz-row-center .mz-header-main{justify-content:center}.mz-row-end .mz-header-main{justify-content:flex-end}.mz-row-between .mz-header-main{justify-content:space-between}.mz-row-around .mz-header-main{justify-content:space-around}.mz-row-evenly .mz-header-main{justify-content:space-evenly}.mz-row-start .mz-header-search,.mz-row-center .mz-header-search,.mz-row-end .mz-header-search,.mz-row-between .mz-header-search,.mz-row-around .mz-header-search,.mz-row-evenly .mz-header-search{flex:none;min-width:0;width:min(640px,100%);margin-inline:0}.mz-gap-tight .mz-header-main{gap:8px}.mz-gap-wide .mz-header-main{gap:24px}.mz-gap-custom .mz-header-main{gap:var(--row-gap,14px)}"
_BASE_CSS += ".mz-reorder .mz-site-logo,.mz-reorder .mz-site-brand{order:var(--ord-brand,1)}.mz-reorder .mz-header-search{order:var(--ord-search,2)}.mz-reorder .mz-header-icons{order:var(--ord-icons,3)}.mz-reorder .mz-header-main>nav,.mz-reorder .mz-header-main>.mz-site-actions{order:2}.mz-reorder .mz-header-menu{order:9}"
_BASE_CSS += ".mz-header-menu nav .mz-menu-bar{display:contents}@media(min-width:769px) and (max-width:1024px){.mz-t-density-compact .mz-header-main{padding:6px 32px;gap:10px}.mz-t-density-compact .mz-header-search{max-width:560px}.mz-t-density-compact .mz-header-search button{width:30px;height:30px}.mz-t-density-compact .mz-header-icon{width:34px;height:34px}.mz-t-density-compact .mz-header-bar{padding:4px 32px;min-height:40px}.mz-t-density-compact .mz-header-bar nav a{min-height:30px;font-size:14px}.mz-t-hide-search .mz-header-search{display:none}.mz-t-hide-bar .mz-header-bar{display:none}}"
_BASE_CSS += ".mz-header-locale{display:flex;align-items:center;gap:4px}.mz-locale-switch{display:inline-flex;align-items:center;min-height:32px;padding:0 10px;border-radius:999px;font-size:13px;font-weight:650;color:inherit;text-decoration:none;border:1px solid rgba(127,127,127,.45)}"
_BASE_CSS += "@media(max-width:768px){.mz-columns-2,.mz-columns-3,.mz-columns-4,.mz-columns-5,.mz-columns-6,.mz-columns-7,.mz-columns-8,.mz-columns-9,.mz-columns-10,.mz-columns-11,.mz-columns-12{grid-template-columns:1fr}.mz-columns.mz-cols-custom{grid-template-columns:var(--mz-tracks-m,1fr)}.mz-columns.mz-cols-custom-m{grid-template-columns:var(--mz-tracks-m)}.mz-node.mz-minh-custom>:first-child{min-height:var(--mz-minh-m,var(--mz-minh))}.mz-columns{gap:16px}.mz-section{padding:24px 16px}.mz-width-half,.mz-width-third,.mz-width-two_thirds,.mz-width-three_fifths{width:100%}.mz-node.mz-width-custom{width:var(--mz-width-m,100%)}.mz-reorder .mz-header-search{order:9;flex-basis:100%}.mz-m-density-compact .mz-header-main{padding:4px 14px;gap:8px}.mz-m-hide-search .mz-header-search{display:none}.mz-m-hide-bar .mz-header-menu nav .mz-menu-bar{display:none}}"
_BASE_CSS += (".mz-cart{display:flex;flex-direction:column;gap:12px;max-width:640px;margin:0 0 24px}"
              ".mz-cart-title{font-size:clamp(21px,2.2vw,27px);font-weight:750;margin:0}"
              ".mz-cart-line{display:flex;flex-wrap:wrap;align-items:center;gap:10px;padding:12px 0;border-bottom:1px solid color-mix(in srgb,var(--foreground,#262321) 14%,transparent)}"
              ".mz-cart-name{flex:1 1 200px;font-weight:600}"
              ".mz-cart-unit{color:color-mix(in srgb,var(--foreground,#262321) 65%,transparent);font-size:14px}"
              ".mz-cart-qtysample{min-width:2em;text-align:center}"
              ".mz-cart-qtyform{display:flex;align-items:center;gap:8px}"
              ".mz-cart-qtylabel{font-size:14px;display:flex;align-items:center;gap:6px}"
              ".mz-cart-qty{width:64px;padding:6px 8px;border:1px solid color-mix(in srgb,var(--foreground,#262321) 22%,transparent);border-radius:var(--radius,8px);background:var(--card,#fff);color:inherit;font:inherit}"
              ".mz-cart-total{font-weight:650;min-width:90px;text-align:end}"
              ".mz-cart-totalrow{display:flex;justify-content:space-between;font-size:18px;font-weight:750;padding-top:12px}"
              ".mz-cart-empty,.mz-cart-note{color:color-mix(in srgb,var(--foreground,#262321) 65%,transparent)}"
              ".mz-cart-update,.mz-cart-removebtn{border:0;cursor:pointer;font:inherit;padding:6px 12px}"
              ".mz-cart-removebtn{background:transparent;color:color-mix(in srgb,var(--foreground,#262321) 65%,transparent)}"
              ".mz-cart-inert .mz-cart-qtysample{opacity:.7}")
_BASE_CSS += ".mz-form{display:flex;flex-direction:column;gap:14px;max-width:520px;margin:0 0 24px}.mz-form-center{margin-inline:auto;text-align:center}.mz-form-center .mz-form-field{text-align:start}.mz-form-title{font-size:clamp(21px,2.2vw,27px);font-weight:750;margin:0}.mz-form-field{display:flex;flex-direction:column;gap:6px}.mz-form-label{font-size:14px;font-weight:600}.mz-form-input{width:100%;padding:10px 12px;border:1px solid color-mix(in srgb,var(--foreground,#262321) 22%,transparent);border-radius:var(--radius,8px);background:var(--card,#fff);color:inherit;font:inherit;font-size:15px}select.mz-form-input{min-height:46px;padding-block:0}textarea.mz-form-input{resize:vertical}.mz-form-hp{display:none}.mz-form-inline{max-width:none;flex-direction:row;flex-wrap:wrap;align-items:flex-end}.mz-form-inline .mz-form-title,.mz-form-inline .mz-form-success{flex:1 1 100%}.mz-form-inline .mz-form-field{flex:1 1 220px}.mz-form-inline .mz-form-submit{align-self:auto;margin-bottom:0;padding-block:10px;border:1px solid transparent;font-size:15px}.mz-form-success{padding:10px 14px;border-radius:var(--radius,8px);background:color-mix(in srgb,var(--primary,#651E2C) 12%,transparent);font-size:15px}.mz-form-submit{align-self:flex-start;border:0;cursor:pointer;font:inherit}.mz-form-center .mz-form-submit{align-self:center}.mz-form-inert .mz-form-input{pointer-events:none;opacity:.7}.mz-form-inert .mz-form-submit{opacity:.6;cursor:default}"
_BASE_CSS += ".mz-addcart{display:inline-block;margin:0 0 24px;margin-inline-end:12px}.mz-addcart .mz-button{margin:0}.mz-addcart-inert .mz-addcart-submit{opacity:.6;cursor:default}"
_BASE_CSS += ".mz-checkout{max-width:520px}.mz-checkout-orderno{font-weight:650;margin:10px 0 0}"
_BASE_CSS += (".mz-cart .mz-cart-checkout{align-self:flex-start;margin:8px 0 0}"
              ".mz-cart-inert .mz-cart-checkout{opacity:.6;cursor:default}"
              ".mz-addcart-added{margin:0 0 12px;max-width:520px}"
              ".mz-addcart-viewcart{font-weight:650;color:inherit}")
_BASE_CSS += (".mz-services{display:flex;flex-direction:column;gap:14px;max-width:720px;margin:0 0 24px}"
              ".mz-service{padding:16px 0;border-top:1px solid color-mix(in srgb,var(--foreground,#262321) 14%,transparent)}"
              ".mz-service-name{font-size:18px;font-weight:700;margin:0 0 4px}"
              ".mz-service-desc{margin:0 0 6px;color:color-mix(in srgb,var(--foreground,#262321) 72%,transparent)}"
              ".mz-service-price{margin:0;font-weight:650}"
              ".mz-services-empty,.mz-services-note{color:color-mix(in srgb,var(--foreground,#262321) 65%,transparent)}"
              ".mz-services-inert .mz-service-price{opacity:.7}")
_BASE_CSS += ".mz-track{max-width:520px}.mz-track-device{font-weight:650;margin:0 0 6px}.mz-track-code{font-weight:500;color:color-mix(in srgb,var(--foreground,#262321) 72%,transparent);white-space:nowrap}.mz-track-step{margin:0 0 6px}.mz-track-note,.mz-track-updated{margin:0 0 6px;opacity:.8}"
_BASE_CSS += ".mz-site-logo{height:32px;width:auto}.mz-site-footer a{color:inherit;text-decoration:none}.mz-footer-groups{display:flex;gap:32px;flex-wrap:wrap}.mz-footer-group{display:flex;flex-direction:column;gap:10px}.mz-footer-group-title{font-weight:650}.mz-footer-socials{display:flex;gap:14px;align-items:center}.mz-footer-social{display:inline-flex;align-items:center;min-height:44px}.mz-footer-social svg{width:20px;height:20px}"
for _token, _size in _SPACER_PX.items():
    _BASE_CSS += (f".mz-padding-{_token}{{padding:{_size}px}}.mz-gap-{_token}{{gap:{_size}px}}"
                  f".mz-height-{_token} .mz-spacer{{height:{_size}px}}"
                  f".mz-section.mz-gap-{_token}{{display:flex;flex-direction:column;gap:{_size}px}}")


def render_page(tree: dict, lang: str = "ar", device: str = "desktop", validate: bool = True,
                link_base: str | None = None, form_action_base: str | None = None,
                form_sent: str | None = None, cart: dict | None = None,
                cart_add_base: str | None = None, checkout: dict | None = None,
                track: dict | None = None, account: dict | None = None,
                services: dict | None = None, link_lang: str | None = None,
                form_error: str | None = None) -> str:
    """The page body: every visible block of the published tree, in order.
    `form_action_base`: per-page submission URL prefix (e.g. "/forms/studio/about");
    when set, form blocks render as live POST forms to <base>/<node_id>. `form_sent`:
    the node id of a form whose submission was just accepted, so it shows its
    success message. `cart`: the visitor route's server-priced cart data
    ({"lines": [...], "total": str, "set_base": str}); when set, cart blocks render
    the live cart with working update/remove forms, otherwise an inert sample.
    `cart_add_base`: per-page cart-add URL (e.g. "/cart/studio/shop/add");
    when set, add_to_cart blocks render as live POST forms, otherwise inert.
    `checkout`: {"post_base": "/cart/<slug>/<page>/checkout", "ordered": order
    number after a successful checkout} for the checkout block; absent (previews,
    exports) it renders inert.
    `track`: {"post_base": "/track/<slug>/<page>", "result": public view of a spent lookup
    token or None, "not_found": bool} for the maintenance_track block; absent (previews,
    exports) it renders an inert form.
    `form_error`: the node id of a form block whose post was sent back (?form_error=), so it
    shows what to fix instead of its hint."""
    if validate and page_problems(tree):
        raise ValueError("render_page() takes a tree that passed page_problems()")
    def unresolved(node):
        return isinstance(node, dict) and ("bindings" in node or "repeat" in node or "card" in node or any(unresolved(c) for c in node.get("children", []) or []))
    if unresolved(tree):
        raise ValueError("Dynamic content requires authorized provider resolution before rendering.")
    token = _FORM_ERROR.set(form_error if isinstance(form_error, str) and PAGE_NODE_ID.fullmatch(form_error) else None)
    try:
        return _render_node(tree, lang, device, link_base, form_action_base, form_sent, cart, cart_add_base,
                            checkout, track, account, services, link_lang)
    finally:
        _FORM_ERROR.reset(token)


def _with_lang(href: str, link_lang: str | None) -> str:
    """The site serves its default language at the bare address and any other one only at
    ?lang=<code>, so a link that leaves the code out drops the visitor back into the default
    language. `link_lang` is set only when the page is served in a non-default language;
    a link that already names a language keeps the one it names."""
    if not link_lang or not PAGE_LANGUAGE.fullmatch(link_lang):
        return href
    path, hash_mark, fragment = href.partition("#")
    _, question, query = path.partition("?")
    if question and any(part.split("=", 1)[0] == "lang" for part in query.split("&")):
        return href
    path += ("&" if question and query else "" if question else "?") + "lang=" + link_lang
    return path + hash_mark + fragment


# «تسوّق بالفئة»: the button's link covers its whole card. On a phone the cards are two in a row and the button is
# only that link, drawn over the card, so its focus ring goes around it.
CATEGORY_ROW_CSS = (".mz-cat-row .mz-column{position:relative;height:100%;display:flex;flex-direction:column}"
                    ".mz-cat-row .mz-node:has(>.mz-button){display:block;margin-top:auto}.mz-cat-row .mz-button::after{content:\"\";position:absolute;inset:0}"
                    "@media (max-width:768px){.mz-node>.mz-columns.mz-cat-row{grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:12px!important}"
                    ".mz-cat-row>.mz-node{min-width:0;padding:0!important}"
                    ".mz-cat-row .mz-column{gap:0;overflow:hidden;border:1px solid var(--sf-line,var(--border,#E4E4E7));border-radius:var(--sf-radius,var(--radius,8px))}"
                    ".mz-cat-row .mz-cat-photo{margin:0;border-radius:0}"
                    ".mz-cat-row .mz-heading{margin:0;padding:12px;font-size:16px;line-height:1.45}"
                    ".mz-cat-row .mz-button{position:absolute;inset:0;width:auto;min-height:0;margin:0;padding:0;border:0;background:none;color:transparent}"
                    ".mz-cat-row .mz-button:focus-visible{outline:3px solid var(--primary,#651E2C);outline-offset:-3px}}")
# The plate is the product card's (assets/shop.css): a photo is never cropped, and a card without one keeps its place.
CATEGORY_PHOTO_CSS = (".mz-cat-photo{position:relative;display:grid;place-items:center;aspect-ratio:4/3;width:100%;max-height:260px;"
                      "margin-bottom:16px;border-radius:var(--radius,8px);background:#F4F4F3;color:#7A7A76;overflow:hidden}"
                      ".mz-cat-photo img{position:absolute;inset:5%;width:90%;height:90%;object-fit:contain;"
                      "mix-blend-mode:multiply}.mz-cat-photo .mz-icon{width:40px;height:40px;opacity:.55}")


def _category_photo_html(node: dict) -> str:
    """The photo over the name on a card of «تسوّق بالفئة»; the card's button is the link."""
    found = (_PAGE_CTX.get() or {}).get("category_photos") or {}
    if node.get("id") not in found:
        return ""
    from app.platform.site import shop_render
    return f'<div class="mz-cat-photo">{shop_render.category_plate(found[node["id"]], shop_render.CARD_PHOTO_SIZES)}</div>'


def _site_link(href: str, link_base: str | None, link_lang: str | None = None) -> str:
    """Every internal link the renderer emits goes through here. Root-relative links
    (\"/about\") only resolve when the page is served under a mounted site base (e.g.
    \"/site/studio\"), and they carry the visitor's language when it is not the site's
    default. Anchors, protocol-relative, absolute, mailto and tel URLs are returned
    unchanged."""
    if not href.startswith("/") or href.startswith("//"):
        return href
    by_id = _CATEGORY_BY_ID.match(href)
    if by_id and _CATEGORY_SEGMENTS.get().get(by_id[1]):
        href = f"/category/{_CATEGORY_SEGMENTS.get()[by_id[1]]}{href[by_id.end():]}"
    if link_base:
        # On a shop's own host the base is a language's prefix, and its home page is /en, not /en/.
        home = href == "/" and link_base[1:] in LANGUAGES
        href = link_base.rstrip("/") + ("" if home else href)
    return _with_lang(href, link_lang)


def _chrome_label(value, lang: str, plain: str = "") -> str:
    """A chrome label is a plain string or a per-language object {ar, en}. The active
    language wins, then the plain label every saved theme already carries, then the other
    language, then nothing: the row is dropped, never printed empty. The plain label sits
    before the other language on purpose, so adding an Arabic label to a site whose plain
    labels are English never turns its English pages Arabic."""
    text = ""
    if isinstance(value, str):
        text = value.strip()
    elif isinstance(value, dict):
        active = value.get(lang)
        if isinstance(active, str):
            text = active.strip()
    if text:
        return spoken(text)
    fallback = plain.strip() if isinstance(plain, str) else ""
    if fallback:
        return spoken(fallback)
    if isinstance(value, dict):
        other = value.get("en" if lang == "ar" else "ar")
        if isinstance(other, str) and other.strip():
            return spoken(other.strip())
    return ""


def site_brand(theme, lang: str) -> str:
    """The shop's name on its site, in the page's language when the owner wrote one, else the one name."""
    header = theme.get("header") if isinstance(theme, dict) else None
    if not isinstance(header, dict):
        return ""
    plain = header.get("brand")
    return _chrome_label(header.get("brand_labels"), lang, plain if isinstance(plain, str) else "")


def _link_label(entry, lang: str) -> str:
    """Per-language labels first, then the plain label every saved theme already carries."""
    plain = entry.get("label")
    return _chrome_label(entry.get("labels"), lang, plain if isinstance(plain, str) else "")


def _off_the_site(href: str) -> bool:
    by_id = _CATEGORY_BY_ID.match(href)
    return bool(by_id) and _CATEGORY_SEGMENTS.get().get(by_id[1], "") is None


def _theme_links(entries, limit: int = 8, link_base: str | None = None, lang: str = "ar",
                 link_lang: str | None = None) -> list:
    links = []
    for entry in (entries or [])[:limit]:
        if not isinstance(entry, dict):
            continue
        href = _safe_href(entry.get("href"))
        label = _link_label(entry, lang)
        if href is None or not label or _off_the_site(href):
            continue
        links.append((_site_link(href, link_base, link_lang), label[:40]))
    return links



_TEXT_LIST_TAGS = {"bullet_list": "ul", "number_list": "ol"}

# A marker the author typed into the text before switching the block to a list.
_LIST_MARKER = re.compile(r"^\s*(?:[-*\u2022\u00b7]|\d{1,3}[.)])\s+")


def _text_list_html(html, tag: str) -> str:
    """A list variant turns the block's own lines into real list markup, so a published page
    carries ul/li (or ol/li) and the browser draws the markers. Existing list markup is kept
    as it is; otherwise each top-level paragraph becomes one list item."""
    markup = sanitize_html(html)
    if "<ul" in markup or "<ol" in markup:
        return markup
    items = [m.strip() for m in re.findall(r"<p[^>]*>(.*?)</p>", markup, flags=re.S) if m.strip()]
    if not items:
        # Lines typed into the block before it became a list: one line per item,
        # with the marker the author typed ("- ", "• ", "1. ", "1) ") removed so
        # the list does not carry its own bullets as text.
        plain = re.sub(r"<[^>]+>", "", markup)
        raw = [line.strip() for line in plain.splitlines() if line.strip()]
        items = [_LIST_MARKER.sub("", line).strip() for line in raw]
        items = [item for item in items if item]
    if not items:
        return ""
    return f"<{tag}>" + "".join(f"<li>{item}</li>" for item in items) + f"</{tag}>"



_LOCALE_LABELS = {"ar": "العربية", "en": "English"}

_HEADER_ICONS = {
    "whatsapp": '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>',
    "cart": '<circle cx="8" cy="21" r="1"/><circle cx="19" cy="21" r="1"/><path d="M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2 1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43H5.12"/>',
    "heart": '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>',
    "user": '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    "phone": '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>',
    "globe": '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
}


def _header_icon(name: str) -> str:
    path = _HEADER_ICONS.get(name, _HEADER_ICONS["globe"])
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{path}</svg>')


# Footer social row: bounded brand glyphs, inline SVG only (no icon font, no
# network fetch), same stroke style as the header icon row. Mirrored
# element-for-element in the editor preview (treerender.tsx SOCIAL_ICON_MARKUP).
_SOCIAL_ICONS = {
    "whatsapp": _HEADER_ICONS["whatsapp"],
    "facebook": '<path d="M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3z"/>',
    "instagram": '<rect x="2" y="2" width="20" height="20" rx="5" ry="5"/><path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z"/><line x1="17.5" y1="6.5" x2="17.51" y2="6.5"/>',
    "x": '<path d="M23 3a10.9 10.9 0 0 1-3.14 1.53 4.48 4.48 0 0 0-7.86 3v1A10.66 10.66 0 0 1 3 4s-4 9 5 13a11.64 11.64 0 0 1-7 2c9 5 20 0 20-11.5a4.5 4.5 0 0 0-.08-.83A7.72 7.72 0 0 0 23 3z"/>',
    "youtube": '<path d="M22.54 6.42a2.78 2.78 0 0 0-1.94-2C18.88 4 12 4 12 4s-6.88 0-8.6.46a2.78 2.78 0 0 0-1.94 2A29 29 0 0 0 1 11.75a29 29 0 0 0 .46 5.33A2.78 2.78 0 0 0 3.4 19c1.72.46 8.6.46 8.6.46s6.88 0 8.6-.46a2.78 2.78 0 0 0 1.94-2 29 29 0 0 0 .46-5.25 29 29 0 0 0-.46-5.33z"/><polygon points="9.75 15.02 15.5 11.75 9.75 8.48 9.75 15.02"/>',
    "linkedin": '<path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-2-2 2 2 0 0 0-2 2v7h-4V8h4z"/><rect x="2" y="9" width="4" height="12"/><circle cx="4" cy="4" r="2"/>',
}


def _social_icon(name: str) -> str:
    path = _SOCIAL_ICONS.get(name)
    if path is None:
        return ""
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{path}</svg>')

# A phone number written in a line of text: a + or a leading 0 (an international or a local
# number), then digits with spaces, dashes or brackets between them, at least seven digits.
# Prices, years, counts and the tail of a longer code (ORD-202612-4919) never match.
_PHONE = re.compile(r"(?<![\w+\-./])(?:\+\(?\d|\(?0)[\d\s()\-]{5,}\d(?!\w)(?![.,]\d)")


def _isolate_phones(text: str) -> str:
    """Phone numbers in escaped plain text, each wrapped in a left-to-right isolate. In an
    Arabic line the bidi algorithm moves a leading + behind the digits («201067790350+»)
    and can reorder the groups of a spaced number; <bdi dir="ltr"> keeps it as written."""
    def wrap(match: re.Match) -> str:
        number = match.group(0)
        if sum(ch.isdigit() for ch in number) < 7:
            return number
        return f'<bdi dir="ltr">{number}</bdi>'
    return _PHONE.sub(wrap, text)


def _isolate_phones_html(markup: str) -> str:
    """_isolate_phones on the text between the tags of sanitized markup, never inside a tag."""
    return "".join(part if part.startswith("<") else _isolate_phones(part)
                   for part in re.split(r"(<[^>]*>)", markup))


def _logo_sizes(facts, storefront: bool) -> str:
    """The logo's drawn width: as wide as its proportions make it at the height the styles give it
    (storefront.css: 36px, 28px on a phone; without the storefront 32px)."""
    if not facts or not facts.get("height"):
        return "36px"
    ratio = facts["width"] / facts["height"]
    if not storefront:
        return f"{round(32 * ratio)}px"
    return f"(max-width:768px) {round(28 * ratio)}px, {round(36 * ratio)}px"


def _theme_chrome(theme: dict | None, link_base: str | None = None, locale: dict | None = None, lang: str = "ar",
                  brand_href: str | None = None, icon_counts: dict | None = None,
                  link_lang: str | None = None, storefront: bool = False,
                  page_path: str | None = None, categories: list | None = None,
                  photos: dict | None = None) -> tuple[str, str]:
    """Constrained v0 site chrome: escaped brand, allow-listed links; no markup from the theme.
    `link_lang`: the visitor's language when it is not the site default; every internal
    link, the brand link included, carries it (see _site_link).
    `storefront` (ADR-020 D3/D5): the storefront shape. The bar row carries the categories,
    then the site links after a divider; the language switch also goes into the phone menu;
    the footer is laid out as facts, columns and links. `page_path` marks the current link.
    `categories`: the shop's product categories ({label, labels?, href}) for the storefront bar and
    the footer's shop column, used when the header names no bar links of its own."""
    if not isinstance(theme, dict):
        return "", ""
    header = theme.get("header")
    head_html = ""
    if isinstance(header, dict):
        brand = site_brand(theme, lang)
        order_list = header.get("element_order")
        order_map = {}
        if isinstance(order_list, list) and order_list:
            for i, token in enumerate(order_list):
                order_map[token] = i + 1
            for token in ("brand", "search", "icons"):
                if token not in order_map:
                    order_map[token] = len(order_map) + 1
        brand_style = f' style="--ord-brand:{order_map["brand"]}"' if order_map else ""
        search_style_attr = f' style="--ord-search:{order_map["search"]}"' if order_map else ""
        icons_style = f' style="--ord-icons:{order_map["icons"]}"' if order_map else ""
        logo = _safe_src(header.get("logo"))
        # A logo and a brand name used to print together, so a site whose logo is a
        # wordmark read its own name twice. The name still exists and still feeds the
        # logo's alt text; it renders as visible text only when there is no logo, or
        # when the author asks for both.
        show_brand = header.get("show_brand_with_logo") is True
        brand_html = (f'<span class="mz-site-brand"{brand_style}>{_esc(str(brand)[:80])}</span>'
                      if brand and (not logo or show_brand) else "")
        # An empty alt on the logo left screen readers with an unlabelled image on every
        # page. Site settings may name it; otherwise the site name stands in for it.
        logo_alt = header.get("logo_alt")
        if not isinstance(logo_alt, str) or not logo_alt.strip():
            logo_alt = brand if isinstance(brand, str) else ""
        logo_html = ""
        if logo:
            from app.platform.site.photos import photo_html

            facts = (photos or {}).get(logo)
            logo_html = photo_html(_esc(logo), facts, sizes=_logo_sizes(facts, storefront),
                                   before=f' class="mz-site-logo"{brand_style}', alt=_esc(logo_alt.strip()[:120]))
        if brand_href and (brand_html or logo_html):
            # The brand and the logo are the way back to the site root, so they are one
            # link when the workspace has a home page for that address to serve. With no
            # home page marked the root only answers with the explanatory page, so they
            # stay plain elements instead of linking to a page that says none is set.
            # The anchor carries the reorder variable so the header row keeps its layout,
            # and it adds no styling: .mz-site-header a already inherits the colour and
            # drops the underline.
            brand_html = (f'<a class="mz-site-brand-link"{brand_style} href="{_esc(_site_link(brand_href, None, link_lang))}">'
                          f'{logo_html}{brand_html}</a>')
            logo_html = ""
        links = "".join(f'<a href="{_esc(h)}">{_esc(l)}</a>' for h, l in _theme_links(header.get("links"), link_base=link_base, lang=lang, link_lang=link_lang))
        actions = "".join(f'<a href="{_esc(h)}">{_esc(l)}</a>' for h, l in _theme_links(header.get("actions"), 4, link_base=link_base, lang=lang, link_lang=link_lang))
        nav = f"<nav>{links}</nav>" if links else ""
        act = f'<div class="mz-site-actions">{actions}</div>' if actions else ""
        # The band layout keeps the main row for the brand, the search and the icons and
        # carries the site navigation in the second row next to the CTA. It is only a
        # shape: the links, the actions and the bar links themselves are untouched.
        band_layout = header.get("layout") == "band"
        search_html = ""
        if header.get("search_enabled") is True:
            target = header.get("search_target")
            if isinstance(target, str) and target.startswith("/") and page_url(target, "href"):
                placeholder = _chrome_label(header.get("search_placeholder_labels"), lang,
                                            str(header.get("search_placeholder") or ""))[:80]
                # A GET form replaces the action's query with its own fields, so the
                # language travels as a field here instead of on the action.
                hidden_lang = ""
                if link_lang:
                    hidden_lang = f'<input type="hidden" name="lang" value="{_esc(link_lang)}">'
                search_html = (f'<form class="mz-header-search"{search_style_attr} role="search" action="{_esc(_site_link(target, link_base))}" method="get">'
                               f'<input type="search" name="q" placeholder="{_esc(placeholder)}" aria-label="{_esc(placeholder)}">{hidden_lang}'
                               f'<button type="submit" aria-label="{_esc(placeholder or "Search")}">{_header_icon("search")}</button></form>')
        icons_html = ""
        icons = _storefront_icons(theme) if storefront else header.get("icons")
        if isinstance(icons, list):
            parts = []
            for entry in icons[:6]:
                if not isinstance(entry, dict):
                    continue
                href = _safe_href(entry.get("href"))
                # A label may be a plain string, which every saved theme carries, or a
                # per-language object; the active language wins and the plain string stays
                # the fallback, the same rule the nav links and the search text follow.
                label = _chrome_label(entry.get("labels"), lang, str(entry.get("label") or "")).strip()[:40]
                name = entry.get("icon")
                if href is None or not label or name not in _HEADER_ICONS:
                    continue
                # The badge is a shape this block can already draw. The count comes from
                # whoever knows it: the storefront will pass the live cart count. An icon
                # without the badge flag never draws one, and a zero count draws nothing.
                badge_html = ""
                if entry.get("badge") is True and isinstance(icon_counts, dict):
                    count = icon_counts.get(str(name))
                    if isinstance(count, int) and count > 0:
                        badge_html = f'<span class="mz-header-icon-count">{count if count < 100 else "99+"}</span>'
                icon_cls = "mz-header-icon mz-header-icon-whatsapp" if storefront and name == "whatsapp" else "mz-header-icon"
                parts.append(f'<a class="{icon_cls}" href="{_esc(_site_link(href, link_base, link_lang))}" aria-label="{_esc(label)}" title="{_esc(label)}">{_header_icon(str(name))}{badge_html}</a>')
            if parts:
                icons_html = f'<div class="mz-header-icons"{icons_style}>{"".join(parts)}</div>'
        locale_html = ""
        if locale and locale.get("switches") and storefront:
            # The storefront keeps the switch in the phone's main row too, as its short form.
            switch_links = "".join(
                f'<a class="mz-locale-switch" href="{_esc(href)}" hreflang="{_esc(code)}" aria-label="{_esc(label)}">'
                f'<span class="mz-locale-long">{_esc(label)}</span>'
                f'<span class="mz-locale-short" aria-hidden="true">{_esc(_LOCALE_SHORT.get(code, code.upper()))}</span></a>'
                for code, label, href in locale["switches"])
            locale_html = f'<div class="mz-header-locale">{switch_links}</div>'
        elif locale and locale.get("switches"):
            switch_links = "".join(
                f'<a class="mz-locale-switch" href="{_esc(href)}" hreflang="{_esc(code)}">{_esc(label)}</a>'
                for code, label, href in locale["switches"])
            locale_html = f'<div class="mz-header-locale">{switch_links}</div>'
        bar_html = ""
        bar_links = "".join(f'<a href="{_esc(h)}">{_esc(l)}</a>' for h, l in _theme_links(header.get("bar_links"), 12, link_base=link_base, lang=lang, link_lang=link_lang))
        if storefront:
            # The storefront row: the categories first, then the site's own links after a
            # divider, the current page marked. The main row keeps the brand, search and icons.
            current = _site_link("/" + page_path.strip("/"), link_base, link_lang) if isinstance(page_path, str) and page_path.strip("/") else None
            def marked(entries, limit):
                return "".join(f'<a href="{_esc(h)}"{" aria-current=\"page\"" if current and h == current else ""}>{_esc(l)}</a>'
                               for h, l in _theme_links(entries, limit, link_base=link_base, lang=lang, link_lang=link_lang))
            # The bar is the shop's categories (the header's own bar links, else the shop's
            # categories); the site's pages live in the menu and the footer.
            cats = marked(_shop_categories(header, categories), 12)
            own = marked(header.get("links"), 8) + marked(header.get("actions"), 4)
            bar_links = cats
            band_layout = True
        elif band_layout:
            # The band shape takes the navigation into the second row, so the main row is
            # left to the brand, the search and the icons and the search can take the width
            # the reference header gives it. The mobile menu is built from the same link
            # strings, so every link still appears behind the hamburger.
            bar_links = links + actions + bar_links
        cta_label = _chrome_label(header.get("bar_cta_labels"), lang, str(header.get("bar_cta_label") or ""))
        cta_href = _safe_href(header.get("bar_cta_href"))
        cta_html = ""
        if isinstance(cta_label, str) and cta_label.strip() and cta_href is not None:
            cta_html = f'<a class="mz-header-cta" href="{_esc(_site_link(cta_href, link_base, link_lang))}">{_esc(cta_label.strip()[:40])}</a>'
        if bar_links or cta_html:
            bar_nav = f"<nav>{bar_links}</nav>" if bar_links else ""
            bar_html = f'<div class="mz-header-bar">{bar_nav}{cta_html}</div>'
            if storefront:
                bar_html = f'<div class="mz-header-bar-wrap">{bar_html}</div>'
        dev_t = header.get("tablet") if isinstance(header.get("tablet"), dict) else {}
        dev_m = header.get("mobile") if isinstance(header.get("mobile"), dict) else {}
        menu_bar_links = f'<span class="mz-menu-bar">{bar_links}</span>' if (bar_links and dev_m.get("hide_bar") is True) else bar_links
        menu_html = ""
        if links or actions or bar_links or cta_html or (storefront and own):
            menu_html = ('<details class="mz-header-menu"><summary aria-label="Menu">'
                         '<svg class="mz-menu-open" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg>'
                         '<svg class="mz-menu-close" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>'
                         f'</summary><nav>{links}{actions}{menu_bar_links}{cta_html}</nav></details>')
        if storefront and menu_html:
            # Every link once: the site's own, then the categories, the language (it leaves the
            # phone's main row) and the CTA. The menu is labelled in the page's language.
            menu_locale = ""
            menu_label = "القائمة" if lang.split("-")[0] == "ar" else "Menu"
            menu_html = menu_html.replace('<summary aria-label="Menu">', f'<summary aria-label="{menu_label}">', 1)
            menu_html = menu_html.replace(f'<nav>{links}{actions}{menu_bar_links}{cta_html}</nav>',
                                          f'<nav>{own}{cats}{menu_locale}{cta_html}</nav>', 1)
        if logo_html or brand_html or nav or act or search_html or icons_html or locale_html or bar_html:
            header_class = "mz-site-header mz-header-centered" if header.get("layout") == "centered" else "mz-site-header"
            if band_layout:
                header_class += " mz-header-band"
            if header.get("surface") == "dark":
                header_class += " mz-site-header-dark"
            if header.get("sticky"):
                header_class += " mz-sticky"
            if header.get("search_style") == "outline":
                header_class += " mz-search-outline"
            if header.get("bar_style") == "plain":
                header_class += " mz-bar-plain"
            if header.get("density") == "compact":
                header_class += " mz-density-compact"
            if header.get("row_align") in ("start", "center", "end", "between", "around", "evenly"):
                header_class += " mz-row-" + header["row_align"]
            if header.get("row_gap") in ("tight", "wide"):
                header_class += " mz-gap-" + header["row_gap"]
            gap_px = header.get("gap_px")
            header_style = ""
            if type(gap_px) is int and 0 <= gap_px <= 64:
                header_class += " mz-gap-custom"
                header_style = f' style="--row-gap:{gap_px}px"'
            if order_map:
                header_class += " mz-reorder"
            for dev, prefix in ((dev_t, "mz-t-"), (dev_m, "mz-m-")):
                if dev.get("density") == "compact":
                    header_class += " " + prefix + "density-compact"
                if dev.get("hide_search") is True:
                    header_class += " " + prefix + "hide-search"
                if dev.get("hide_bar") is True:
                    header_class += " " + prefix + "hide-bar"
            if search_html or icons_html or bar_html:
                header_class += " mz-header-rich"
                main_nav = "" if band_layout else nav
                main_act = "" if band_layout else act
                head_html = f'<header class="{header_class}"{header_style}><div class="mz-header-main">{logo_html}{brand_html}{search_html}{main_nav}{main_act}{icons_html}{locale_html}{menu_html}</div>{bar_html}</header>'
            else:
                head_html = f'<header class="{header_class}"{header_style}>{logo_html}{brand_html}{nav}{act}{locale_html}{menu_html}</header>'
    footer = theme.get("footer")
    if not isinstance(footer, dict) and shop_details.of_theme(theme):
        footer = {}
    foot_html = ""
    if isinstance(footer, dict):
        lines = [t[:120] for t in (_chrome_label(x, lang) for x in (footer.get("lines") or [])[:4]) if t]
        links = "".join(f'<a href="{_esc(h)}">{_esc(l)}</a>' for h, l in _theme_links(footer.get("links"), link_base=link_base, lang=lang, link_lang=link_lang))
        groups_html = ""
        groups = footer.get("groups")
        if isinstance(groups, list):
            for group in groups[:4]:
                if not isinstance(group, dict):
                    continue
                title = _chrome_label(group.get("title_labels"), lang, str(group.get("title") or ""))
                glinks = "".join(f'<a href="{_esc(h)}">{_esc(l)}</a>' for h, l in _theme_links(group.get("links"), 6, link_base=link_base, lang=lang, link_lang=link_lang))
                if isinstance(title, str) and title.strip() and glinks:
                    groups_html += (f'<div class="mz-footer-group"><span class="mz-footer-group-title">'
                                    f'{_esc(title.strip()[:40])}</span>{glinks}</div>')
        if groups_html:
            groups_html = f'<div class="mz-footer-groups">{groups_html}</div>'
        socials_html = ""
        socials = footer.get("socials")
        if isinstance(socials, list):
            sparts = []
            for entry in socials[:6]:
                if not isinstance(entry, dict):
                    continue
                href = _safe_href(entry.get("href"))
                label = entry.get("label")
                name = entry.get("icon")
                if href is None or not isinstance(label, str) or not label.strip() or name not in _SOCIAL_ICONS:
                    continue
                if storefront and href == _whatsapp_href(theme):
                    continue  # «تواصل معنا» beside it has the shop's WhatsApp
                sparts.append(f'<a class="mz-footer-social" href="{_esc(_site_link(href, link_base, link_lang))}" aria-label="{_esc(label.strip()[:40])}" title="{_esc(label.strip()[:40])}">{_social_icon(str(name))}</a>')
            if sparts:
                socials_html = f'<div class="mz-footer-socials">{"".join(sparts)}</div>'
        shop_html = _shop_details_html(theme, lines, lang)
        parts = "".join(f"<span>{_isolate_phones(_esc(x))}</span>" for x in lines) + links + groups_html + socials_html + shop_html
        if storefront and (parts or isinstance(header, dict)):
            return head_html, _storefront_footer(theme, lines, groups_html, socials_html, shop_html, lang=lang,
                                                 link_base=link_base, link_lang=link_lang, categories=categories)
        if parts:
            footer_class = "mz-site-footer mz-footer-stacked" if footer.get("layout") == "stacked" else "mz-site-footer"
            if footer.get("surface") == "dark":
                footer_class += " mz-site-footer-dark"
            foot_html = f'<footer class="{footer_class}">{parts}</footer>'
    return head_html, foot_html


# --- Storefront chrome (ADR-020) ------------------------------------------------------

STOREFRONT_CSS_PATH = __import__("pathlib").Path(__file__).resolve().parent / "assets" / "storefront.css"


def _minify_css(css: str) -> str:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"\s+", " ", css)
    css = re.sub(r"\s*([{};,>])\s*", r"\1", css)
    return css.replace(";}", "}").strip()


STOREFRONT_CSS = _minify_css(STOREFRONT_CSS_PATH.read_text(encoding="utf-8"))
# The shop's blocks and the storefront cart and checkout (ADR-020 P2-D3), only on pages that draw them.
SHOP_CSS = _minify_css((STOREFRONT_CSS_PATH.parent / "shop.css").read_text(encoding="utf-8"))


# Blocks that make a page the visitor's own: what they put in the cart, their order, their account,
# their repair. Such a page says noindex even on a site whose owner asked search engines in
# («يظهر في جوجل», website_api/routers/public_robots.py).
VISITOR_ONLY_TYPES = ("cart", "checkout", "account", "account_addresses", "account_orders", "account_wishlist",
                      "maintenance_track")


def visitor_only_page(tree) -> bool:
    def has(node):
        if not isinstance(node, dict):
            return False
        return node.get("type") in VISITOR_ONLY_TYPES or any(has(k) for k in node.get("children") or [])
    return has(tree)


def uses_shop_css(tree, storefront: bool) -> bool:
    def has(node, types):
        if not isinstance(node, dict):
            return False
        return node.get("type") in types or any(has(k, types) for k in node.get("children") or [] if isinstance(k, dict))
    return has(tree, _SHOP_TYPES + (("cart", "checkout") if storefront else ()))
# The shop's blocks (ADR-020 P2-D3), drawn by shop_render.py from the records render_document gets.
_SHOP_TYPES = ("product_listing", "product_detail", "product_rail", "category_tiles", "shop_hero")
STOREFRONT_BLOCKS = ("page_band", "empty_state") + _SHOP_TYPES
# The phone tab bar's icons (service.STOREFRONT_TAB_ICONS lists the same names).
_TAB_ICONS = {
    "home": '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h5v-6h4v6h5V9.5"/>',
    "grid": '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
    "track": '<rect x="5" y="4.5" width="14" height="16.5" rx="2"/><path d="M9 4.5V3h6v1.5"/><path d="m9 13 2 2 4-4"/>',
    "wrench": '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18v3h3l6.3-6.3a4 4 0 0 0 5.4-5.4l-2.8 2.8-2-2 2.8-2.8z"/>',
    "cart": _HEADER_ICONS["cart"],
    "user": _HEADER_ICONS["user"],
    "whatsapp": _HEADER_ICONS["whatsapp"],
    "phone": _HEADER_ICONS["phone"],
    "search": _HEADER_ICONS["search"],
}
_TRACK_LABEL = {"ar": "تتبع جهازك", "en": "Track device"}  # short, for a fifth of a phone's width
_TABS_LABEL = {"ar": "التنقل السريع", "en": "Quick navigation"}
_TRUST_LABEL = {"ar": "اللي بنلتزم بيه", "en": "What we promise"}
_SKIP_LABEL = {"ar": "روح للمحتوى", "en": "Skip to content"}


_LOCALE_SHORT = {"ar": "ع", "en": "EN"}
_SF_ICON_ORDER = ("whatsapp", "user", "cart")
_SF_ICON_LABELS = {"whatsapp": ("واتساب", "WhatsApp"), "user": ("حسابي", "My account"), "cart": ("السلة", "Cart")}
_SF_FOOTER_TITLES = {"shop": ("الأقسام", "Shop"), "pages": ("الصفحات", "Pages"), "contact": ("تواصل معنا", "Contact us"),
                     "all": ("كل المنتجات", "All products"), "whatsapp": ("واتساب", "WhatsApp")}


def _chrome_entries(theme: dict) -> list:
    """Every link entry the chrome names: the header's links and actions, the footer's links and
    groups' links, and its socials."""
    header = theme.get("header") if isinstance(theme.get("header"), dict) else {}
    footer = theme.get("footer") if isinstance(theme.get("footer"), dict) else {}
    out = []
    for source in (header.get("links"), header.get("actions"), footer.get("links"), footer.get("socials")):
        out += [e for e in source or [] if isinstance(e, dict)]
    for group in footer.get("groups") or []:
        if isinstance(group, dict):
            out += [e for e in group.get("links") or [] if isinstance(e, dict)]
    return out


def _whatsapp_href(theme: dict) -> str | None:
    """The shop's WhatsApp link as the chrome already gives it (a header icon, a footer social or a
    link to wa.me), else None."""
    header = theme.get("header") if isinstance(theme.get("header"), dict) else {}
    for e in list(header.get("icons") or []) + _chrome_entries(theme):
        if not isinstance(e, dict):
            continue
        href = _safe_href(e.get("href"))
        if href and (e.get("icon") == "whatsapp" or re.match(r"^https://(?:wa\.me|api\.whatsapp\.com)/", href)):
            return href
    # None of its own: the shop's, when its business profile shows it (PLAN E1-07).
    return shop_details.whatsapp_link(shop_details.of_theme(theme))


def _phone_href(theme: dict) -> str | None:
    """The shop's phone as a tel: link the chrome already gives (a header icon or any link), else None."""
    header = theme.get("header") if isinstance(theme.get("header"), dict) else {}
    for e in list(header.get("icons") or []) + _chrome_entries(theme):
        href = _safe_href(e.get("href")) if isinstance(e, dict) else None
        if href and href.lower().startswith("tel:"):
            return href
    phones = shop_details.of_theme(theme).get("phones")
    return "tel:" + re.sub(r"[^+\d]", "", phones[0]) if phones else None


def _shop_details_html(theme: dict, lines: list, lang: str) -> str:
    """The business profile's details the site doesn't already give, as footer lines and links."""
    header = theme.get("header") if isinstance(theme.get("header"), dict) else {}
    hrefs = [h for h in (_safe_href(e.get("href")) for e in [x for x in header.get("icons") or [] if isinstance(x, dict)]
                         + _chrome_entries(theme)) if h]
    own_wa = any(re.match(r"^https://(?:wa\.me|api\.whatsapp\.com)/", h) for h in hrefs)
    out = ""
    for href, words in shop_details.chrome_links(theme, lang.split("-")[0], " ".join(lines), hrefs, own_wa):
        body = _isolate_phones(_esc(words))
        if href is None:
            out += f'<span dir="auto">{body}</span>'
        elif _safe_href(href):
            out += f'<a href="{_esc(href)}">{body}</a>'
    return out


def _storefront_icons(theme: dict) -> list:
    """The storefront header's icons (ADR-020 D3): the owner's, plus WhatsApp, the account and the
    cart when the site has them (a WhatsApp link anywhere in the chrome, a link to /account or
    /cart), in the order WhatsApp, account, cart, then the owner's others."""
    header = theme.get("header") if isinstance(theme.get("header"), dict) else {}
    icons = [dict(e) for e in header.get("icons") or [] if isinstance(e, dict)]
    have = {e.get("icon") for e in icons}
    paths = {_link_path(h) for h in (_safe_href(e.get("href")) for e in _chrome_entries(theme)) if h and h.startswith("/")}
    derived = {}
    if "whatsapp" not in have:
        wa = _whatsapp_href(theme)
        if wa:
            derived["whatsapp"] = wa
    if "user" not in have and "/account" in paths:
        derived["user"] = "/account"
    if "cart" not in have and "/cart" in paths:
        derived["cart"] = "/cart"
    for name, href in derived.items():
        ar, en = _SF_ICON_LABELS[name]
        icons.append({"icon": name, "label": ar, "labels": {"en": en}, "href": href, **({"badge": True} if name == "cart" else {})})
    rank = {n: i for i, n in enumerate(_SF_ICON_ORDER)}
    return sorted(icons, key=lambda e: rank.get(e.get("icon"), len(rank)))


def _shop_categories(header: dict, categories: list | None) -> list:
    """The storefront bar's categories: the header's own bar links, else the shop's categories.
    An own link to a category saved with its name alone (the Simple Studio's build) takes the
    category's other names from the shop's list, so an English page shows the English (E1-06);
    the label the owner saved stays the default language's."""
    own = [e for e in header.get("bar_links") or [] if isinstance(e, dict)] if isinstance(header, dict) else []
    live = [e for e in categories or [] if isinstance(e, dict)]
    if own:
        names = {e.get("href"): e.get("labels") for e in live if isinstance(e.get("labels"), dict)}
        return [{**e, "labels": {k: v for k, v in names[e.get("href")].items() if k != "ar"}}
                if not isinstance(e.get("labels"), dict) and e.get("href") in names else e for e in own]
    return live[:12]


_WA_NUMBER = re.compile(r"(?:wa\.me/|[?&]phone=)\+?(\d{8,15})")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _names_whatsapp(line: str, href: str) -> bool:
    """Whether a footer line already says the shop's WhatsApp and its number («واتساب: 0100…»): it becomes the link, and
    the footer names WhatsApp once. The number may be written locally, so its last nine digits are what is looked for."""
    number = _WA_NUMBER.search(href)
    return bool(number and re.search(r"واتس|whats", line, re.I)
                and number[1][-9:] in re.sub(r"\D", "", line.translate(_DIGITS)))


def _storefront_footer(theme: dict, lines: list, groups_html: str, socials_html: str, shop_html: str = "", *, lang: str,
                       link_base: str | None, link_lang: str | None, categories: list | None) -> str:
    """The storefront footer (ADR-020 D5): on the dark band, the shop's name and its first line,
    then columns with headings: the shop's categories (or the owner's own groups), the site's
    pages, and how to reach the shop (the other lines, and WhatsApp once); the socials under them."""
    header = theme.get("header") if isinstance(theme.get("header"), dict) else {}
    footer = theme.get("footer") if isinstance(theme.get("footer"), dict) else {}
    ar = lang.split("-")[0] == "ar"
    title = lambda key: _SF_FOOTER_TITLES[key][0 if ar else 1]  # noqa: E731

    def column(heading: str, body: str) -> str:
        return (f'<div class="mz-footer-group"><span class="mz-footer-group-title">{_esc(heading)}</span>{body}</div>'
                if body else "")

    def anchors(entries, limit, seen=None) -> str:
        out = []
        for h, label in _theme_links(entries, limit, link_base=link_base, lang=lang, link_lang=link_lang):
            if seen is not None:
                if h in seen:
                    continue
                seen.add(h)
            out.append(f'<a href="{_esc(h)}">{_esc(label)}</a>')
        return "".join(out)

    columns = ""
    if groups_html:
        columns += groups_html.removeprefix('<div class="mz-footer-groups">').removesuffix("</div>")
    else:
        cats = anchors(_shop_categories(header, categories), 6)
        target = header.get("search_target")
        if cats and isinstance(target, str) and target.startswith("/") and page_url(target, "href"):
            cats += f'<a href="{_esc(_site_link(target, link_base, link_lang))}">{_esc(title("all"))}</a>'
        columns += column(title("shop"), cats)
    seen: set = set()
    pages = anchors(list(header.get("links") or []) + list(header.get("actions") or []) + list(footer.get("links") or []), 10, seen)
    columns += column(title("pages"), pages)
    wa, told, contact = _whatsapp_href(theme), False, ""
    for x in lines[1:]:
        words = _isolate_phones(_esc(x))
        if wa and not told and _names_whatsapp(x, wa):
            contact, told = contact + f'<a href="{_esc(_site_link(wa, link_base, link_lang))}"><span dir="auto">{words}</span></a>', True
        else:
            contact += f'<span dir="auto">{words}</span>'
    if wa and not told and "https://wa.me/" not in shop_html:
        contact += f'<a href="{_esc(_site_link(wa, link_base, link_lang))}">{_esc(title("whatsapp"))}</a>'
    contact += shop_html
    columns += column(title("contact"), contact)
    brand = site_brand(theme, lang)
    about = ((f'<b dir="auto">{_esc(str(brand)[:80])}</b>' if brand else "")
             + (f'<span dir="auto">{_isolate_phones(_esc(lines[0]))}</span>' if lines else ""))
    inner = ((f'<div class="mz-footer-lines">{about}</div>' if about else "")
             + (f'<div class="mz-footer-groups">{columns}</div>' if columns else "")
             + socials_html)
    if not inner:
        return ""
    return f'<footer class="mz-site-footer mz-site-footer-dark"><div class="mz-footer-inner">{inner}</div></footer>'


def _first_heading_if_no_h1(tree) -> str | None:
    """The id of the first visible heading of `tree` when nothing in it is a level-1 heading (a
    level-1 heading or a title band), else None."""
    first = None

    def walk(node) -> bool:
        nonlocal first
        if not isinstance(node, dict):
            return False
        settings = node.get("settings") if isinstance(node.get("settings"), dict) else {}
        desktop = settings.get("desktop") if isinstance(settings.get("desktop"), dict) else {}
        if desktop.get("visible") is False:
            return False
        ntype = node.get("type")
        if ntype == "page_band":
            return True
        if ntype == "heading":
            if desktop.get("level") == 1:
                return True
            if first is None and isinstance(node.get("id"), str):
                first = node["id"]
        return any(walk(k) for k in node.get("children") or [])

    return None if walk(tree) else first


def storefront_of(theme) -> dict | None:
    """The site's storefront settings when it opted in (`storefront.version == 1`), else None."""
    sf = theme.get("storefront") if isinstance(theme, dict) else None
    return sf if isinstance(sf, dict) and sf.get("version") == 1 else None


def uses_storefront_blocks(tree) -> bool:
    if not isinstance(tree, dict):
        return False
    if tree.get("type") in STOREFRONT_BLOCKS:
        return True
    return any(uses_storefront_blocks(k) for k in tree.get("children") or [] if isinstance(k, dict))


def _link_path(href: str) -> str:
    return "/" + href.split("?", 1)[0].split("#", 1)[0].strip("/")


def follows_devices(theme) -> bool:
    """Whether customers follow their devices on this site: its header or footer links to the tracking page."""
    entries = _chrome_entries(theme) if isinstance(theme, dict) else []
    return any(h and h.startswith("/") and _link_path(h) == "/track" for h in (_safe_href(e.get("href")) for e in entries))


def _derived_tabs(header: dict, tracks: bool = False) -> list[dict]:
    """The tab bar from the header (ADR-020 D4): home, the shop or a category, services, following a device (what a
    repair customer comes for), the cart icon and the account icon, in that order, each at most once. Five fit: with
    all six, services gives its place, being in the menu too."""
    tabs = [{"icon": "home", "href": "/", "labels": dict(_HOME_LABEL)}]
    rows = []
    for key in ("links", "bar_links", "actions"):
        rows += [r for r in header.get(key) or [] if isinstance(r, dict)]
    def first(match):
        return next((r for r in rows if isinstance(r.get("href"), str) and match(_link_path(r["href"]))), None)
    shop = first(lambda path: path == "/shop" or path.startswith("/category"))
    if shop:
        tabs.append({"icon": "grid", "href": shop["href"], "label": shop.get("label") or "", "labels": shop.get("labels")})
    services = first(lambda path: path == "/services")
    if services:
        tabs.append({"icon": "wrench", "href": services["href"], "label": services.get("label") or "", "labels": services.get("labels")})
    if tracks:
        tabs.append({"icon": "track", "href": "/track", "labels": dict(_TRACK_LABEL)})
    for icon in ("cart", "user"):
        entry = next((r for r in header.get("icons") or [] if isinstance(r, dict) and r.get("icon") == icon), None)
        if entry:
            tabs.append({"icon": icon, "href": entry.get("href"), "label": entry.get("label") or "", "labels": entry.get("labels")})
    return tabs if len(tabs) <= 5 else [t for t in tabs if t["icon"] != "wrench"]


def _tab_bar(theme: dict, sf: dict, lang: str, link_base: str | None, link_lang: str | None,
             page_path: str | None, is_home: bool, cart_count: int | None) -> str:
    header = theme.get("header") if isinstance(theme.get("header"), dict) else {}
    tabs = sf.get("tabs") if isinstance(sf.get("tabs"), list) and sf.get("tabs") else _derived_tabs(header, follows_devices(theme))
    current = _link_path(page_path) if isinstance(page_path, str) and page_path.strip("/") else None
    items = []
    for tab in tabs[:5]:
        if not isinstance(tab, dict) or tab.get("icon") not in _TAB_ICONS:
            continue
        href = _safe_href(tab.get("href"))
        label = _chrome_label(tab.get("labels"), lang, str(tab.get("label") or "")).strip()[:40]
        if href is None or not label:
            continue
        path = _link_path(href) if href.startswith("/") else None
        here = path is not None and ((path == "/" and is_home) or (path != "/" and path == current))
        count = ""
        if tab["icon"] == "cart" and isinstance(cart_count, int) and cart_count > 0:
            count = f'<span class="mz-tabbar-count">{cart_count if cart_count < 100 else "99+"}</span>'
        svg = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
               f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{_TAB_ICONS[tab["icon"]]}</svg>')
        items.append(f'<a href="{_esc(_site_link(href, link_base, link_lang))}"{" aria-current=\"page\"" if here else ""}>'
                     f'{svg}{count}<span>{_esc(label)}</span></a>')
    if len(items) < 3:
        return ""
    return f'<nav class="mz-tabbar" aria-label="{_esc(_ui(lang, _TABS_LABEL))}">{"".join(items)}</nav>'


# What the kit wrote under «تتبع جهازك» before the code had one name. A site keeps the words it was built with, so they are read as today's.
_TRACK_BAND = {"برقم التذكرة من الموقع": "بكود التتبع من الموقع", "With your ticket code on the site": "With your tracking code on the site"}


def _trust_strip(sf: dict, lang: str) -> str:
    items = []
    for row in (sf.get("trust") or [])[:4]:
        if not isinstance(row, dict):
            continue
        title = _chrome_label(row.get("title_labels"), lang, str(row.get("title") or "")).strip()[:40]
        text = _chrome_label(row.get("text_labels"), lang, str(row.get("text") or "")).strip()[:80]
        text = _TRACK_BAND.get(text, text)
        if not title:
            continue
        icon = row.get("icon") if row.get("icon") in _ICON_MARKUP else "Check"
        line = f'<span dir="auto">{_esc(text)}</span>' if text else ""
        items.append(f'<li>{_icon_svg(icon)}<p><b dir="auto">{_esc(title)}</b>{line}</p></li>')
    if not items:
        return ""
    return f'<section class="mz-trust" aria-label="{_esc(_ui(lang, _TRUST_LABEL))}"><ul>{"".join(items)}</ul></section>'


def _storefront_style(theme: dict | None) -> str:
    from app.platform.site import tokens
    colors = ((theme or {}).get("colors") or {}).get("light") if isinstance(theme, dict) else None
    shape = (theme or {}).get("shape") if isinstance(theme, dict) else None
    radius = shape.get("radius") if isinstance(shape, dict) else None
    return "<style>" + tokens.style_rule(colors, radius) + STOREFRONT_CSS + "</style>"


_FONT_STACKS = {
    "sans-serif": "system-ui,sans-serif",
    "serif": "Georgia,'Times New Roman',serif",
    "monospace": "ui-monospace,Menlo,monospace",
    "plex-arabic": "'IBM Plex Sans Arabic','IBM Plex Sans','Noto Sans Arabic',sans-serif",
    "exo": "'Exo','IBM Plex Sans Arabic','IBM Plex Sans',sans-serif",
}

# Optional heading family, separate from the body family.
_DISPLAY_STACKS = {
    "plex-arabic": _FONT_STACKS["plex-arabic"],
    "cairo": "'Cairo','IBM Plex Sans Arabic',sans-serif",
    "exo": _FONT_STACKS["exo"],
}

# Self-hosted woff2 faces, served by the website API at /site/assets/fonts/<file> (see fonts.py).
# Every family ships an arabic and a latin subset per weight, so each face is declared once per
# subset with its unicode-range; without the range the last file would win for every character.
_FONT_FACE_FILES = {
    "plex-arabic": ("IBM Plex Sans Arabic", "IBMPlexSansArabic", (400, 500, 600, 700)),
    "cairo": ("Cairo", "Cairo", (600, 700, 800)),
}
_FONT_SUBSETS = {
    "arabic": "U+0600-06FF,U+0750-077F,U+0870-088E,U+0890-0891,U+0898-08E1,U+08E3-08FF,"
              "U+200C-200E,U+2010-2011,U+204F,U+2E41,U+FB50-FDFF,U+FE70-FEFF",
    "latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,"
             "U+0329,U+2000-206F,U+2074,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD",
}
# Variable families ship one file per subset, and their subset set is their own: keeping it
# out of _FONT_SUBSETS means a static family never declares a file it does not ship.
_VARIABLE_SUBSETS = {
    "latin": _FONT_SUBSETS["latin"],
    "latin-ext": "U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,"
                 "U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C4,"
                 "U+2113,U+2C60-2C7F,U+A720-A7FF",
}
# Variable families: one file per subset covers the whole weight range, so the face
# declares a weight range instead of one face per weight. Exo ships as a variable
# font with latin subsets only: Arabic has no Exo glyphs and falls through to the
# next family in the stack (IBM Plex Sans Arabic), which is why the stack carries
# Plex right after Exo.
_FONT_VARIABLE_FACES = {
    "exo": ("Exo", "Exo-var", (400, 800), ("latin", "latin-ext")),
}
FONT_URL_BASE = "/site/assets/fonts/"


def _font_faces(family: str) -> str:
    """@font-face rules for a self-hosted family: one per weight and subset."""
    spec = _FONT_FACE_FILES.get(family)
    if not spec:
        return ""
    css_name, stem, weights = spec
    rules = []
    for weight in weights:
        for subset, unicode_range in _FONT_SUBSETS.items():
            file = f"{stem}-{weight}-{subset}.woff2"
            rules.append(f"@font-face{{font-family:'{css_name}';font-style:normal;font-weight:{weight};"
                         f"font-display:swap;src:url({FONT_URL_BASE}{file}) format('woff2');"
                         f"unicode-range:{unicode_range}}}")
    return "".join(rules)


def _variable_faces(family: str) -> str:
    """@font-face rules for a self-hosted variable family: one face per subset, weight range."""
    spec = _FONT_VARIABLE_FACES.get(family)
    if not spec:
        return ""
    css_name, stem, (low, high), subsets = spec
    rules = []
    for subset in subsets:
        unicode_range = _VARIABLE_SUBSETS.get(subset)
        if not unicode_range:
            continue
        file = f"{stem}-{subset}.woff2"
        rules.append(f"@font-face{{font-family:'{css_name}';font-style:normal;font-weight:{low} {high};"
                     f"font-display:swap;src:url({FONT_URL_BASE}{file}) format('woff2');"
                     f"unicode-range:{unicode_range}}}")
    return "".join(rules)


def _theme_style(theme: dict | None) -> str:
    """Constrained v0 theme: known palette tokens with hex colors only, an allow-listed
    typeface family, and an integer corner radius. No CSS expressions, ever."""
    import re

    if not isinstance(theme, dict):
        return ""
    rules = []
    variables = []
    colors = theme.get("colors")
    if isinstance(colors, dict) and isinstance(colors.get("light"), dict):
        allowed = {"background", "foreground", "card", "primary", "primary-foreground",
                   "dark", "dark-foreground", "dark-raised"}
        variables += [f"--{token}:{value}" for token, value in colors["light"].items()
                      if token in allowed and isinstance(value, str)
                      and re.fullmatch(r"#[0-9a-fA-F]{6}", value)]
    shape = theme.get("shape")
    if isinstance(shape, dict):
        radius = shape.get("radius")
        if isinstance(radius, int) and not isinstance(radius, bool) and 0 <= radius <= 64:
            variables.append(f"--radius:{radius}px")
    if variables:
        rules.append(":root{" + ";".join(variables) + "}")
    typography = theme.get("typography")
    faces = ""
    if isinstance(typography, dict):
        family = typography.get("family")
        stack = _FONT_STACKS.get(family)
        display = typography.get("display")
        display_stack = _DISPLAY_STACKS.get(display)
        if family in _FONT_FACE_FILES:
            faces = _font_faces(family)
        if family in _FONT_VARIABLE_FACES:
            faces += _variable_faces(family)
            # A latin-only family: the stack falls through to IBM Plex Sans Arabic for
            # Arabic text, so those faces have to ship with the page too - otherwise
            # Arabic lands on whatever face the visitor's machine happens to have.
            faces += _font_faces("plex-arabic")
        if display in _FONT_FACE_FILES and display != family:
            faces += _font_faces(display)
        if display in _FONT_VARIABLE_FACES and display != family:
            faces += _variable_faces(display)
            faces += _font_faces("plex-arabic")
        if stack:
            rules.append(f"body{{font-family:{stack}}}")
        if display_stack:
            rules.append(f"h1,h2,h3,h4{{font-family:{display_stack}}}")
    if not rules and not faces:
        return ""
    return "<style>" + faces + "".join(rules) + "</style>"


# <!--email_off-->: Cloudflare's Email Address Obfuscation rewrites any address in the page into
# "[email protected]" plus a decoder script, and the site's Content-Security-Policy blocks that
# script, so a visitor read "[email protected]" where the owner wrote their email. The markers
# tell Cloudflare to leave the page's addresses as the owner wrote them.
_DOCUMENT = SandboxedEnvironment(autoescape=True, undefined=StrictUndefined).from_string(
    '<!doctype html>\n<html lang="{{ language }}" dir="{{ direction }}">\n'
    '<head>{{ head | safe }}</head>\n<body><!--email_off-->{{ body | safe }}<!--/email_off--></body>\n</html>\n')


_PAGER_CSS = ("<style>.mz-pager{display:flex;gap:1rem;align-items:center;justify-content:center;"
             "padding:1.5rem 1rem;flex-wrap:wrap}.mz-pager a,.mz-pager span{padding:.5rem .9rem;"
             "border-radius:.5rem;text-decoration:none}.mz-pager a{border:1px solid currentColor}"
             ".mz-pager a:focus-visible{outline:3px solid currentColor;outline-offset:2px}"
             ".mz-pager-disabled{opacity:.45}</style>")


def _shop_page_ctx(shop: dict, theme, canonical: str, link_base, link_lang, lang, cart, cart_add_base, account) -> dict:
    """What the shop's blocks read from the page context besides their records."""
    origin = ""
    m = re.match(r"^(https?://[^/]+)", canonical or "")
    if m:
        origin = m.group(1)
    shop_path = shop.get("shop_path") if isinstance(shop.get("shop_path"), str) else None
    category_path = shop.get("category_path") if isinstance(shop.get("category_path"), str) else None
    out = {"shop": shop, "cart": cart, "cart_add_base": cart_add_base, "account": account, "lang": lang,
           "link_base": link_base, "link_lang": link_lang, "origin": origin,
           "whatsapp": _whatsapp_href(theme) if isinstance(theme, dict) else None,
           "phone": _phone_href(theme) if isinstance(theme, dict) else None,
           "shop_href": _site_link(shop_path or "/shop", link_base, None)}
    if isinstance(shop.get("route_title"), str) and shop["route_title"].strip():
        # A category's page is titled for the category its address names.
        out["title"] = shop["route_title"].strip()
        out["doc_title"] = out["title"]
        out["route_title"], out["route_image"] = out["title"], shop.get("route_image")
    if category_path:
        out["category_href_for"] = lambda cid: _site_link(f"{category_path}/c/{cid}", link_base, link_lang)
    return out


def _shop_head(head: list, ctx: dict) -> list:
    """The product page's own title, description and image, a filtered listing's noindex, and
    the structured data the shop's blocks gathered while drawing."""
    from app.platform.site import shop_render
    head = list(head)
    title = ctx.get("doc_title")
    if isinstance(title, str) and title.strip():
        head = [f"<title>{_esc(title.strip())}</title>" if h.startswith("<title>") else
                f'<meta property="og:title" content="{_esc(title.strip())}">' if h.startswith('<meta property="og:title"')
                else h for h in head]
    description = ctx.get("description")
    if isinstance(description, str) and description.strip():
        head = [h for h in head if not h.startswith('<meta name="description"') and not h.startswith('<meta property="og:description"')]
        head += [f'<meta name="description" content="{_esc(description)}">',
                 f'<meta property="og:description" content="{_esc(description)}">']
    if isinstance(ctx.get("og_image"), str):
        head.append(f'<meta property="og:image" content="{_esc(ctx["og_image"])}">')
    if ctx.get("noindex") and not any(h.startswith('<meta name="robots" content="noindex') for h in head):
        # A filtered listing is never indexed, also on a site that asks to be (render_document).
        head = [h for h in head if not h.startswith('<meta name="robots"')]
        head.append('<meta name="robots" content="noindex,follow">')
    if ctx.get("jsonld"):
        head.append(shop_render.jsonld_html(ctx["jsonld"]))
    return head


def pager_html(pagination, lang: str) -> str:
    """The visitor's pager for a paged listing: real links, the position, both languages.

    One page means no pager at all: a catalogue that fits on one page has nothing to page.
    The links are ordinary anchors so a visitor can open page 4 in a new tab, a crawler can
    follow them, and the keyboard reaches them without any script.
    """
    if not isinstance(pagination, dict):
        return ""
    number, pages = pagination.get("page"), pagination.get("pages")
    if type(number) is not int or type(pages) is not int or pages <= 1 or not 1 <= number <= pages:
        return ""
    ar = lang.split("-")[0] == "ar"
    previous = "السابق" if ar else "Previous"
    following = "التالي" if ar else "Next"
    position = (f"صفحة {number} من {pages}" if ar else f"Page {number} of {pages}")
    label = "صفحات القائمة" if ar else "Listing pages"
    parts = [f'<nav class="mz-pager" aria-label="{_esc(label)}">']
    prev_url, next_url = pagination.get("prev"), pagination.get("next")
    if isinstance(prev_url, str) and prev_url:
        parts.append(f'<a class="mz-pager-prev" rel="prev" href="{_esc(prev_url)}">{_esc(previous)}</a>')
    else:
        parts.append(f'<span class="mz-pager-prev mz-pager-disabled">{_esc(previous)}</span>')
    parts.append(f'<span class="mz-pager-position" aria-current="page">{_esc(position)}</span>')
    if isinstance(next_url, str) and next_url:
        parts.append(f'<a class="mz-pager-next" rel="next" href="{_esc(next_url)}">{_esc(following)}</a>')
    else:
        parts.append(f'<span class="mz-pager-next mz-pager-disabled">{_esc(following)}</span>')
    parts.append("</nav>")
    return "".join(parts)


def render_document(tree: dict, meta: dict, theme: dict | None = None, lang: str = "ar",
                    device: str = "desktop", link_base: str | None = None,
                    form_action_base: str | None = None, form_sent: str | None = None,
                    cart: dict | None = None, cart_add_base: str | None = None,
                    checkout: dict | None = None, track: dict | None = None,
                    account: dict | None = None, services: dict | None = None,
                    brand_href: str | None = None,
                    pagination: dict | None = None, form_error: str | None = None,
                    page_path: str | None = None, is_home: bool = False,
                    cart_count: int | None = None, notice: bool = False,
                    categories: list | None = None, route_kind: str | None = None,
                    shop: dict | None = None, country: str | None = None,
                    photos: dict | None = None, category_photos: dict | None = None,
                    form_field: str | None = None, form_typed: dict | None = None,
                    module_page: str | None = None, module_strips: dict | None = None) -> str:
    """A full HTML document: SEO head (title and description per language, canonical, hreflang,
    Open Graph) plus the rendered page. `meta`: {"canonical": url, "titles": {lang: …},
    "descriptions": {lang: …}, "languages": [codes]}. `link_base`: when the page is served
    under a mounted site path (e.g. \"/site/studio\"), root-relative theme links are prefixed
    with it so site navigation resolves for visitors. `pagination`: {"page": n, "pages": m,
    "prev": url, "next": url} for a paged listing; it adds rel=prev/next and marks the page
    in the document title, never in the canonical. `module_page`: drawn after the tree, a page a
    module brings (module_pages.py), and `meta["image"]` its photo for a shared link; `module_strips`: what the
    strips of such pages show (module_pages.strips).
    Storefront (ADR-020): `page_path` is the page's own path (marks the current tab and bar
    link), `is_home` says it is the home page, `cart_count` is the visitor's cart quantity for
    the badges, and `notice` makes an empty_state the page's main heading (404 pages).
    `shop`: the records the shop's blocks draw (storefront/shop.resolve_shop); without it they draw
    their inert sample. `photos`: what the media pipeline knows of the page's photos
    (assemble.media_facts); product photos and the logo in it are offered at their widths.
    `category_photos`: the photos over the cards of «تسوّق بالفئة» (storefront/shop.category_card_photos).
    `form_field` ("phone") and `form_typed`: which field of the form `form_error` names was refused, and what the visitor
    had typed ({"node": its id, field: text})."""
    titles = {code: spoken(title) for code, title in (meta.get("titles") or {}).items()}
    descriptions = meta.get("descriptions") or {}
    title = titles.get(lang) or next(iter(titles.values()), "")
    description = descriptions.get(lang) or next(iter(descriptions.values()), "")
    canonical = meta.get("canonical") if page_url(meta.get("canonical"), "url") else ""
    direction = "rtl" if lang.split("-")[0] in RTL else "ltr"
    # A paged listing renders one page of the same document per request. Page one is
    # the canonical address, and the later pages say which page they are in their own
    # title, so a crawler reads them as a series rather than as duplicates of page one.
    pagination = pagination if isinstance(pagination, dict) else None
    if pagination:
        number = pagination.get("page")
        pages = pagination.get("pages")
        if isinstance(number, int) and isinstance(pages, int) and number > 1 and pages >= number:
            title = f"{title} · {'صفحة' if lang.split('-')[0] == 'ar' else 'Page'} {number}"

    head = [f'<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>{_esc(title)}</title>"]
    if meta.get("noindex") is True:
        head.append('<meta name="robots" content="noindex">')
    elif meta.get("index") is True:
        # «يظهر في جوجل» on (site/simple/search.py): the same words the Mizan website's own pages use.
        head.append(f'<meta name="robots" content="{INDEX_ROBOTS}">')
    if description:
        head.append(f'<meta name="description" content="{_esc(description)}">')
    # On a shop's own host the languages other than the default are under their prefix (/en/about,
    # PLAN M1-09a), and each language's page is its own canonical; elsewhere they ride on ?lang=.
    prefixed = meta.get("prefixed") is True
    languages = [c for c in (meta.get("languages") or []) if isinstance(c, str) and PAGE_LANGUAGE.fullmatch(c)][:4]
    default_language = meta.get("default_language")
    if default_language not in languages:
        default_language = languages[0] if languages else lang

    def _lang_url(code: str) -> str:
        if code == default_language:
            return canonical
        if prefixed:
            origin, _, path = canonical.partition("://")[2].partition("/")
            scheme = canonical.partition("://")[0]
            return f"{scheme}://{origin}/{code}" + (f"/{path}" if path else "")
        return canonical + ("&" if "?" in canonical else "?") + "lang=" + code

    if canonical:
        here = _lang_url(lang) if prefixed and lang in languages else canonical
        head.append(f'<link rel="canonical" href="{_esc(here)}">')
        head.append(f'<meta property="og:url" content="{_esc(here)}">')
    if pagination:
        # rel=prev/next describes the series; the canonical above stays page one, so
        # pages 2..N never compete with it for the same query.
        prev_url = pagination.get("prev")
        next_url = pagination.get("next")
        if isinstance(prev_url, str) and prev_url:
            head.append(f'<link rel="prev" href="{_esc(prev_url)}">')
        if isinstance(next_url, str) and next_url:
            head.append(f'<link rel="next" href="{_esc(next_url)}">')
    alternates = meta.get("alternates")
    if isinstance(alternates, dict):
        for code, url in alternates.items():
            if isinstance(code, str) and page_url(url, "url"):
                head.append(f'<link rel="alternate" hreflang="{_esc(code)}" href="{_esc(url)}">')
    head.append('<meta property="og:type" content="website">')
    if title:
        head.append(f'<meta property="og:title" content="{_esc(title)}">')
    if description:
        head.append(f'<meta property="og:description" content="{_esc(description)}">')
    image = _safe_src(meta.get("image"))
    if image:
        origin = "/".join(canonical.split("/", 3)[:3]) if canonical else ""
        head.append(f'<meta property="og:image" content="{_esc(origin + image if image.startswith("/") else image)}">')

    locale = None
    if canonical and len(languages) > 1 and lang in languages:
        if not isinstance(meta.get("alternates"), dict):
            alternates = {code: _lang_url(code) for code in languages}
            for code, url in alternates.items():
                if page_url(url, "url"):
                    head.append(f'<link rel="alternate" hreflang="{_esc(code)}" href="{_esc(url)}">')
        # The switch keeps the address the visitor is on (meta "here": its path and query), only
        # the language changes (sf10 trial); hreflang above stays the page's own address.
        from app.platform.site.lang_switch import switch_href

        here = meta.get("here")
        locale = {"current": lang, "default": default_language,
                  "switches": [(code, _LOCALE_LABELS.get(code, code),
                                switch_href(here, code, default_language,
                                            urlsplit(canonical).path or "/" if prefixed else canonical, prefixed=prefixed)
                                if isinstance(here, str) else _lang_url(code))
                               for code in languages if code != lang]}

    # The default language lives at the bare address and every other one at ?lang=<code>,
    # so the links of a page served in another language carry it, or the visitor's next
    # click lands them back in the default language.
    link_lang = (lang if len(languages) > 1 and lang in languages and lang != default_language and not prefixed
                 else None)
    sf = storefront_of(theme)
    counts = {"cart": cart_count} if isinstance(cart_count, int) and cart_count > 0 else None
    header_html, footer_html = _theme_chrome(theme, link_base=link_base, locale=locale, lang=lang,
                                            brand_href=brand_href, link_lang=link_lang,
                                            icon_counts=counts, storefront=sf is not None,
                                            page_path=page_path, categories=categories, photos=photos)
    from app.platform.settings import countries

    page_ctx = {"country": countries.code(country),
                "title": titles.get(lang) or next(iter(titles.values()), ""), "is_home": is_home, "notice": notice,
                "storefront": sf is not None, "lang": lang, "link_base": link_base, "link_lang": link_lang,
                "photos": photos or {}, "category_photos": category_photos or {},
                "form_field": form_field, "form_typed": form_typed or {},
                "crumb": meta.get("crumb"), "module_strips": module_strips or {},
                "whatsapp": _whatsapp_href(theme) if sf is not None and isinstance(theme, dict) else None,
                "phone": _phone_href(theme) if sf is not None and isinstance(theme, dict) else None,
                "tracks": sf is not None and follows_devices(theme),
                # A preview (no link base) still draws the crumbs, pointing at the site root.
                "home_href": (_site_link(brand_href, None, link_lang) if brand_href
                              else ("/" if link_base is None else None))}
    header_cfg = theme.get("header") if isinstance(theme, dict) and isinstance(theme.get("header"), dict) else {}
    search_target = header_cfg.get("search_target")
    if (header_cfg.get("search_enabled") is True and isinstance(search_target, str)
            and search_target.startswith("/") and page_url(search_target, "href")):
        page_ctx["search"] = {"action": _site_link(search_target, link_base),
                              "placeholder": _chrome_label(header_cfg.get("search_placeholder_labels"), lang,
                                                           str(header_cfg.get("search_placeholder") or ""))[:80]}
    if route_kind == "p" and not notice:
        # A product page's main heading is the product's name, also on pages made before that
        # rule: when the page itself names no level-1 heading, its first heading becomes it.
        promote = _first_heading_if_no_h1(tree)
        if promote:
            page_ctx["promote_h1"] = promote
    if isinstance(shop, dict):
        page_ctx.update(_shop_page_ctx(shop, theme, canonical, link_base, link_lang, lang, cart, cart_add_base, account))
    ctx_token = _PAGE_CTX.set(page_ctx)
    try:
        page_html = render_page(tree, lang=lang, device=device, link_base=link_base,
                                form_action_base=form_action_base, form_sent=form_sent,
                                cart=cart, cart_add_base=cart_add_base,
                                checkout=checkout, track=track, account=account,
                                services=services, link_lang=link_lang,
                                form_error=form_error) + pager_html(pagination, lang) + (module_page or "")
    finally:
        _PAGE_CTX.reset(ctx_token)
    if isinstance(shop, dict):
        head = _shop_head(head, page_ctx)
    from app.platform.site.storefront.shop import category_rows
    if sf is not None:
        tabs = _tab_bar(theme, sf, lang, link_base, link_lang, page_path, is_home, cart_count)
        wrapper = "mz-sf mz-has-tabbar" if tabs else "mz-sf"
        if page_ctx.get("buy_bar"):
            wrapper += " mz-has-buybar"
        if page_ctx.get("own_wa"):
            wrapper += " mz-own-wa"
        body = (f'<div class="{wrapper}"><a class="mz-skip" href="#mz-main">{_esc(_ui(lang, _SKIP_LABEL))}</a>'
                f'{header_html}<main id="mz-main">{page_html}</main>{_trust_strip(sf, lang)}{footer_html}{tabs}</div>')
    else:
        body = header_html + page_html + footer_html
    if page_ctx.get("share"):
        # The share button's script is the runtime's `share` module, a file on the site's host.
        from app.platform.site.runtime_files import scripts
        body += scripts(("share",))
    # The tree's own per-device rules go last so a declared tablet/mobile value wins over the
    # base stylesheet and the theme, and over the desktop token the body carries as a class.
    device_css = _device_override_css(tree)
    from app.platform.site.photos import PICTURE_CSS
    from app.platform.site import module_pages
    return _DOCUMENT.render(language=lang, direction=direction,
                            head="\n".join(head) + "<style>" + _BASE_CSS + "</style>" + _theme_style(theme)
                                 + (_storefront_style(theme) if sf is not None or uses_storefront_blocks(tree) else "")
                                 + (f"<style>{SHOP_CSS}</style>" if uses_shop_css(tree, sf is not None) else "")
                                 + (f"<style>{PICTURE_CSS}</style>" if photos else "")
                                 + (f"<style>{module_pages.CSS}</style>" if module_page or module_strips else "")
                                 + (f"<style>{CATEGORY_PHOTO_CSS}</style>" if category_photos else "")
                                 + (f"<style>{CATEGORY_ROW_CSS}</style>" if category_rows(tree) else "")
                                 + (_PAGER_CSS if pager_html(pagination, lang) else "")
                                 + (f"<style>{_TRACK_HINT_CSS}</style>" if 'class="mz-track-hint"' in page_html else "")
                                 + (f"<style>{_TRACK_PRICE_CSS}</style>" if isinstance(track, dict) and any((track.get("result") or {}).get(k) for k in ("price", "paid")) else "")
                                 + (f"<style>{_DELIVERY_CSS}</style>" if isinstance(checkout, dict) and checkout.get("delivery") else "")
                                 + (f"<style>{_UPDATES_CSS}</style>" if isinstance(checkout, dict) and checkout.get("updates") else "")
                                 + (f"<style>{_CHECKOUT_ERROR_CSS}</style>" if isinstance(checkout, dict) and "draft" in checkout or isinstance(cart, dict) and cart.get("error") == "cart_stock" else "")
                                 + (f"<style>{_CHECKOUT_ERROR_CSS}{_FORM_REFUSED_CSS}</style>" if form_error else "")
                                 + (f"<style>{_FORM_SENT_CSS}</style>" if form_sent else "")
                                 + (f"<style>{_BLOCKED_CSS}</style>" if _says_blocked(cart, checkout) else "")
                                 + (f"<style>{_ACCOUNT_CODE_CSS}</style>" if isinstance(account, dict) and account.get("code") else "")
                                 + (f"<style>{_ACCOUNT_DELETE_CSS}</style>" if isinstance(account, dict) and account.get("state") == "signed_in" else "")
                                 + (f"<style>{device_css}</style>" if device_css else ""), body=body)
