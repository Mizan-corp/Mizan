"""The page assembler for schema-2 documents (ADR-021 D2, D3, D6, D11, D17; PLAN M1-04).

A page is drawn from its sections: each section is upgraded in memory to its type's current
version (D5, never written back), drawn by its variant's Jinja template in a sandboxed, autoescaped
environment, and placed in the platform's skeleton with the site's groups around it:

    skip link · header group · <main id="mz-main"> (one h1) · footer · phone bars · overlays

Rules the platform owns, not the section templates:
- **What a variant draws.** A template receives only the content fields its variant `renders`; the
  rest stays stored and is never drawn (D2 «مش ظاهر في الشكل ده»). Lists are cut to the variant's
  capacity.
- **Headings.** One h1 per page: the first section's title on a page, the core section's on a
  template; without one, the page title is the h1 for screen readers. Section titles are h2 and
  item titles h3, one level up in the section that holds the h1. A section with a phone variant
  carries its headings in both copies, and CSS shows one copy per device.
- **Languages.** Copy is drawn in the page's language. On another language's page, copy missing
  there shows the default language's, marked with its `lang` and `dir`; on the default language's
  page, copy that exists only in another language is not shown (D11).
- **Devices.** `show_on` and `variant_phone` are drawn on the server for every device and switched
  by CSS at 768 px, so one HTML serves phones and computers (D2, D16).
- **Links** are resolved here, at render: a page by its id, a template by its route, a record by
  its provider's address, WhatsApp, phone, email and map from the shop's contacts, outside
  addresses only from the trusted list. A target that does not resolve is not drawn.

`render_page` is pure; `public_html` reads what a visitor's page needs and calls it.

Styles and behaviour are files on the site's own host (D10, PLAN M1-13, `runtime_files.py`): the
base stylesheet, the site's theme and one per section type on the page, hashed and cached for a year,
with only the font faces inline; and the runtime's `core` module, which loads the modules the page's variants
name in `data-mz-runtime`. The page carries no inline script.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlsplit

import nh3
from jinja2 import FunctionLoader, StrictUndefined, TemplateNotFound, pass_context
from jinja2.sandbox import SandboxedEnvironment
from markupsafe import Markup, escape

from app.platform.tenancy import clock

from . import form_posts, shop_details, themes
from .documents import TEMPLATES, is_schema2
from .icons import icon
from .outside_links import allowed_outside
from .photos import srcsets
from .runtime_files import scripts, stylesheet_url
from .sections.declare import SectionType, Variant
from .sections.kinds import TEMPLATE_ROUTES, TOKEN, UPLOAD, List, RichText
from .sections.registry import SECTIONS_DIR
from .sections.validate import UpgradeError, live_variant, upgrade_section
from .shell import PARENTS, TABS, place_of, shell_for
from .site_document import languages_of

log = logging.getLogger(__name__)

RTL = frozenset({"ar", "fa", "he", "ur"})
GROUPS = ("header", "phone", "footer", "overlays")
LANGUAGE_NAMES = {"ar": "العربية", "en": "English", "fr": "Français", "it": "Italiano", "de": "Deutsch",
                  "es": "Español", "tr": "Türkçe"}
UI = {
    "skip": {"ar": "انتقل إلى المحتوى", "en": "Skip to content"},
    "languages": {"ar": "اللغة", "en": "Language"},
    "read_more": {"ar": "اقرأ المزيد", "en": "Read more"},
    "read_less": {"ar": "اقرأ أقل", "en": "Read less"},
    "was": {"ar": "بدلًا من", "en": "Was"},
    "close": {"ar": "إغلاق", "en": "Close"},
    "main_menu": {"ar": "القائمة الرئيسية", "en": "Main menu"},
    "categories": {"ar": "أقسام المتجر", "en": "Shop categories"},
    "search": {"ar": "بحث", "en": "Search"},
    "account": {"ar": "حسابي", "en": "My account"},
    "saved": {"ar": "المفضلة", "en": "Saved items"},
    "compare": {"ar": "المقارنة", "en": "Compare"},
    "cart": {"ar": "السلة", "en": "Cart"},
    "whatsapp": {"ar": "واتساب", "en": "WhatsApp"},
    "phone": {"ar": "اتصل بنا", "en": "Call us"},
    "back": {"ar": "رجوع", "en": "Back"},
    "share": {"ar": "مشاركة", "en": "Share"},
    "link_copied": {"ar": "تم نسخ الرابط", "en": "Link copied"},
    "tabs": {"ar": "التنقل السريع", "en": "Quick navigation"},
    "promises": {"ar": "وعودنا", "en": "Our promises"},
    "home": {"ar": "الرئيسية", "en": "Home"},
    "you_are_here": {"ar": "مكانك في الموقع", "en": "You are here"},
    "crumb_shop": {"ar": "المتجر", "en": "Shop"},
    "crumb_cart": {"ar": "السلة", "en": "Cart"},
    "crumb_account": {"ar": "حسابي", "en": "My account"},
    "crumb_service-list": {"ar": "الخدمات", "en": "Services"},
    "crumb_track": {"ar": "تتبع الأجهزة", "en": "Repair tracking"},
    "crumb_article-list": {"ar": "المقالات", "en": "Articles"},
    "menu": {"ar": "القائمة", "en": "Menu"},
    "categories_button": {"ar": "الأقسام", "en": "Categories"},
    "back_to_top": {"ar": "ارجع لأول الصفحة", "en": "Back to top"},
    "contact": {"ar": "تواصل معنا", "en": "Contact"},
    "facebook": {"ar": "فيسبوك", "en": "Facebook"},
    "instagram": {"ar": "إنستجرام", "en": "Instagram"},
    "toast_added": {"ar": "أُضيف إلى السلة", "en": "Added to the cart"},
    "toast_saved": {"ar": "أُضيف إلى المفضلة", "en": "Saved"},
    "toast_removed": {"ar": "تم الحذف", "en": "Removed"},
    "toast_error": {"ar": "حصلت مشكلة، حاول تاني", "en": "Something went wrong, please try again"},
    "previous": {"ar": "السابق", "en": "Previous"},
    "next": {"ar": "التالي", "en": "Next"},
    "see_all": {"ar": "عرض الكل", "en": "View all"},
    "from_price": {"ar": "تبدأ من {price}", "en": "From {price}"},
    "in_stock": {"ar": "متوفر", "en": "In stock"},
    "on_order": {"ar": "متاح بالطلب", "en": "Available to order"},
    "out_of_stock": {"ar": "غير متوفر حاليًا", "en": "Out of stock"},
    "add_to_cart": {"ar": "أضف للسلة: {name}", "en": "Add to cart: {name}"},
    "ask_price": {"ar": "اسأل عن السعر", "en": "Ask for the price"},
    "by_prescription": {"ar": "بيتصرف بروشتة من الصيدلية", "en": "Sold at the pharmacy, with a prescription"},
    "ask_price_of": {"ar": "عايز أعرف سعر: {name}", "en": "How much is: {name}"},
    "from_amount": {"ar": "من {price}", "en": "From {price}"},
    "free": {"ar": "مجانًا", "en": "Free"},
    "on_inspection": {"ar": "حسب الحالة", "en": "On inspection"},
    "ask_service": {"ar": "عايز أسأل عن خدمة: {name}", "en": "I'd like to ask about: {name}"},
    "example": {"ar": "مثال", "en": "Example"},
    "repair_ticket": {"ar": "تذكرة صيانة", "en": "Repair ticket"},
    "ticket_code": {"ar": "كود التتبع", "en": "Tracking code"},
    "device": {"ar": "الجهاز", "en": "Device"},
    "stage_of": {"ar": "المرحلة {n} من {all}", "en": "Stage {n} of {all}"},
    "cart_stock": {"ar": "الكمية المطلوبة أكتر من المتاح في المخزن.",
                   "en": "The requested quantity is more than we have in stock."},
    "cart_price": {"ar": "المنتج ده لسه من غير سعر. كلّمنا نقولك سعره.", "en": "This product has no price yet. Contact us for it."},
    "out_of_5": {"ar": "التقييم {value} من 5", "en": "Rated {value} out of 5"},
}
_TAG = re.compile(r"<[^>]*>")
_ARABIC, _LATIN = re.compile(r"[\u0600-\u06FF]"), re.compile(r"[A-Za-z]")
_HEADING = re.compile(r"<(h[34])>")
_SPACE = re.compile(r"\s+")
DESCRIPTION_MAX = 160
_RICH_TAGS = set(RichText(long=True).tags)


def direction(lang: str) -> str:
    return "rtl" if lang in RTL else "ltr"


# ---- The template environment ----------------------------------------------------------------

def _load(name: str):
    """Templates by name: `partials/<file>` from the shared partials, otherwise the absolute path
    of a registered type's variant template (built by the assembler, never from a document)."""
    if name.startswith("partials/"):
        path = SECTIONS_DIR / "_partials" / name.removeprefix("partials/")
    else:
        path = Path(name)
        if not path.is_absolute():
            raise TemplateNotFound(name)
    if path.suffix != ".html" or not path.is_file():
        raise TemplateNotFound(name)
    return path.read_text(encoding="utf-8"), str(path), lambda: True


def _page(context) -> "PageRender":
    return context["P"]


@pass_context
def _tx(context, value, own=False):
    return _page(context).text(value, own)


@pass_context
def _rich(context, value, anchors=None, own=False):
    return _page(context).rich(value, anchors, own)


@pass_context
def _said_in(context, value):
    return _page(context).said_in(value)


@pass_context
def _plain(context, value):
    return _page(context).plain(value)


@pass_context
def _filled(context, value):
    return _page(context).filled(value)


@pass_context
def _shown(context, value, own=False):
    return _page(context).shown(value, own)


@pass_context
def _resolve(context, link):
    return _page(context).link(link)


@pass_context
def _ui(context, key, **values):
    return _page(context).ui(key, **values)


@pass_context
def _money(context, amount, currency):
    return _page(context).money(amount, currency)


@pass_context
def _media_file(context, media):
    return _page(context).media_file(media)


@pass_context
def _image(context, media, cls="", eager=False, decorative=False, sizes="100vw"):
    return _page(context).image(media, cls=cls, eager=eager, decorative=decorative, sizes=sizes)


def _focal_css(point) -> str:
    x, y = point
    return f"{round(x * 100, 2)}% {round(y * 100, 2)}%"


def _focal(media) -> str:
    return _focal_css(media["focal"])


def _point(value) -> tuple[float, float] | None:
    if (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in value)):
        return float(value[0]), float(value[1])
    return None


def _stars(value):
    try:
        number = round(float(value), 1)
    except (TypeError, ValueError):
        return None
    return number if 0 <= number <= 5 else None


@lru_cache(maxsize=1)
def environment() -> SandboxedEnvironment:
    env = SandboxedEnvironment(loader=FunctionLoader(_load), autoescape=True, undefined=StrictUndefined,
                               trim_blocks=True, lstrip_blocks=True, auto_reload=False)
    env.filters.update(tx=_tx, rich=_rich, plain=_plain)
    env.filters["filled"] = _filled
    env.filters["said_in"] = _said_in
    env.filters["direction"] = direction
    env.tests["shown"] = _shown
    env.globals.update(resolve=_resolve, ui=_ui, money=_money, media_file=_media_file, focal=_focal,
                       image=_image, stars=_stars, icon=icon, menu=_page_call("menu"), brand=_page_call("brand"),
                       action=_page_call("action"), target=_page_call("href"), search_target=_page_call("search_target"),
                       other_languages=_page_call("other_languages"), is_current=_page_call("is_current"),
                       parent=_page_call("parent"), lit_tab=_page_call("lit_tab"),
                       crumbs=_page_call("crumbs"), shop_details=_page_call("shop_details"),
                       shop_facts=_page_call("shop_facts"), form_view=_page_call("form_view"),
                       shop_path=_page_call("internal"), cart_address=_page_call("cart_address"),
                       product_name=_page_call("product_name"), product_count=_page_call("product_count"))
    return env


def _page_call(name: str):
    """A template global that asks the page being drawn: `menu("main")` is `page.menu("main")`."""
    @pass_context
    def call(context, *args, **kw):
        return getattr(_page(context), name)(*args, **kw)
    return call


def _stylesheet(t: SectionType) -> str | None:
    """The address of a section type's stylesheet (its own and its variants' rules), if it has one."""
    return stylesheet_url(t.folder.name) if t.folder is not None else None


# ---- One page's render ----------------------------------------------------------------------

@dataclass(frozen=True)
class Made:
    """What a page nobody saved says of itself: one a module brings (module_sections.py)."""
    languages: tuple[str, ...]  # the ones it has an address in, its first one first
    above: tuple[tuple[Mapping[str, str], str], ...] = ()  # the pages over it in the breadcrumbs: (name, address)
    description: str = ""
    photo: str | None = None  # an upload, for a shared link


@dataclass
class PageRender:
    """What drawing one page in one language needs. `pages`: published page id → its address
    path ("" for the home page); `served`: the paths a visitor can open, so a template's link is
    drawn only once its route answers (None: every route, for the gallery and tests); `contacts`:
    the shop's whatsapp (a wa.me link), phone, email and map link; `record_href(source, id)`: a
    record's address, when a provider gives one; `data`: section id → slot → resolved rows. Filled
    while drawing: `css`, the stylesheets of the section types on the page, in order; `runtime`, the
    runtime modules their variants name."""
    lang: str
    languages: tuple[str, ...]
    link_base: str = ""
    path: str = "/"
    # The path and query the visitor asked for, which the language switch keeps (lang_switch.py).
    here: str | None = None
    pages: Mapping[str, str] = field(default_factory=dict)
    served: frozenset[str] | None = None
    contacts: Mapping[str, str] = field(default_factory=dict)
    # What the shop shows of its business profile (shop_details.py), for the footer.
    details: Mapping = field(default_factory=dict)
    record_href: Callable[[str, str], str | None] | None = None
    data: Mapping[str, Mapping[str, list]] = field(default_factory=dict)
    media: Mapping[str, Mapping] = field(default_factory=dict)
    # What the site's own parts draw (header, phone bars, footer): the site document's identity and
    # menus, the home page's address, and the visitor's own numbers ("cart": 2).
    identity: Mapping = field(default_factory=dict)
    menus: Mapping[str, Mapping] = field(default_factory=dict)
    home: str | None = None
    counts: Mapping[str, int] = field(default_factory=dict)
    # The phone shell (shell.py): the kind of page this is, its title, and what its bars show.
    place: str = "page"
    title: str = ""
    share_url: str = ""  # the page's own absolute address
    shell: dict = field(default_factory=lambda: shell_for("page"))
    # The menus this site has to open over the page: `full-screen-sheet`, `category-sheet` (nav-drawer).
    drawers: frozenset[str] = frozenset()
    # The theme's motion personality (`none`, `calm`, `lively`): what a section left on «زي الثيم» plays.
    personality: str = "calm"
    # The surfaces so light under this theme that a photo goes beside the words on them, not behind.
    light_surfaces: frozenset[str] = frozenset()
    # «قلّل الحركة لكل الزوار»: nothing moves, whatever a section asks for.
    still: bool = False
    # The workspace's own colours by seed ({"primary": "#0097D1"}), for a site that follows them.
    workspace: Mapping[str, str] | None = None
    prefixed: bool = False
    # Where this page's forms post (`/forms/<site>/<page>`; None: nowhere, in a preview), the workspace's
    # country, whose phone rule they follow, and what became of a post: section id → form_posts.State.
    form_base: str | None = None
    # Where a product is put in the cart (None: nowhere).
    cart_base: str | None = None
    # What became of the visitor's last add, when the page came back from it: `added`, `stock` or `price`.
    cart_said: str | None = None
    country: str | None = None
    forms: Mapping[str, form_posts.State] = field(default_factory=dict)
    made: Made | None = None
    # The origin of the editor that shows this page as a preview (preview.py): the page tells it what was pressed.
    editor: str | None = None
    draft: str = ""  # which drafts that preview was drawn from, so it can tell what was saved since
    css: list[str] = field(default_factory=list)
    runtime: set[str] = field(default_factory=set)

    @property
    def default(self) -> str:
        return self.languages[0]

    # Copy ------------------------------------------------------------------------------------
    def pick(self, value, rich: bool = False, own: bool = False) -> tuple[str, str | None] | None:
        """(copy, the language it is in when it is a fallback) for this page, or None. `own`: somebody's own words
        (content that is enough in `one_language`), shown on every page in whichever of the site's languages they are."""
        if isinstance(value, str):  # provider rows are already in the page's language
            return (value, None) if value.strip() else None

        def has(lang):
            text = value.get(lang)
            return isinstance(text, str) and (_TAG.sub("", text) if rich else text).strip()

        if not isinstance(value, dict):
            return None
        if has(self.lang):
            return value[self.lang], None
        for other in self.languages if own else (self.default,):
            if other != self.lang and has(other):
                return value[other], other
        return None

    def shown(self, value, own: bool = False) -> bool:
        return self.pick(value, rich=True, own=own) is not None

    def text(self, value, own: bool = False) -> Markup:
        found = self.pick(value, own=own)
        if found is None:
            return Markup("")
        copy, other = found
        if other is None or own:
            return escape(copy)
        return Markup('<span lang="{}" dir="{}">{}</span>').format(other, direction(other), copy)

    def said_in(self, value) -> str:
        """The language somebody's own words are in, by their letters: a shop may type a customer's Arabic in either box.
        The template puts it on what holds them (`own` copy comes bare), so a whole card reads their way."""
        found = self.pick(value, rich=True, own=True)
        copy = _TAG.sub("", found[0]) if found else ""
        if _ARABIC.search(copy):
            return "ar"
        return "en" if _LATIN.search(copy) else (found[1] if found and found[1] else self.lang)

    def filled(self, value) -> Markup:
        """A line whose words may hold {year} and {shop.name} (content kind `token_text`)."""
        found = self.pick(value)
        if found is None:
            return Markup("")
        words = {"year": str(clock.today().year), "shop.name": self.plain(self.identity.get("name"))}
        return self.text({self.lang: TOKEN.sub(lambda m: words.get(m[1], ""), found[0])})

    def plain(self, value) -> str:
        found = self.pick(value)
        return found[0] if found else ""

    def rich(self, value, anchors: str | None = None, own: bool = False) -> Markup:
        """Written copy, cleaned. `anchors`: an id prefix that gives the headings inside ids
        (`<prefix>-1`, `-2`, …), for a table of contents or a link to a part of the text."""
        found = self.pick(value, rich=True, own=own)
        if found is None:
            return Markup("")
        cleaned = self._clean(found[0])
        if anchors:
            numbers = iter(range(1, 1000))
            cleaned = _HEADING.sub(lambda m: f'<{m[1]} id="{escape(anchors)}-{next(numbers)}">', cleaned)
        markup = Markup(cleaned)
        if found[1] is None or own:
            return markup
        return Markup('<div lang="{}" dir="{}">{}</div>').format(found[1], direction(found[1]), markup)

    def _clean(self, markup: str) -> str:
        """Rich text is sanitized when it is saved; it is sanitized again here, and links inside
        it to the site's own pages are placed under this site's address."""
        def attribute(tag, name, val):
            if name == "href" and val.startswith("/") and not val.startswith("//"):
                return self.internal(val)
            return val

        return nh3.clean(markup, tags=_RICH_TAGS, attributes={"a": {"href"}},
                         attribute_filter=attribute, url_schemes={"https", "http", "mailto", "tel"},
                         link_rel="noopener", strip_comments=True)

    def ui(self, key: str, **values) -> str:
        words = UI[key]
        text = words.get(self.lang) or words["en"]
        return text.format(**values) if values else text

    def money(self, amount, currency) -> str:
        from app.framework.storefront_values import money_display, money_value
        try:
            return money_display(money_value(str(amount), currency), self.lang)
        except Exception:  # a value a provider should never send: drawn as nothing, not an error page
            return ""

    def media_file(self, media) -> str | None:
        if not isinstance(media, dict):
            return None
        by_lang = media.get("by_lang") if isinstance(media.get("by_lang"), dict) else {}
        own = by_lang.get(self.lang)
        file = own["file"] if isinstance(own, dict) and isinstance(own.get("file"), str) else media.get("file")
        return file if isinstance(file, str) and UPLOAD.match(file) and ".." not in file else None

    def image(self, media, *, cls: str = "", eager: bool = False, decorative: bool = False,
              sizes: str = "100vw", alt: str | None = None, base: str = "mz-media", lazy: bool = True) -> Markup:
        """An uploaded photo as an <img>. With what the media pipeline knows of the file (`media`,
        from `media_facts`): its widths (AVIF in a <picture>, WebP in `srcset`, chosen by `sizes`),
        its `width` and `height`, and the photo's focal point when the use sets none. Without (a
        file uploaded before the pipeline, a fixture), the file alone. `eager`: the page's first
        large photo, fetched first; otherwise it loads lazily unless `lazy` is off (the logo)."""
        file = self.media_file(media)
        if file is None:
            return Markup("")
        facts = self.media.get(file)
        focal = _point(media.get("focal"))
        if focal is None and facts and _point(facts.get("focal")) not in (None, (0.5, 0.5)):
            focal = _point(facts["focal"])
        text = "" if decorative else (alt if alt is not None else self.plain(media.get("alt")))
        loading = Markup(' fetchpriority="high"') if eager else Markup(' loading="lazy"') if lazy else ""
        style = Markup(' style="--mz-focal:{}"').format(_focal_css(focal)) if focal else ""
        tail = Markup(' alt="{}"{} decoding="async"{}').format(text, loading, style)
        css = " ".join(c for c in (base, cls) if c)
        head = Markup('<img class="{}" src="{}"').format(css, file) if css else Markup('<img src="{}"').format(file)
        if not facts or not isinstance(facts.get("width"), int) or not isinstance(facts.get("height"), int):
            return head + tail + Markup(">")
        webp, avif = srcsets(facts, file)
        img = head + Markup('{} width="{}" height="{}"').format(
            Markup(' srcset="{}" sizes="{}"').format(webp, sizes) if webp else "", facts["width"], facts["height"]
        ) + tail + Markup(">")
        if not avif:
            return img
        return Markup('<picture class="mz-picture"><source type="image/avif" srcset="{}" sizes="{}">{}</picture>').format(
            avif, sizes, img)

    # Links -----------------------------------------------------------------------------------
    def internal(self, path: str) -> str:
        """A path of this site as a visitor's address: under the site's base, in this language."""
        path = path if path.startswith("/") else "/" + path
        return self.address((self.link_base.rstrip("/") + ("" if path == "/" else path)) or "/", self.lang)

    def address(self, url: str, lang: str) -> str:
        """`url` (a path or an absolute address of this site, in the default language) in `lang`:
        under the language's prefix on a shop's own host (`prefixed`, PLAN M1-09a: /en/about),
        otherwise with ?lang= (the routes' own shape)."""
        if lang == self.default:
            return url
        if not self.prefixed:
            return url + ("&" if "?" in url else "?") + "lang=" + lang
        origin, path = "", url
        if "://" in url:
            scheme, _, rest = url.partition("://")
            host, slash, path = rest.partition("/")
            origin, path = f"{scheme}://{host}", slash + path
        path = path or "/"
        return origin + f"/{lang}" + ("" if path == "/" else path if not path.startswith("/?") else path[1:])

    def href(self, to) -> tuple[str, bool] | None:
        """(address, is outside the site) for a link target, or None when it does not resolve."""
        if not isinstance(to, dict):
            return None
        kind = to.get("kind")
        if kind == "page":
            path = self.pages.get(to.get("page"))
            return (self.internal("/" + path if path else "/"), False) if path is not None else None
        if kind == "template":
            route = TEMPLATE_ROUTES.get(to.get("template"))
            if not route or (self.served is not None and (
                    self.home is None if route == "/" else route.strip("/") not in self.served)):
                return None
            return self.internal(route), False
        if kind == "record":
            found = self.record_href(to.get("source"), to.get("id")) if self.record_href else None
            return (found, False) if found else None
        if kind == "path":  # only in a page nobody saved (Made, tryout.py): the validator knows no such link
            return self.internal(to["path"]), False
        if kind == "anchor":
            return ("#" + to["section"], False) if isinstance(to.get("section"), str) else None
        if kind == "whatsapp":
            base = self.contacts.get("whatsapp")
            if not (isinstance(base, str) and allowed_outside(base)):
                return None
            message = self.plain(to.get("text")) or self.plain(self.contacts.get("greeting"))
            if message:
                base += ("&" if "?" in base else "?") + "text=" + quote(message)
            return base, True
        if kind == "phone":
            number = to.get("number") or self.contacts.get("phone")
            return ("tel:" + re.sub(r"[^+\d]", "", number), False) if isinstance(number, str) and number else None
        if kind == "email":
            address = to.get("address") or self.contacts.get("email")
            return ("mailto:" + address, False) if isinstance(address, str) and address else None
        if kind == "map":
            url = self.contacts.get("map")
            return (url, True) if isinstance(url, str) and allowed_outside(url) else None
        if kind == "outside":
            url = to.get("url")
            return (url, True) if allowed_outside(url) else None
        return None

    def link(self, value) -> dict | None:
        if not isinstance(value, dict):
            return None
        target = self.href(value.get("to"))
        label = self.text(value.get("label"))
        if target is None or not label:
            return None
        return {"href": target[0], "external": target[1], "label": label, "style": value.get("style") or "link"}

    # The site's own parts -----------------------------------------------------------------------
    def is_current(self, href: str | None) -> bool:
        """Whether this address is the page being drawn."""
        if not href or not href.startswith("/"):
            return False
        return urlsplit(href).path.rstrip("/") == urlsplit(self.here or self.path).path.rstrip("/")

    def menu(self, name: str | None) -> list[dict]:
        """A menu's links that lead somewhere on this page, each with its icon, whether it is this page,
        and its own links. A link without a target of its own stays while one below it has."""
        def entry(item) -> dict | None:
            if not isinstance(item, dict) or not isinstance(item.get("link"), dict):
                return None
            below = [x for x in (entry(child) for child in item.get("children") or []) if x]
            label = self.text(item["link"].get("label"))
            link = self.link(item["link"]) or ({"href": None, "external": False, "label": label} if below and label else None)
            return link and {**link, "icon": item.get("icon"), "current": self.is_current(link["href"]), "children": below}

        items = (self.menus.get(name) or {}).get("items") if name else None
        return [x for x in (entry(item) for item in items or []) if x]

    def brand(self, on_dark: bool = False) -> Markup:
        """The site's logo (the one for dark surfaces there), or its name, linked to the home page."""
        logo = self.identity.get("logo_on_dark") if on_dark else None
        if not self.media_file(logo):
            logo = self.identity.get("logo")
        file = self.media_file(logo)
        inside = (self.image(logo, alt=self.plain(self.identity.get("name")), base="", lazy=False,
                             sizes=_logo_sizes(self.media.get(file))) if file else self.text(self.identity.get("name")))
        if not inside:
            return Markup("")
        if self.home is None:
            return Markup('<span class="mz-brand">{}</span>').format(inside)
        return Markup('<a class="mz-brand" href="{}">{}</a>').format(self.home, inside)

    def action(self, name: str) -> dict | None:
        """One of the visitor's shortcuts (account, saved, compare, cart, whatsapp, phone), or None where
        this site has no page or number for it."""
        to = {"kind": name} if name in ("whatsapp", "phone") else {
            "kind": "template", "template": "wishlist" if name == "saved" else name}
        target = self.href(to)
        if target is None:
            return None
        return {"name": name, "href": target[0], "external": target[1], "label": self.ui(name),
                "icon": {"account": "user", "saved": "heart"}.get(name, name), "count": self.counts.get(name),
                "text": self.contacts.get("phone") if name == "phone" else None}

    def shop_details(self, part: str) -> list:
        """The business profile's lines for a footer that wrote none: "lines", "socials" or "legal"."""
        if part == "legal":
            return shop_details.legal_lines(self.details, self.lang)
        return (shop_details.footer_lines if part == "lines" else shop_details.footer_socials)(self.details)

    def shop_facts(self, show=None, hours=None) -> list[dict]:
        """How to reach the shop, with links that lead somewhere (shop_details.facts)."""
        out = []
        for fact in shop_details.facts(self.details, show, hours):
            links = [{"label": self.text(label), "href": to[0], "external": to[1], "icon": icon[0] if icon else None}
                     for label, target, *icon in fact["links"] if (to := self.href(target))]
            if links or self.shown(fact["text"]) or fact["rows"]:
                out.append({**fact, "links": links})
        return out

    def cart_address(self) -> str | None:
        """Where a card's button adds to the cart, on a site whose cart a visitor can open."""
        return f"{self.cart_base}/add?lang={self.lang}" if self.cart_base and self.action("cart") else None

    def product_name(self, name: str) -> Markup:
        from .shop_render import name_html
        return Markup(name_html(name, self.lang))  # noqa: S704 (escaped there, its Latin runs kept whole)

    def product_count(self, n) -> str:
        from .shop_render import _count_text
        return _count_text(int(n), self.lang)

    def form_address(self, sid: str) -> str | None:
        return f"{self.form_base}/{sid}?lang={self.lang}" if self.form_base else None

    def form_view(self, uid: str, sid: str, content) -> dict:
        return form_posts.view(self, uid, sid, content, country=self.country)

    def search_target(self) -> dict | None:
        """Where the search field sends its words: the search page, else the shop's list."""
        target = next((t for t in (self.href({"kind": "template", "template": x}) for x in ("search", "shop")) if t), None)
        if target is None:
            return None
        url = urlsplit(target[0])
        return {"action": url.path, "href": target[0], "hidden": parse_qsl(url.query)}

    def parent(self) -> str:
        """Where "back" leads from a page with nothing behind it."""
        if self.made and self.made.above:
            return self.internal(self.made.above[-1][1])
        for template in PARENTS.get(self.place, ()):
            target = self.href({"kind": "template", "template": template})
            if target:
                return target[0]
        return self.home or self.internal("/")

    def crumbs(self) -> list[dict]:
        """The way to this page: home and the pages above it that this site has. The page itself is there only
        when nothing but home is above it: a longer way ends at its parent, the heading right below says the rest."""
        if self.place == "home":
            return []
        above, place = [], self.place
        while place in PARENTS:
            place = next((t for t in PARENTS[place] if self.href({"kind": "template", "template": t})), None)
            if place is None:
                break
            above.insert(0, {"label": self.ui(f"crumb_{place}"), "href": self.href({"kind": "template", "template": place})[0]})
        if self.made:
            above += [{"label": self.text(name), "href": self.internal(path)} for name, path in self.made.above]
        first = [{"label": self.ui("home"), "href": self.home}] if self.home else []
        return [*first, *(above or [{"label": self.title, "href": None}])]

    def lit_tab(self, tabs) -> str | None:
        """The id of the tab lit on this page: the shell's own choice, else the tab that leads here, else
        the one this kind of page belongs to (a category under the shop)."""
        targets = {t["id"]: (t.get("link") or {}).get("to") or {} for t in tabs or []}
        if self.shell.get("tab") in targets:
            return self.shell["tab"]
        here = next((i for i, to in targets.items() if self.is_current((self.href(to) or (None,))[0])), None)
        family = TABS.get(self.place)
        return here or next((i for i, to in targets.items() if family and to.get("template") == family), None)

    def other_languages(self) -> list[dict]:
        from .lang_switch import switch_href
        return [{"code": lang, "dir": direction(lang), "name": LANGUAGE_NAMES.get(lang, lang),
                 "short": "ع" if lang == "ar" else lang.upper(),
                 "href": switch_href(self.here, lang, self.default, self.path, prefixed=self.prefixed)}
                for lang in self.languages if lang != self.lang]


# ---- Sections ---------------------------------------------------------------------------------

def _normal(kind, value):
    """A stored value as a template reads it: lists as items with every declared field (None when
    missing), so a template never meets a missing key."""
    if isinstance(kind, List):
        if not isinstance(value, list):
            return []
        return [{"id": it.get("id"), **{k: _normal(sub, it.get(k)) for k, sub in kind.item.items()}}
                for it in value if isinstance(it, dict)]
    return value


def _headings(t: SectionType, has_h1: bool) -> dict[str, str]:
    """The heading tags this section draws with: as declared, one level up in the h1 section."""
    out = {}
    for path, tag in t.headings.items():
        level = int(tag[1]) - (1 if has_h1 else 0)
        out[path] = f"h{max(1, level)}"
    return out


def _draws_title(t: SectionType, v: Variant, section: dict, page: PageRender) -> bool:
    return "title" in v.renders and "title" in t.headings and (
        page.shown((section.get("content") or {}).get("title")) or (t.title_from_page and bool(page.title)))


@dataclass
class _Section:
    type: SectionType
    section: dict
    variant: Variant
    phone: Variant | None


def _prepare(section, types: Mapping[str, SectionType], page: PageRender) -> _Section | None:
    """The section as it will be drawn on this page, or None when it is not drawn at all: its type
    is not offered (a module switched off), it is not in this language, or it cannot be upgraded."""
    if not isinstance(section, dict):
        return None
    t = types.get(section.get("type"))
    if t is None:
        return None
    if section.get("type_version") != t.version:
        try:
            section = upgrade_section(t, section)
        except (UpgradeError, KeyError, TypeError, ValueError) as err:
            log.warning("section %s cannot be upgraded: %s", section.get("id"), err)
            return None
    languages = section.get("languages")
    if isinstance(languages, list) and page.lang not in languages:
        return None
    v = live_variant(t, section.get("variant"))
    if v is None:
        return None
    phone = live_variant(t, section.get("variant_phone")) if section.get("variant_phone") else None
    if phone is not None and (not phone.phone_alternative or phone.id == v.id):
        phone = None
    return _Section(t, section, v, phone)


def _draw_variant(s: _Section, v: Variant, page: PageRender, *, uid: str, has_h1: bool) -> str:
    t, section = s.type, s.section
    stored = section.get("content") if isinstance(section.get("content"), dict) else {}
    content = {}
    for key, kind in t.content.items():
        value = _normal(kind, stored.get(key)) if key in v.renders else None
        if isinstance(kind, List) and value:
            cap = v.capacity(key)
            value = value[:cap] if cap else value
        content[key] = value
    if t.title_from_page and "title" in v.renders and not page.shown(content.get("title")):
        content["title"] = page.title
    settings = {k: None for k in t.settings}
    settings.update(t.settings_defaults())
    settings.update({k: val for k, val in (section.get("settings") or {}).items() if k in t.settings})
    sheet = _stylesheet(t)
    if sheet and sheet not in page.css:
        page.css.append(sheet)
    page.runtime.update(v.runtime)
    template = environment().get_template(str(t.folder / f"{v.id}.html"))
    return template.render(
        P=page, c=content, h=_headings(t, has_h1), ids={"base": uid, "title": uid + "-title"},
        s={"id": section["id"], "type": t.id, "variant": v.id, "settings": settings,
           "data": page.data.get(section["id"], {})})


# Pages that are a form: the browser scrolls them itself (`smooth-scroll`), like any page with a form section.
_FORMS = {"cart", "checkout", "order", "booking", "track", "ticket", "account"}
# The slots the runtime's `motion` module plays; the others are the stylesheet's alone.
_RUNTIME_MOTION = ("entrance", "scroll", "pointer")


def _motion(s: _Section, page: PageRender) -> dict[str, str]:
    """What moves in this section (D9): slot → preset, or `none`. A choice this variant doesn't allow is the theme's."""
    if page.still:
        return dict.fromkeys(s.variant.motion.slots, "none")
    stored = s.section.get("motion") if isinstance(s.section.get("motion"), dict) else {}
    out = {}
    for slot, presets in s.variant.motion.slots.items():
        chosen = stored.get(slot)
        if chosen not in (*presets, "off"):
            chosen = themes.motion_of(page.personality, slot, presets)
        out[slot] = "none" if chosen == "off" else chosen
    return out


def draw_section(s: _Section, page: PageRender, *, has_h1: bool = False) -> str:
    sid = s.section["id"]
    show_on = s.section.get("show_on") or ["phone", "computer"]
    surface = (s.section.get("settings") or {}).get("surface") or s.type.settings_defaults().get("surface")
    classes = ["mz-s", f"mz-s--{s.type.id}", f"mz-v--{s.variant.id}"]
    if surface:
        classes.append(f"mz-surface-{surface}")
    room = (s.section.get("settings") or {}).get("spacing")
    if room in ("s", "m") and "spacing" in s.type.settings:
        classes.append(f"mz-room-{room}")
    if show_on == ["phone"]:
        classes.append("mz-only-phone")
    elif show_on == ["computer"]:
        classes.append("mz-only-computer")
    inner = _draw_variant(s, s.variant, page, uid=sid, has_h1=has_h1)
    if s.phone is not None:
        inner = (f'<div class="mz-v-computer">{inner}</div><div class="mz-v-phone">'
                 f'{_draw_variant(s, s.phone, page, uid=sid + "-p", has_h1=has_h1)}</div>')
    elif not inner.strip():  # nothing to say (contact details with none switched on): no empty band either
        return ""
    attrs = [f'id="{escape(sid)}"', f'class="{escape(" ".join(classes))}"',
             f'data-mz-type="{escape(s.type.id)}"', f'data-mz-variant="{escape(s.variant.id)}"']
    if _draws_title(s.type, s.variant, s.section, page):
        attrs.append(f'aria-labelledby="{escape(sid)}-title"')
    motion = _motion(s, page)
    if motion:
        attrs.append(f'data-mz-motion="{escape(" ".join(f"{slot}:{preset}" for slot, preset in motion.items()))}"')
        if any(motion.get(slot, "none") != "none" for slot in _RUNTIME_MOTION):
            page.runtime.add("motion")
    return f"<section {' '.join(attrs)}>{inner}</section>"


def _plain_text(markup: str) -> str:
    return _SPACE.sub(" ", _TAG.sub(" ", markup)).strip()


def _description(sections: list[_Section], page: PageRender) -> str:
    """The first words of the page's own copy, for search results and shares."""
    for s in sections:
        stored = s.section.get("content") or {}
        for key in ("lead", "body", "items"):
            value = stored.get(key)
            if key == "items" and isinstance(value, list) and value:
                value = value[0].get("a") if isinstance(value[0], dict) else None
            found = page.pick(value, rich=True)
            if found:
                text = _plain_text(found[0])
                return text if len(text) <= DESCRIPTION_MAX else text[:DESCRIPTION_MAX - 1].rsplit(" ", 1)[0] + "…"
    return ""


_DOCUMENT = (
    '<!doctype html>\n<html lang="{lang}" dir="{dir}"{runtime}>\n<head>\n<meta charset="utf-8">\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{title}</title>\n{head}'
    '{styles}{scripts}</head>\n<body class="mz-site mz-theme-{theme}">\n'
    '<a class="mz-skip" href="#mz-main">{skip}</a>\n{header}\n<main id="mz-main" tabindex="-1">{h1}{main}</main>\n'
    '{footer}{phone}{overlays}</body>\n</html>\n')


def _cart_said(page: PageRender) -> str:
    """What became of an add to the cart, on the page a browser without script came back to."""
    words = {"added": "toast_added", "stock": "cart_stock", "price": "cart_price", "prescription": "by_prescription"}.get(page.cart_said or "")
    to = page.action("cart")
    if not words or to is None:
        return ""
    return str(Markup('<p class="mz-wrap mz-said" role="status">{} <a href="{}">{}</a></p>').format(page.ui(words), to["href"], to["label"]))


def _logo_sizes(facts) -> str:
    """The logo's drawn width: 2.25rem high (`.mz-brand img`), as wide as its proportions make it."""
    if not facts or not facts.get("height"):
        return "36px"
    return f"{max(1, round(36 * facts['width'] / facts['height']))}px"


def _fallback_header(site: dict, page: PageRender, home: str | None) -> str:
    """The header while a site has no header group yet: its name or logo, and its languages."""
    from .lang_switch import switch_href

    identity = site.get("identity") if isinstance(site.get("identity"), dict) else {}
    logo = page.media_file(identity.get("logo"))
    name = page.text(identity.get("name"))
    brand = (page.image(identity["logo"], alt=page.plain(identity.get("name")), base="", lazy=False,
                        sizes=_logo_sizes(page.media.get(logo))) if logo else name)
    if not brand:
        brand_html = Markup("<span></span>")  # keeps the languages at the end of the bar
    elif home is not None:
        brand_html = Markup('<a class="mz-brand" href="{}">{}</a>').format(home, brand)
    else:
        brand_html = Markup('<span class="mz-brand">{}</span>').format(brand)
    links = []
    for lang in page.languages:
        if lang == page.lang:
            continue
        href = switch_href(page.here, lang, page.default, page.path, prefixed=page.prefixed)
        links.append(Markup('<a href="{}" hreflang="{}" lang="{}" dir="{}">{}</a>').format(
            href, lang, lang, direction(lang), LANGUAGE_NAMES.get(lang, lang)))
    nav = (Markup('<nav class="mz-langs" aria-label="{}">{}</nav>').format(page.ui("languages"), Markup("").join(links))
           if links else Markup(""))
    return str(Markup('<header class="mz-g mz-g--header"><div class="mz-g mz-g--plain"><div class="mz-wrap mz-bar">{}{}</div></div></header>')
               .format(brand_html, nav))


def _group(name: str, doc, types, page: PageRender, keep: Callable[[SectionType], bool] | None = None) -> str:
    """One of the site's groups (D6). `keep`: only the sections of these types."""
    sections = [s for s in (_prepare(x, types, page) for x in (doc or {}).get("sections") or [])
                if s and (keep is None or keep(s.type))]
    for s in sections:
        if s.type.variant_from:  # the phone shell picks it for each kind of page
            s.variant = live_variant(s.type, page.shell.get(s.type.variant_from)) or s.variant
    if not sections:
        return ""
    tag = {"header": "header", "footer": "footer"}.get(name, "div")
    return f'<{tag} class="mz-g mz-g--{name}">' + "".join(draw_section(s, page) for s in sections) + f"</{tag}>"


def render_page(doc: dict, page: PageRender, *, types: Mapping[str, SectionType], title: dict | None = None,
                site: dict | None = None, groups: Mapping[str, dict] | None = None, canonical: str | None = None,
                home: str | None = None, indexable: bool = False, caption: Callable[[dict], str] | None = None) -> str:
    """The whole HTML document for one schema-2 page, template or group in `page.lang`.
    `indexable`: «يظهر في جوجل» is on for this site and page (the visitor route decides, as it
    does for schema-1 pages); otherwise the page says noindex. `caption` (the variant gallery):
    markup drawn before each section, from the stored section; no section then holds the h1."""
    site = site if isinstance(site, dict) else {}
    groups = groups or {}
    chosen = site["theme"] if isinstance(site.get("theme"), dict) else {}
    theme_id = themes.known(chosen.get("id"))
    page.still = chosen.get("reduce_motion") is True
    theme = themes.customised(theme_id, chosen.get("overrides"), page.workspace, page.still)
    page.personality, page.light_surfaces = theme["motion"]["personality"], themes.light_surfaces(theme)
    sections = [s for s in (_prepare(x, types, page) for x in doc.get("sections") or []) if s]
    owner = None
    if caption is None and doc.get("kind") == "template":
        core = TEMPLATES.get(doc.get("template"))
        owner = next((s for s in sections if s.type.id == core), None)
    elif caption is None and sections:
        owner = sections[0]

    identity = site.get("identity") if isinstance(site.get("identity"), dict) else {}
    page.identity, page.home = identity, home
    page.menus = site.get("menus") if isinstance(site.get("menus"), dict) else {}
    page.shell = shell_for(page.place, site.get("shell") if isinstance(site.get("shell"), dict) else None)
    page_title = page.plain(title) or page.plain(identity.get("name"))
    page.title = page_title
    page.share_url = page.address(canonical, page.lang) if canonical else ""
    site_name = page.plain(identity.get("name"))
    h1_owner = owner if owner is not None and _draws_title(owner.type, owner.variant, owner.section, page) else None
    drawn = {id(s): draw_section(s, page, has_h1=s is h1_owner) for s in sections}
    if h1_owner is not None and not drawn[id(h1_owner)]:  # it had no records to show
        h1_owner = None
    main = _cart_said(page) + "".join((caption(s.section) if caption else "") + drawn[id(s)] for s in sections)
    h1 = "" if h1_owner is not None else str(Markup('<h1 class="mz-sr">{}</h1>').format(page_title))
    drawers = [_prepare(x, types, page) for x in (groups.get("overlays") or {}).get("sections") or []]
    page.drawers = frozenset(s.variant.id for s in drawers if s and s.type.id == "nav-drawer")
    header = _group("header", groups.get("header"), types, page) or _fallback_header(site, page, home)
    # The phone's app bar is the page's header there, so it sits in the same <header>; its other bars come after the page.
    app_bar = _group("phone", groups.get("phone"), types, page, lambda t: t.id == "phone-app-bar")
    header = header.removesuffix("</header>") + app_bar + "</header>"
    parts = {name: _group(name, groups.get(name), types, page) for name in ("footer", "overlays")}
    parts["phone"] = _group("phone", groups.get("phone"), types, page, lambda t: t.id != "phone-app-bar")

    head = []
    from .render import INDEX_ROBOTS
    head.append(Markup('<meta name="robots" content="{}">\n').format(INDEX_ROBOTS if indexable else "noindex"))
    description = (page.made.description if page.made else "") or _description(sections, page)
    if description:
        head.append(Markup('<meta name="description" content="{}">\n').format(description))
    if canonical:
        # `canonical` is the default language's address; each language is its own page.
        def in_lang(lang):
            return page.address(canonical, lang)
        head.append(Markup('<link rel="canonical" href="{}">\n').format(in_lang(page.lang)))
        if len(page.languages) > 1:
            head += [Markup('<link rel="alternate" hreflang="{}" href="{}">\n').format(lang, in_lang(lang))
                     for lang in page.languages]
            head.append(Markup('<link rel="alternate" hreflang="x-default" href="{}">\n').format(canonical))
        head.append(Markup('<meta property="og:url" content="{}">\n').format(in_lang(page.lang)))
    icon = page.media_file(identity.get("icon"))
    if icon:
        head.append(Markup('<link rel="icon" href="{}">\n').format(icon))
    full_title = page_title if not site_name or site_name == page_title else f"{page_title} · {site_name}"
    head.append(Markup('<meta property="og:type" content="website">\n<meta property="og:title" content="{}">\n')
                .format(full_title))
    if description:
        head.append(Markup('<meta property="og:description" content="{}">\n').format(description))
    if canonical and page.made and page.media_file({"file": page.made.photo}):
        host = "{0.scheme}://{0.netloc}".format(urlsplit(canonical))
        head.append(Markup('<meta property="og:image" content="{}">\n').format(host + page.made.photo))
    if site_name:
        head.append(Markup('<meta property="og:site_name" content="{}">\n').format(site_name))
    # Critical CSS stays inline: the font faces, so the fonts start loading with the page.
    fonts = "".join(f'<link rel="preload" as="font" type="font/woff2" href="{url}" crossorigin>\n'
                    for url in themes.preloads(theme, page.lang))
    def linked(*urls):
        return "".join(str(Markup('<link rel="stylesheet" href="{}">\n').format(url)) for url in urls if url)
    # A theme as it ships is one file every shop shares; with the owner's own on top it is this site's alone.
    own = "" if theme is themes.themes()[theme_id] else "<style>" + themes.stylesheet(theme) + "</style>\n"
    styles = (fonts + "<style>" + themes.faces(theme) + "</style>\n" + linked(stylesheet_url("base"))
              + (own or linked(stylesheet_url(f"theme-{theme_id}"))) + linked(*page.css))
    if page.editor:
        page.runtime.add("editor-bridge")
    elif caption is None:
        page.runtime.add("nav")
        if theme["motion"].get("smooth_scroll") and page.place not in _FORMS and all(s.type.id != "form" for s in sections):
            page.runtime.add("smooth-scroll")
    runtime = f' data-mz-runtime="{escape(" ".join(sorted(page.runtime)))}"' if page.runtime else ""
    if page.editor:
        runtime += f' data-mz-editor="{escape(page.editor)}" data-mz-draft="{page.draft}"'
    return _DOCUMENT.format(
        lang=escape(page.lang), dir=direction(page.lang), runtime=runtime, title=escape(full_title),
        head="".join(head), styles=styles, scripts=scripts(page.runtime), theme=theme_id,
        skip=escape(page.ui("skip")), header=header, h1=h1, main=main, **parts)


# ---- Data -----------------------------------------------------------------------------------

async def resolve_data(runtime, context, sections, link_base: str = "") -> dict[str, dict[str, list[dict]]]:
    """Each section's `data` bindings read through the module providers (D19): section id →
    slot → rows. `query` reads the source's own order, `pick` the owner's ids in the owner's
    order; `route` and `context` bindings arrive with the record templates (PLAN M2). A source
    that is not offered (its module switched off) leaves its slot empty."""
    from app.framework.storefront_runtime import SourceUnavailable

    out: dict[str, dict[str, list[dict]]] = {}
    for section in sections:
        data = section.get("data") if isinstance(section, dict) else None
        for slot, binding in (data or {}).items():
            rows: list[dict] = []
            module, _, source = str(binding.get("source", "")).partition(".")
            mode = binding.get("mode")
            if mode in ("query", "pick"):
                try:
                    declared = runtime.declaration(context, module, source)
                    limit = declared["max_items"]
                    if mode == "pick":
                        ids = tuple(i for i in binding.get("ids") or () if isinstance(i, str))
                        items = await runtime.items(context, module, source, limit, ids) if ids else ()
                    else:
                        items = await runtime.items(context, module, source, min(binding.get("limit") or limit, limit))
                    links = await runtime.item_links(context, module, source, items)
                except SourceUnavailable as err:
                    log.info("section %s slot %s: %s", section.get("id"), slot, err)
                    items, links = (), {}
                for item in items:
                    target = links.get(item.key)
                    href = None
                    if isinstance(target, str) and target:
                        href = link_base.rstrip("/") + (target if target.startswith("/") else "/" + target)
                    rows.append({"key": item.key, **dict(item.values), "href": href})
                if mode == "pick":
                    by_key = {r["key"]: r for r in rows}
                    rows = [by_key[k] for k in binding.get("ids") or [] if k in by_key]
            out.setdefault(section["id"], {})[slot] = rows
    return out


def record_links(*documents) -> dict[str, list[str]]:
    """Source -> the ids of its records that a link of these documents leads to."""
    wanted: dict[str, dict[str, None]] = {}
    stack = list(documents)
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            if value.get("kind") == "record" and isinstance(value.get("source"), str) and isinstance(value.get("id"), str):
                wanted.setdefault(value["source"], {})[value["id"]] = None
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)
    return {source: list(ids) for source, ids in wanted.items()}


async def record_paths(runtime, context, wanted: Mapping[str, list[str]]) -> dict[tuple[str, str], str]:
    """(source, record id) -> its address in this site. A record the site no longer shows, or that has no address of its
    own, is left out, and its link isn't drawn."""
    from app.framework.storefront_runtime import SourceUnavailable

    out: dict[tuple[str, str], str] = {}
    for source, ids in wanted.items():
        module, _, name = source.partition(".")
        try:
            most = runtime.declaration(context, module, name)["max_items"]
            for start in range(0, len(ids), most):
                items = await runtime.items(context, module, name, most, tuple(ids[start:start + most]))
                for key, path in (await runtime.item_links(context, module, name, items)).items():
                    out[source, key] = path if path.startswith("/") else "/" + path
        except SourceUnavailable as err:
            log.info("links to %s: %s", source, err)
    return out


def media_files(*documents) -> set[str]:
    """Every uploaded file the documents name: a media field's file and its per-language files."""
    out: set[str] = set()
    stack = list(documents)
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)
        elif isinstance(value, str) and UPLOAD.match(value) and ".." not in value:
            out.add(value)
    return out


async def media_facts(db, tenant_id, files) -> dict[str, dict]:
    """What the media pipeline knows of these files (`site_media`, PLAN M1-08a): file → width,
    height, focal point, widths and the original's size in bytes. A file it never saw (an older
    upload) is left out."""
    from sqlalchemy import text

    if not files:
        return {}
    rows = (await db.execute(text(
        "SELECT m.url, m.width, m.height, m.focal_x, m.focal_y, m.widths, f.size FROM site_media m"
        " JOIN workspace_files f ON f.id = m.file_id AND f.tenant_id = m.tenant_id"
        " WHERE m.tenant_id = :t AND m.url = ANY(:u)"
    ), {"t": tenant_id, "u": sorted(files)})).all()
    return {r.url: {"width": r.width, "height": r.height, "focal": [r.focal_x, r.focal_y], "widths": r.widths,
                    "size": r.size}
            for r in rows}


async def workspace_seeds(db, site) -> dict[str, str]:
    """The workspace's colours as a theme's seeds, for a site that follows them (D8); {} for the rest."""
    theme = site.get("theme") if isinstance(site, dict) else None
    if not isinstance(theme, dict) or (theme.get("overrides") or {}).get("workspace_colors") is not True:
        return {}
    from .service import workspace_theme_base
    light = ((await workspace_theme_base(db)).get("colors") or {}).get("light") or {}
    return {seed: light[token] for seed, token in (("primary", "primary"), ("ink", "dark"), ("background", "background"))
            if light.get(token)}


def has_data_bindings(doc) -> bool:
    """Whether a schema-2 document reads ERP records anywhere."""
    return is_schema2(doc) and any(isinstance(s, dict) and s.get("data") for s in doc.get("sections") or [])


# ---- A visitor's page -------------------------------------------------------------------------

def _mark(rows) -> str:
    """The same for the same documents, and another once any of them is changed."""
    told = [[str(r.id), r.slug, r.titles, r.published_tree] for r in sorted(rows, key=lambda r: str(r.id))]
    return hashlib.sha256(json.dumps(told, sort_keys=True, default=str).encode()).hexdigest()[:16]


async def public_html(db, *, tenant_id, page_row, lang: str | None, link_base: str, path: str,
                      canonical: str | None, contacts: Mapping[str, str] | None = None,
                      served: set[str] | None = None, allow_data: bool = False, allow_frame_data: bool | None = None,
                      indexable: bool = False, here: str | None = None, prefixed: bool = False,
                      counts: Mapping[str, int] | None = None, details: Mapping | None = None,
                      form_base: str | None = None, cart_base: str | None = None, cart_said: str | None = None,
                      country: str | None = None,
                      forms: Mapping[str, form_posts.State] | None = None, made: Made | None = None, tried=None, rows=None,
                      editor: str | None = None) -> str:
    """A published schema-2 page for an anonymous visitor: the site document, the groups and the
    page map as published, the page drawn in the requested language when the site has it.
    `served`: the page paths a visitor can open on this host; links to other pages are not drawn.
    `allow_data`: whether this page may read the shop's records. `allow_frame_data`: whether what every page
    wears (the groups: the categories in the header) may, on a page that reads none itself; as the page when not said.
    `counts`: the visitor's own numbers for the header's badges ({"cart": 2}). `details`: what the
    shop shows of its business profile, where the site has none of its own. `form_base`, `cart_base`, `cart_said`, `country` and
    `forms`: see PageRender. `made`: the page is one nobody saved. `tried`: the site document and groups of a try-out
    (tryout.Tried), which nobody saved either. `rows` and `editor`: the site's documents as their drafts have them, for the
    editor's preview (preview.py)."""
    from sqlalchemy import text

    from app.framework.activation import get_active_modules

    from .sections import registry

    if rows is None:
        rows = (await db.execute(text(
            "SELECT id, kind, template, slug, is_home, published_tree FROM site_pages"
            " WHERE tenant_id = :t AND kind <> 'template' AND status = 'published' AND published_tree IS NOT NULL"
        ), {"t": tenant_id})).all()
    details = details or {}
    site = shop_details.with_identity(tried.site if tried else next((r.published_tree for r in rows if r.kind == "site"), None), details)
    groups = tried.groups if tried else {r.template: r.published_tree for r in rows if r.kind == "group"}
    served = served if served is not None else {r.slug for r in rows if r.kind == "page"}
    pages = {str(r.id): ("" if r.is_home else r.slug) for r in rows if r.kind == "page" and r.slug in served}
    home_slug = next((r.slug for r in rows if r.kind == "page" and r.is_home), None)
    has_home = home_slug in served
    titles = page_row.titles if isinstance(page_row.titles, dict) else {}
    languages = made.languages if made else languages_of(site) or tuple(k for k in titles if isinstance(k, str)) or ("ar",)
    chosen = lang if lang in languages else languages[0]
    types = registry().available(await get_active_modules(db))
    page = PageRender(lang=chosen, languages=languages, link_base=link_base, path=path, here=here, pages=pages,
                      served=frozenset(served), contacts=dict(contacts or {}), prefixed=prefixed, details=details,
                      counts=dict(counts or {}), form_base=form_base, cart_base=cart_base, cart_said=cart_said,
                      country=country, editor=editor, draft=_mark(rows) if editor else "",
                      forms=dict(forms or {}), made=made,
                      place=place_of(page_row.slug, page_row.slug == home_slug))
    doc = page_row.published_tree
    readers = [*((doc,) if allow_data else ()), *((site, *groups.values()) if (allow_data if allow_frame_data is None else allow_frame_data) else ())]
    bound = [d for d in readers if has_data_bindings(d)]
    linked = record_links(*readers)
    if chosen in ("ar", "en") and (bound or linked):
        from app.framework.storefront_runtime import SourceContext

        from .storefront.registry import collection_registry
        context = SourceContext(tenant_id, chosen, frozenset(await get_active_modules(db)), audience="public")
        runtime = collection_registry(db, link_products=True)
        if linked:
            paths = await record_paths(runtime, context, linked)
            page.record_href = lambda source, key: page.internal(paths[source, key]) if (source, key) in paths else None
        page.data = await resolve_data(runtime, context, [s for d in bound for s in d["sections"]])
        for row in (r for slots in page.data.values() for rows in slots.values() for r in rows if r["href"]):
            row["href"] = page.internal(row["href"])
    page.media = await media_facts(db, tenant_id, media_files(doc, site, *groups.values(), page.data))
    page.workspace = await workspace_seeds(db, site)
    home = page.internal("/") if has_home else None
    return render_page(doc, page, types=types, title=titles, site=site, groups=groups, canonical=canonical, home=home,
                       indexable=indexable)
