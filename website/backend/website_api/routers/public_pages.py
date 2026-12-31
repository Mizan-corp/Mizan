"""Anonymous read-only visitor pages (visitor runtime V1).

Design: docs/visitor-runtime-boundary-proposal.md + docs/visitor-runtime-v1-milestone.md.
Default disabled twice over: the server must be configured with PUBLIC_SITE_HOST
(the registered domain this deployment answers for), AND an enabled
site_activation row must exist for the exact (host, slug, page_path) triple.
Published trees only; consent and module activation are re-read on every
request; nothing is cached. Header search (?q= on collection pages, filtered
only over the disclosed heading field) and the separate forms router ship
under the same consent gates; no accounts, cart, tracking or checkout here.

Synthetic scope (allow_connected_data=false, the approved first exposure):
trees with ANY data binding/provider node (bindings/card/repeat) are refused,
every absolute URL in content must target the activation host itself, and the
theme comes from the activation row's own synthetic chrome - the tenant's
shared site_settings (business profile fields) are never read. The
private-preview consent (inventory_website_cards_v0) is not public-audience
consent and is never consulted on this route.
"""
import hmac
import logging
import re
import time
import uuid
from types import SimpleNamespace
from html import escape as html_escape
from urllib.parse import parse_qsl, quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import client_ip
from app.core.config import settings
from app.core.ratelimit import BoundedHits
from app.db.base import get_db
from app.framework.manifest import PAGE_LANGUAGE, PAGE_NODE_ID
from app.framework.activation import get_active_modules
from app.framework.storefront_runtime import (SourceContext, SourceUnavailable, ProjectionInvalid,
                                              RouteRecordUnavailable)
from app.platform.settings import countries
from app.platform.site import module_pages
from app.platform.site.addresses import Addresses, clean_path, encoded, is_clean
from app.platform.site.lang_switch import title_languages
from app.platform.site.outside_links import allowed_embed, allowed_outside, markup_images_off_site
from app.platform.site.visitor_session import read_visitor
from app.platform.tenancy.context import bind_tenant, bound_tenant_id, current_tenant_id

from .. import ratelimit
from ..limits import TooMany, until_next
from ..plain import NothingHere
from ..site_closed import CLOSED_SQL, refuse_if_closed

router = APIRouter(tags=["Public site pages"])

_HOST_RE = re.compile(r"[a-z0-9][a-z0-9.-]{0,252}")
_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")
_ABS_URL_RE = re.compile(r"^(https?://|mailto:|tel:)", re.IGNORECASE)
_BOUND_KEYS = ("bindings", "card", "repeat")

# Anonymous rate limit: fixed window per (client address, host), counted in
# site_rate_hits like the other public routes (docs/anonymous-rate-limits.md);
# the bounded in-memory store is only the fallback while the database is down.
# Page views get a generous limit: Egyptian mobile carriers put many visitors behind
# one address, and Cloudflare already absorbs floods. Forms, sign-in and checkout
# keep their own, stricter limits.
_RATE_WINDOW_SECONDS = 60
_RATE_MAX_REQUESTS = 300
_rate_hits = BoundedHits()

def _csp(images: str) -> str:
    """The public pages' Content-Security-Policy (ADR-021 D10).

    Scripts are the runtime's files from the site's own host (/_m/, runtime_files.py): no inline
    script, no eval. Styles are hashed files there too, and inline for the critical CSS, focal
    points and schema-1 pages' theme blocks. Fonts are self-hosted (/site/assets/fonts); the only
    frames a page can carry are the allow-listed YouTube and Maps embeds. connect, media, worker and
    manifest are the site's own for the runtime's later modules (cart, search, beacon, video, PWA).
    The one console error on a live page is Cloudflare Web Analytics' beacon
    (static.cloudflareinsights.com/beacon.min.js), which Cloudflare's proxy adds to HTML on its
    own. Blocking it costs the site nothing; "no-transform" would stop the injection but also
    Cloudflare's brotli. Turn the analytics' automatic setup off in the Cloudflare dashboard
    instead of widening script-src. GA4 and Meta Pixel widen it only when the owner sets them
    (PLAN M1-19)."""
    return (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        f"img-src {images}; font-src 'self'; media-src 'self'; connect-src 'self'; "
        "frame-src https://www.youtube.com https://www.youtube-nocookie.com "
        "https://www.google.com https://maps.google.com; "
        "worker-src 'self'; manifest-src 'self'; "
        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    )


# Schema-1 pages (manifest trees) may show an image from any https address until they go (M1-38).
_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": _csp("'self' data: blob: https:"),
}
# Pages built from sections show uploads only, from the site's own host (assemble.media_file).
_SECTION_HEADERS = {**_HEADERS, "Content-Security-Policy": _csp("'self' data: blob:")}


_SLUG_SLOT = "{slug}"


def _host_pattern() -> tuple[str, str] | None:
    """(before, after) around the workspace slug in PUBLIC_SITE_HOST, or None
    when the setting names one literal host.

    The shape is configuration, never code: "{slug}-c.example.com",
    "site-{slug}.example.com", "{slug}.example.com" all work, and
    ".example.com" / "*.example.com" are shorthand for "{slug}.example.com".
    """
    value = (settings.PUBLIC_SITE_HOST or "").strip().lower()
    if not value:
        return None
    if _SLUG_SLOT not in value:
        if value.startswith("*."):
            value = value[1:]
        if not value.startswith("."):
            return None
        value = _SLUG_SLOT + value
    before, _, after = value.partition(_SLUG_SLOT)
    if _SLUG_SLOT in after or not _HOST_RE.fullmatch((before + "a" + after).replace("..", ".")):
        return None
    return before, after


def _configured_host() -> str | None:
    """The registered public host from trusted server configuration (env), not
    from any client header. Empty means the visitor route is disabled here.
    A per-workspace pattern is not one literal host: _workspace_label handles
    it, and this returns None."""
    host = (settings.PUBLIC_SITE_HOST or "").strip().lower()
    if _host_pattern() is not None:
        return None
    return host if host and _HOST_RE.fullmatch(host) else None


def _workspace_label(host: str | None) -> str | None:
    """The workspace slug carried by a per-workspace host, or None."""
    pattern = _host_pattern()
    if host is None or pattern is None:
        return None
    before, after = pattern
    if not host.startswith(before) or not host.endswith(after):
        return None
    label = host[len(before): len(host) - len(after)] if after else host[len(before):]
    return label if _SLUG_RE.fullmatch(label) else None


def _workspace_gate(host: str | None, slug: str) -> str | None:
    """The host boundary every anonymous visitor route shares.

    Literal PUBLIC_SITE_HOST: the host must equal it exactly, unchanged; returns
    None. Pattern PUBLIC_SITE_HOST: the host must match the pattern and the URL
    slug must be the workspace label; returns that label, so the activation
    lookup keys on the tenant.
    """
    configured = _configured_host()
    if configured is not None:
        if host is None or host != configured:
            raise _not_found()
        return None
    label = _workspace_label(host)
    if label is None or slug != label:
        raise _not_found()
    return label


def _public_host(request: Request) -> str | None:
    """Normalized exact host, or None when malformed. Ports, duplicates and
    odd encodings are rejected; client-supplied tenant hints
    (X-Forwarded-Host and friends) are never read."""
    return _normalized_host(request.headers.get("host"))


def _normalized_host(raw: str | None) -> str | None:
    host = (raw or "").strip().lower()
    if not host or "," in host or ":" in host or not _HOST_RE.fullmatch(host):
        return None
    return host


def _has_wishlist_block(node) -> bool:
    """True when the tree carries the account wishlist block (design D9)."""
    if isinstance(node, dict):
        if node.get("type") == "account_wishlist":
            return True
        return any(_has_wishlist_block(c) for c in (node.get("children") or []))
    return False


def _has_card_block(node) -> bool:
    """True when the tree carries a product card template. Card projection appends
    a save-for-later entry to every rendered card, and that entry is only live for
    a signed-in visitor, so those pages need the visitor resolved too."""
    if isinstance(node, dict):
        if node.get("type") == "card":
            return True
        return any(_has_card_block(c) for c in (node.get("children") or []))
    return False


def _has_orders_block(node) -> bool:
    """True when the tree carries the account orders block (design D7), the only
    block that needs the visitor's own orders read for it."""
    if isinstance(node, dict):
        if node.get("type") == "account_orders":
            return True
        return any(_has_orders_block(c) for c in (node.get("children") or []))
    return False


def _has_address_block(node) -> bool:
    """True when the tree carries the account address book (design D8), which is
    the only block that needs the visitor's saved addresses."""
    if isinstance(node, dict):
        if node.get("type") == "account_addresses":
            return True
        return any(_has_address_block(c) for c in (node.get("children") or []))
    return False


_SERVICE_KEY = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_ENQUIRY_REF = re.compile(r"ENQ-[0-9A-F]{10}")


def _has_request_block(node) -> bool:
    """True when the tree carries the service request form, which also needs each
    published service's opaque key to post."""
    if isinstance(node, dict):
        if node.get("type") == "service_request":
            return True
        return any(_has_request_block(c) for c in (node.get("children") or []))
    return False


def _has_services_block(node) -> bool:
    """True when the tree carries the services catalogue block: the only block that
    reads the Help Desk module's published offerings."""
    if isinstance(node, dict):
        if node.get("type") in ("services_catalog", "service_request"):
            return True
        return any(_has_services_block(c) for c in (node.get("children") or []))
    return False


async def _services_items(db, tenant_id, with_keys: bool = False, language: str = "en") -> dict:
    """The offerings this merchant published for the site, read through the Help
    Desk module's own consent-scoped collection provider - the same one the
    Studio's collection picker discovers, so the site can never show more than
    the merchant consented to. Nothing is read when the module is off or the
    publication selection is absent; an unreadable selection shows nothing.
    """
    from app.activities.general.modules.helpdesk.storefront.provider import helpdesk_providers
    from app.framework.activation import get_active_modules
    from app.framework.storefront_runtime import SourceContext, SourceUnavailable
    try:
        ctx = SourceContext(tenant_id, language, frozenset(await get_active_modules(db)),
                            audience="public")
        items = await helpdesk_providers(db)[0].read(ctx, 24)
    except (SourceUnavailable, ValueError):
        return {"items": []}
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        entry = {"name": item.get("name"),
                 "description": item.get("description"),
                 "starting_price": item.get("starting_price"), "price_kind": item.get("price_kind")}
        if with_keys:
            entry["key"] = item.get("item_key")
        out.append(entry)
    return {"items": out}


async def _services_off(db, tenant_id) -> bool:
    """«مش عايز أعرضها»: the owner publishes without his services (site/simple/service.py, hide_services)."""
    from app.platform.site.simple.service import SERVICES_OFF_KEY
    return await db.scalar(text("SELECT value FROM store_settings WHERE tenant_id = :t AND key = :k"),
                           {"t": tenant_id, "k": SERVICES_OFF_KEY}) == "true"


def _has_checkout_block(node) -> bool:
    """True when the tree carries the checkout block (design D8), the only block
    a signed-in visitor's default address is prefilled into."""
    if isinstance(node, dict):
        if node.get("type") == "checkout":
            return True
        return any(_has_checkout_block(c) for c in (node.get("children") or []))
    return False


async def _checkout_prefill(db, customer_id) -> dict | None:
    """The signed-in visitor's default address, as checkout field values.

    A prefill only ever fills the form: the posted values are still validated and
    copied onto the order, so editing or deleting the address later never changes
    an order (D8). No default address means no prefill at all.
    """
    row = (await db.execute(text(
        "SELECT recipient_name, phone_e164, address_text"
        " FROM site_customer_addresses WHERE tenant_id = :tid AND customer_id = :c AND is_default"
        " ORDER BY created_at NULLS LAST, id LIMIT 1"
    ), {"tid": bound_tenant_id(), "c": customer_id})).first()
    if row is None:
        return None
    prefill = {"name": row.recipient_name, "phone": row.phone_e164,
               "address": row.address_text}
    return prefill if all(isinstance(v, str) and v for v in prefill.values()) else None


def _has_account_block(node) -> bool:
    """Whether this tree carries the Account block at all: without it the visitor
    route does not read a session cookie or touch the sessions table."""
    if isinstance(node, dict):
        if node.get("type") == "account":
            return True
        return any(_has_account_block(c) for c in (node.get("children") or []))
    return False


def _rate_ok(key: str) -> bool:
    """The in-memory fallback, counted in the same fixed windows as site_rate_hits: one
    (window, count) pair per key, so the limit's size costs no memory."""
    window = int(time.time()) // _RATE_WINDOW_SECONDS
    started, count = _rate_hits.get(key, (window, 0))
    count = count if started == window else 0
    if count >= _RATE_MAX_REQUESTS:
        return False
    _rate_hits[key] = (window, count + 1)
    return True


async def _page_rate_ok(request: Request, host: str) -> bool:
    key = f"{client_ip(request)}:{host}"
    return await ratelimit.allow(f"page:{key}", _RATE_WINDOW_SECONDS, _RATE_MAX_REQUESTS,
                                 lambda: _rate_ok(key))


def _not_found() -> NothingHere:
    # One generic response for unknown host, unknown/disabled site, unknown,
    # draft or archived page: no existence oracle, no private reason.
    return NothingHere()


def _slow_down() -> TooMany:
    """A page view over the limit: 429 until the counting window ends, as a fixed page (limits.py). Search engines read 404
    as "gone" and 429 as "slow down". The limit is checked before any lookup, so the answer says
    nothing about which sites or pages exist."""
    return TooMany(None, None, until_next(_RATE_WINDOW_SECONDS))


logger = logging.getLogger(__name__)


def _unavailable() -> HTTPException:
    return HTTPException(503, "Unavailable")


# Visitor notice for a dynamic template route whose URL-selected record does
# not resolve. One generic wording for every cause (nonexistent, unconsented,
# revoked, unpublished): the gate itself cannot tell them apart, so the notice
# never becomes an existence oracle. Neutral styling; the only tenant data is
# the page's own published title, already public through the template URL.
_ROUTE_NOTICE = {
    "en": ("This item is not available", "It may have been removed or is no longer shared."),
    "ar": ("الصفحة دي مش متاحة", "يمكن تكون اتشالت أو مبقتش على الموقع."),
}
_ROUTE_NOTICE_BACK = {"en": "Back to the shop", "ar": "ارجع للمتجر"}

# A product address that answers nothing (never existed, or the owner switched
# «يظهر في الموقع» off). Nothing in it comes from the product: the visitor already typed
# the address, and the page adds only the ways on into the site.
_PRODUCT_NOTICE = {
    "en": ("This product is not available right now", "You can find other products in the shop."),
    "ar": ("المنتج ده مش متاح دلوقتي", "تقدر تلاقي منتجات تانية في المتجر."),
}
_PRODUCT_NOTICE_SHOP = {"en": "Browse the shop", "ar": "تصفّح المتجر"}
_PRODUCT_NOTICE_CATEGORY = {"en": "More from this category", "ar": "منتجات من نفس الفئة"}

# A site address no published page answers on (/site/<slug>/about).
_PAGE_NOTICE = {
    "en": ("This page doesn't exist", "The address may have changed, or the page was removed."),
    "ar": ("الصفحة دي مش موجودة", "ممكن يكون العنوان اتغيّر أو الصفحة اتشالت."),
}
_PAGE_NOTICE_HOME = {"en": "Go to the home page", "ar": "الرجوع للصفحة الرئيسية"}


def _route_notice_document(titles, lang_override: str | None, theme: dict | None,
                           link_base: str, back: bool, *, wording: dict | None = None,
                           links: list | None = None, own_title: bool = False, prefixed: bool = False,
                           categories: dict | None = None, icon: str = "Search") -> str:
    """The missing-record notice inside the site's own header and footer.

    It used to be a standalone bare page: a visitor who followed an old or wrong
    product address lost the site's navigation, logo and footer exactly when they needed
    a way back into the shop. This renders the same wording as an ordinary site page,
    through the activation's theme snapshot like every other public page, and keeps the
    visitor's language on every link (render._site_link). Still noindex, still a 404.

    `titles` only decides the languages (and, unless `own_title`, the document title).
    `wording` is {lang: (heading, text)}; `links` is [(labels per language, root-relative
    href)], the first one primary. Without `links`, `back` adds the one link home. The storefront
    notice offers the site's search with the `Search` icon only.
    """
    from app.platform.site.render import readable_categories, render_document
    titles = titles if isinstance(titles, dict) else {}
    wording = wording or _ROUTE_NOTICE
    languages = [k for k in titles.keys() if isinstance(k, str) and k] or ["en"]
    lang = _page_language(titles, lang_override)
    default_lang = _page_language(titles, None)
    notice_lang = lang if lang in wording else "en"
    heading, subtext = wording[notice_lang]
    title = None if own_title else titles.get(lang)
    if not isinstance(title, str) or not title:
        title = heading
    copy = [{"id": "n_notice000head", "type": "heading", "settings": {"desktop": {"level": 1, "size": "m"}},
             "content": {lang: {"text": heading}}},
            {"id": "n_notice000text", "type": "text", "settings": {},
             "content": {lang: {"html": f"<p>{html_escape(subtext)}</p>"}}}]
    if links is None:
        links = [(_ROUTE_NOTICE_BACK, "/")] if back else []
    for index, (labels, href) in enumerate(links):
        copy.append({"id": "n_notice000back" if index == 0 else f"n_notice000link{index}", "type": "button",
                     "settings": {"desktop": {"style": "primary" if index == 0 else "secondary"}},
                     "content": {lang: {"label": labels[notice_lang], "href": href}}})
    from app.platform.site.render import storefront_of
    if storefront_of(theme) is not None:
        # The storefront notice (ADR-020 D7): one empty state that is the page's main heading,
        # the site search when the header has one, and the same ways on as buttons.
        state = {lang: {"title": heading, "text": subtext}}
        for index, (labels, href) in enumerate(links[:2]):
            key = "primary" if index == 0 else "secondary"
            state[lang][f"{key}_label"] = labels[notice_lang]
            state[lang][f"{key}_href"] = href
        copy = [{"id": "n_notice000empty", "type": "empty_state",
                 "settings": {"desktop": {"icon": icon, "search": icon == "Search"}}, "content": state}]
    tree = {"id": "n_notice000root", "type": "section", "settings": {}, "content": {}, "children": [
        {"id": "n_notice000cols", "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {},
         "children": [{"id": "n_notice0000col", "type": "column",
                       "settings": {"desktop": {"padding": "l", "align": "center"}}, "content": {},
                       "children": copy}]}]}
    meta = {"canonical": "", "titles": {lang: title}, "descriptions": {}, "languages": languages,
            "default_language": default_lang, "noindex": True, "prefixed": prefixed}
    with readable_categories(categories):
        return render_document(tree, meta, theme if isinstance(theme, dict) else None, lang=lang,
                               link_base=link_base, brand_href=(link_base or "/") if back else None, notice=True)


async def _function_page_path(db: AsyncSession, host: str, slug: str, tenant_id, block_type: str) -> str | None:
    """The address of this site's published page that carries `block_type` (the cart or
    the checkout), as a root-relative path the renderer prefixes with the site base, or
    None when the site has no such page a visitor can open.

    A page counts only when it is published AND publicly enabled for this host, the
    same activation row the visitor route itself requires, so a link built from this
    never leads to a 404. A page whose address is the block's own name wins; otherwise
    the first by address, so the answer is stable."""
    rows = (await db.execute(text(
        "SELECT slug FROM site_pages WHERE tenant_id = :t AND status = 'published'"
        " AND published_tree IS NOT NULL"
        " AND jsonb_path_exists(published_tree, CAST(:path AS jsonpath))"
        " ORDER BY (slug = :prefer) DESC, slug LIMIT 5"
    ), {"t": tenant_id, "path": f'$.** ? (@.type == "{block_type}")', "prefer": block_type})).scalars().all()
    for path in rows:
        if isinstance(path, str) and _SLUG_RE.fullmatch(path) and await _activation(db, host, slug, path) is not None:
            return f"/{path}"
    return None


async def _served_paths(db: AsyncSession, host: str, slug: str, tenant_id) -> set[str]:
    """The page paths this site serves on this host: the pages a link may lead to without a 404.
    Unbound platform lookup under the request-local bypass, like _activation."""
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    try:
        rows = (await db.execute(text(
            "SELECT page_path FROM site_activation"
            " WHERE host = :h AND slug = :s AND tenant_id = :t AND enabled IS TRUE"
        ), {"h": host, "s": slug, "t": tenant_id})).scalars().all()
    finally:
        await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))
    return {p for p in rows if isinstance(p, str)}


async def _served_pages(db: AsyncSession, host: str, slug: str, tenant_id) -> dict[str, bool]:
    """The same paths, each with whether that page may read the shop's records."""
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    try:
        rows = (await db.execute(text(
            "SELECT page_path, allow_connected_data FROM site_activation"
            " WHERE host = :h AND slug = :s AND tenant_id = :t AND enabled IS TRUE"
        ), {"h": host, "s": slug, "t": tenant_id})).all()
    finally:
        await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))
    return {r.page_path: bool(r.allow_connected_data) for r in rows}


async def _shop_categories(db: AsyncSession, host: str, slug: str, tenant_id, theme) -> list | None:
    """The shop's categories for a storefront site's header bar and footer (ADR-020 D3), as chrome
    links to the site's category page: only when the site opted in and its category page is
    published for this host. None otherwise. A header with bar links of its own still draws those;
    its links to a category take that category's English name from here (E1-06)."""
    from app.platform.site.render import storefront_of
    header = theme.get("header") if isinstance(theme, dict) and isinstance(theme.get("header"), dict) else {}
    own = [e for e in header.get("bar_links") or [] if isinstance(e, dict)]
    if storefront_of(theme) is None or (own and not any(
            str(e.get("href") or "").startswith("/category/c/") for e in own)):
        return None
    if await _activation(db, host, slug, "category") is None:
        return None
    from app.activities.general.modules.inventory.storefront import cards as inventory_cards
    ctx = SourceContext(tenant_id, "ar", frozenset(await get_active_modules(db)), audience="public")
    if "inventory" not in ctx.active_modules:
        return None
    try:
        rows = await inventory_cards.site_categories(db, ctx)
    except SourceUnavailable:
        return None
    return inventory_cards.category_links(rows)


def _reads_url_record(tree) -> bool:
    """Whether a page is a template that renders the record its address names
    (a product page, a category page): opened at its bare address it has nothing to show."""
    from app.platform.site import service
    refs = service.route_references(tree)
    return bool(refs.get("p") or refs.get("c"))


async def _template_free_page(db: AsyncSession, host: str, slug: str, tenant_id, where: str,
                              prefer: str, want_route: str | None) -> str | None:
    """The first published, publicly enabled page matching `where`, `prefer` by address
    first, then by address. `want_route` "c" asks for a category template; None asks for a
    page that reads no URL record (a template is never the place to send a visitor)."""
    from app.platform.site import service
    rows = (await db.execute(text(
        "SELECT slug, published_tree FROM site_pages WHERE tenant_id = :t AND status = 'published'"
        " AND published_tree IS NOT NULL AND " + where +
        " ORDER BY (slug = :prefer) DESC, slug LIMIT 10"
    ), {"t": tenant_id, "prefer": prefer})).all()
    for page in rows:
        path = page.slug
        if not isinstance(path, str) or not _SLUG_RE.fullmatch(path):
            continue
        refs = service.route_references(page.published_tree)
        if want_route is None and (refs.get("p") or refs.get("c")):
            continue
        if want_route is not None and not refs.get(want_route):
            continue
        if await _activation(db, host, slug, path) is not None:
            return f"/{path}"
    return None


async def _shop_page_path(db: AsyncSession, host: str, slug: str, tenant_id) -> str | None:
    """The site's shop page: its page at /shop, else the first page that lays out product
    cards, never the home page and never a product or category template. None when the site
    has none a visitor can open."""
    return await _template_free_page(
        db, host, slug, tenant_id,
        "NOT is_home AND (slug = 'shop' OR jsonb_path_exists(published_tree, '$.**.card')"
        " OR jsonb_path_exists(published_tree, '$.** ? (@.type == \"product_listing\")'))",
        "shop", None)


async def _category_addresses(db: AsyncSession, host: str, slug: str, tid):
    """The published categories' readable addresses (/category/<segment>), empty when this site
    serves no category page at /category."""
    from app.activities.general.modules.inventory.storefront.cards import CategoryAddresses
    from app.platform.site.storefront.registry import category_addresses
    modules = frozenset(await get_active_modules(db))
    if "inventory" not in modules or await _activation(db, host, slug, "category") is None:
        return CategoryAddresses({}, {}, {})
    try:
        return await category_addresses(db)(SourceContext(tid, "ar", modules, audience="public"))
    except SourceUnavailable:
        return CategoryAddresses({}, {}, {})


async def _category_page_path(db: AsyncSession, host: str, slug: str, tenant_id) -> str | None:
    """The site's category page (the template /<page>/c/<id> renders), or None."""
    return await _template_free_page(
        db, host, slug, tenant_id,
        "(jsonb_path_exists(published_tree, '$.** ? (@.category == \"route\")')"
        " OR jsonb_path_exists(published_tree, '$.** ? (@.scope == \"route\")'))",
        "category", "c")


async def _section_notice(db: AsyncSession, request: Request, tid, row, front, slug: str, *, wording: dict | None,
                          status: int, headers: dict | None, icon: str, back_to: tuple | None) -> HTMLResponse:
    """`_site_not_found` on a site built from sections: its published `not-found` template, or the platform's
    (site/not_found.py), which `wording` makes another notice."""
    from app.platform.site import not_found

    if wording is None:
        own = (await db.execute(text(
            "SELECT published_tree, COALESCE(published_titles, titles) AS titles FROM site_pages"
            " WHERE tenant_id = :t AND kind = 'template' AND template = :k AND status = 'published' AND published_tree IS NOT NULL"
        ), {"t": tid, "k": not_found.TEMPLATE})).first()
        doc, titles = not_found.default_document()
        if own is not None:
            doc, titles = own.published_tree, own.titles or titles
    else:
        links = []
        if back_to is not None:
            page_id = (await db.execute(text("SELECT id FROM site_pages WHERE tenant_id = :t AND slug = :p"),
                                        {"t": tid, "p": back_to[1]})).scalar()
            links.append({"label": back_to[0], "to": {"kind": "page", "page": str(page_id)}, "style": "primary"})
        links.append({"label": dict(_PAGE_NOTICE_HOME), "to": {"kind": "template", "template": "home"},
                      "style": "secondary" if links else "primary"})
        doc, titles = not_found.notice_document(wording, icon, links)
    shown = SimpleNamespace(slug=None, titles=titles, published_tree=doc)
    html = await section_page(db, request, row, shown, slug, front.slug, lang=request.query_params.get("lang"))
    return HTMLResponse(html, status_code=status, headers={**_SECTION_HEADERS, **(headers or {})})


async def _front(db: AsyncSession, host: str, slug: str):
    """(workspace, the front page's activation, the front page, every page's activation) of a site that is live
    here: enabled activations for this host and slug, an active workspace, on a per-workspace host its own slug, as
    _activation keys it, and a published page among them. The front page is the home page when there is one. Anything
    else is an unknown site: the generic 404. The workspace stays bound; the caller unbinds it."""
    by_tenant_slug = _workspace_label(host) is not None
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    try:
        rows = (await db.execute(text(
            "SELECT a.tenant_id AS tid, a.page_path, a.theme AS activation_theme, t.country AS country, t.active_modules AS modules,"
            f" a.allow_connected_data AS allow_data, {CLOSED_SQL}, t.name AS shop, {_profile_sql()}"
            " FROM site_activation a JOIN tenants t ON t.id = a.tenant_id"
            " WHERE a.host = :h AND a.slug = :s AND a.enabled IS TRUE AND t.status = 'active'"
            + (" AND t.slug = :s" if by_tenant_slug else "")
            + " ORDER BY a.page_path LIMIT 200"
        ), {"h": host, "s": slug})).all()
    finally:
        await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))
    tenants = {r.tid for r in rows}
    if len(tenants) != 1:
        raise _not_found()
    await refuse_if_closed(db, rows[0])
    tid = next(iter(tenants))
    await bind_tenant(db, tid)
    page = (await db.execute(text(
        "SELECT slug, COALESCE(published_titles, titles) AS titles,"
        " COALESCE(published_tree->>'schema', '') = '2' AS sections, is_home FROM site_pages"
        " WHERE tenant_id = :t AND status = 'published' AND published_tree IS NOT NULL"
        " AND slug = ANY(:paths) ORDER BY is_home DESC, slug LIMIT 1"
    ), {"t": tid, "paths": [r.page_path for r in rows]})).first()
    if page is None:
        raise _not_found()
    return tid, next(r for r in rows if r.page_path == page.slug), page, rows


async def _no_page_of_its_own(db: AsyncSession, host: str, slug: str, request: Request, address: str) -> Response:
    """An address none of the shop's own pages answers: a page one of its modules brings, or the site's not-found page."""
    from .public_module_pages import respond
    return await respond(db, request, host, slug, address) or await _site_not_found(db, host, slug, request)


async def _site_not_found(db: AsyncSession, host: str, slug: str, request: Request, *, wording: dict = _PAGE_NOTICE,
                          status: int = 404, headers: dict | None = None, icon: str = "Search",
                          back_to: tuple | None = None) -> HTMLResponse:
    """A site address no published page answers on: the site's own not-found page. The other
    arguments make it another notice of the site: a form over its limit (limits.py), with
    `back_to` (labels, page path) as its first link when the site serves that page.

    Only for a site that is live here (_front). Its front page decides the languages and
    the theme snapshot the notice wears. Unknown, draft and archived pages answer alike.
    """
    try:
        tid, row, page, rows = await _front(db, host, slug)
        paths = {r.page_path for r in rows}
        if page.sections is True:
            return await _section_notice(db, request, tid, row, page, slug,
                                         wording=None if wording is _PAGE_NOTICE else wording, status=status,
                                         headers=headers, icon=icon, back_to=back_to if back_to and back_to[1] in paths else None)
        theme = row.activation_theme
        if isinstance(theme, dict):
            theme = _with_details(theme, _shown_details(row))
        home = bool(page.is_home)
        links = [(_PAGE_NOTICE_HOME, "/")] if home else []
        if back_to is not None and back_to[1] in paths:
            links.insert(0, (back_to[0], f"/{back_to[1]}"))
        clean = is_clean(request)
        site = Addresses(slug, _page_language(page.titles or {}, None), prefixed=clean)
        base = site.link_base(_page_language(page.titles or {}, request.query_params.get("lang")))
        return HTMLResponse(_route_notice_document(page.titles, request.query_params.get("lang"),
                                                   theme if isinstance(theme, dict) else {},
                                                   base, back=home, wording=wording,
                                                   links=links, own_title=True, prefixed=clean,
                                                   categories=(await _category_addresses(db, host, slug, tid)).by_id,
                                                   icon=icon),
                            status_code=status, headers={**_HEADERS, **(headers or {})})
    finally:
        current_tenant_id.set(None)


def _find_cart(node, block: str = "cart"):
    """The cart block (or another `block`) anywhere in the published tree, or None."""
    if isinstance(node, dict):
        if node.get("type") == block:
            return node
        for child in node.get("children") or []:
            found = _find_cart(child, block)
            if found is not None:
                return found
    return None


def _money(amount, currency, lang):
    """A cart amount written the way the page writes money (grouped, currency in the page's
    language). Same amount the line was priced at - this is display text only."""
    from app.framework.storefront_values import money_display
    return money_display({"schema": "mizan.money.experimental.v0", "amount": f"{amount:.2f}",
                          "currency": currency}, lang)


async def _visitor_cart(db, ctx, cookie_token, set_base, allow_data, error=None):
    """The visitor route's live cart (cart_lines.py): `lines` re-priced as the shop sells them now, and
    `unavailable`, the ones it can't (hidden, its price removed, sold out), which the block lists as
    such and the total leaves out. A line asking for more than there is stays in `lines`, marked
    `too_many` with how many are `left`; `can_order` has that many of it, as the checkout's button does. `count` is what the cart's number says on every page. Synthetic scope (allow_data
    False) and an absent/invalid cookie both render the block's empty state."""
    from decimal import Decimal
    from .. import cart_lines
    from .public_cart import _CART_TOKEN_RE, _token_hash  # lazy: sibling module
    lines, unavailable, can_order = [], [], []
    total = orderable = Decimal("0")
    currency = None
    if allow_data and isinstance(cookie_token, str) and _CART_TOKEN_RE.fullmatch(cookie_token):
        row = (await db.execute(text(
            "SELECT items FROM site_carts WHERE tenant_id = :tid AND token_hash = :h AND status = 'open'"
        ), {"tid": bound_tenant_id(), "h": _token_hash(cookie_token)})).first()
        for line in await cart_lines.read(db, ctx.tenant_id, ctx.language, ctx.active_modules,
                                          row.items if row is not None else None, image=True):
            shown = {"id": line["id"], "name": line["name"] or "", "qty": line["qty"], "image": line["image"]}
            if line["problem"] not in (None, cart_lines.TOO_MANY):
                unavailable.append({**shown, "problem": line["problem"]})
                continue
            currency = line["currency"]
            line_total, qty = line["unit"] * line["qty"], line["left"] if line["problem"] else line["qty"]
            total += line_total
            orderable += line["unit"] * qty
            shown["unit"] = _money(line["unit"], currency, ctx.language)
            lines.append({**shown, "total": _money(line_total, currency, ctx.language),
                          **({"problem": line["problem"], "left": qty} if line["problem"] else {})})
            can_order.append({**shown, "qty": qty, "total": _money(line["unit"] * qty, currency, ctx.language)})
    return {"lines": lines, "unavailable": unavailable, "count": sum(x["qty"] for x in lines + unavailable),
            "total": _money(total, currency, ctx.language) if currency else "",
            "set_base": set_base, "error": error,
            # The raw subtotal and currency, for the delivery fees (ADR-020 P2-D4).
            "subtotal": str(total), "currency": currency,
            # What the checkout can order now: its summary, fees and total.
            "can_order": {"lines": can_order, "subtotal": str(orderable),
                          "total": _money(orderable, currency, ctx.language) if currency else ""}}


def _cart_lines(cart) -> list[tuple[str, int]]:
    """(product id, quantity) of a visitor cart's lines."""
    return [(x["id"], x["qty"]) for x in (cart or {}).get("lines") or [] if isinstance(x, dict)]


def _has_bound_node(node) -> bool:
    """Any data binding/provider node anywhere in the tree."""
    if isinstance(node, dict):
        if any(k in node for k in _BOUND_KEYS):
            return True
        return any(_has_bound_node(v) for v in node.values())
    if isinstance(node, list):
        return any(_has_bound_node(v) for v in node)
    return False


def _urls_stay_on_host(node, host: str, key: str | None = None) -> bool:
    """Every absolute URL in content must target the activation host itself, or be a link
    (an `href`) to one of the trusted outside places (app/platform/site/outside_links.py:
    WhatsApp, Google Maps, Facebook, Instagram over https, and tel:/mailto:), or a
    video_embed's YouTube / Google Maps embed address. An <img> written into text or html
    markup must be on the site too. Relative paths and # anchors stay."""
    from urllib.parse import urlsplit

    if isinstance(node, str):
        if markup_images_off_site(node, host):
            return False
        if not _ABS_URL_RE.match(node) or allowed_embed(node, key) or (
                isinstance(key, str) and (key == "href" or key.endswith("_href")) and allowed_outside(node)):
            return True
        if not node.lower().startswith(("http://", "https://")):
            return False  # a mailto: / tel: link that is not well formed
        try:
            return urlsplit(node).hostname == host
        except ValueError:
            return False
    if isinstance(node, dict):
        return all(_urls_stay_on_host(v, host, k) for k, v in node.items())
    if isinstance(node, list):
        return all(_urls_stay_on_host(v, host, key) for v in node)
    return True


def _synthetic_ok(tree, host: str) -> bool:
    """The enforceable synthetic-content boundary: no data-binding/provider
    nodes and no absolute destinations outside the activation host."""
    return not _has_bound_node(tree) and _urls_stay_on_host(tree, host)


async def _activation(db: AsyncSession, host: str, slug: str, page_path: str,
                      by_tenant_slug: bool | None = None):
    """Minimum unbound platform lookup: exactly one row keyed by the exact
    (host, slug, page_path) triple. One row per publishable page, so an
    unrelated published page in the same site is never servable through this
    route. Runs under the request-local bypass because no tenant is bound yet;
    the bypass is cleared before any tenant-scoped read. A closed site stops here, for every
    page, cart, order, booking and form (site_closed.py)."""
    if by_tenant_slug is None:
        # A per-workspace host must also be this tenant's own host, so the row's
        # tenant slug has to match the host label; a literal host keeps the
        # exact (host, slug, page_path) lookup it always had.
        by_tenant_slug = _workspace_label(host) is not None
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    try:
        row = (await db.execute(text(
            "SELECT a.tenant_id AS tid, t.status AS tstatus, a.allow_connected_data AS allow_data,"
            f" a.theme AS activation_theme, t.country AS country, t.active_modules AS modules, {CLOSED_SQL}, t.name AS shop, {_profile_sql()}"
            " FROM site_activation a JOIN tenants t ON t.id = a.tenant_id"
            " WHERE a.host = :h AND a.slug = :s AND a.page_path = :p AND a.enabled IS TRUE"
            + (" AND t.slug = :s" if by_tenant_slug else "")
        ), {"h": host, "s": slug, "p": page_path})).first()
    finally:
        await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))
    await refuse_if_closed(db, row)
    return row


def _profile_sql() -> str:
    """The settings a shop's business profile is kept in, read with its site's row (PLAN E1-07), on every
    page: `allow_connected_data` is about a page's records, and each detail has its own switch."""
    from app.platform.settings.business_profile import ROWS_SQL
    return f"{ROWS_SQL.format(tenant='a.tenant_id')} AS profile"


def _shown_details(row) -> dict:
    """What the shop shows of its business profile: the details switched on, live from its settings."""
    from app.platform.settings.business_profile import published
    return published(getattr(row, "profile", None), getattr(row, "country", None))


def _with_details(theme: dict, details: dict) -> dict:
    from app.platform.site.shop_details import with_brand
    return with_brand(theme, details) if details else theme


_DESCRIPTION_MAX = 160
_TAG_RE = re.compile(r"<[^>]*>")
# Where written copy breaks into separate lines (paragraphs, list items, line breaks).
_BREAK_RE = re.compile(r"</?(?:p|li|br|h[1-6]|div|blockquote|tr)\b[^>]*>", re.IGNORECASE)


# What a page that holds only interactive blocks is for, when it has no words of its own: the
# block's job in one plain line, (ar, en).
_ACCOUNT_LINE = ("سجّل دخولك برقم موبايلك وتابع طلباتك وعناوينك ومحفوظاتك.",
                 "Sign in with your mobile number to see your orders, addresses and saved items.")
_FUNCTION_LINES = {
    "maintenance_track": ("تابع حالة صيانة جهازك بكود التتبع ورقم الموبايل.",
                          "Check your repair's progress with your tracking code and phone number."),
    "cart": ("سلة مشترياتك: راجع المنتجات والكميات قبل ما تكمّل الطلب.",
             "Your cart: review your items and quantities before you check out."),
    "checkout": ("كمّل طلبك: بياناتك، والتوصيل أو الاستلام، والدفع.",
                 "Complete your order: your details, delivery or pickup, and payment."),
    "account": _ACCOUNT_LINE, "account_orders": _ACCOUNT_LINE,
    "account_addresses": _ACCOUNT_LINE, "account_wishlist": _ACCOUNT_LINE,
    "service_request": ("قول لنا محتاج إيه وهنكلمك.", "Tell us what you need and we will call you."),
}
# Plain copy in these blocks introduces the page: a title band's or shop hero's lead line,
# a request form's intro.
_LEAD_FIELDS = {"page_band": "lead", "shop_hero": "lead", "service_request": "intro"}
_DATA_WORDS = {"services": ("خدماتنا", "Our services"), "products": ("منتجاتنا", "Our products"),
               "categories": ("أقسامنا", "Our categories"), "more": ("وغيرها", "and more")}
_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


def _is_ar(lang: str) -> bool:
    return lang.split("-")[0] == "ar"


def _words(key: str, lang: str) -> str:
    ar, en = _DATA_WORDS[key]
    return ar if _is_ar(lang) else en


def _in_language(value, lang: str, sentence: bool = False) -> str:
    """`value` trimmed when it reads in `lang`, else "". Records keep one language when they
    have no translation (an Arabic service description on the English page): the English page
    takes nothing with Arabic letters, and the Arabic page takes a sentence only when it is
    Arabic (a name such as "HP 15" reads in both)."""
    if not isinstance(value, str) or not value.strip():
        return ""
    text = " ".join(value.split())
    arabic = bool(_ARABIC_RE.search(text))
    if _is_ar(lang):
        return text if arabic or not sentence else ""
    return "" if arabic else text


def _name_list(names: list[str], lang: str, more: bool = False) -> str:
    """"A, B and C" in the page's language ("A، B وC" in Arabic), or "A, B, C and more"."""
    sep = "، " if _is_ar(lang) else ", "
    if more:
        return sep.join(names) + " " + _words("more", lang)
    if len(names) == 1:
        return names[0]
    return sep.join(names[:-1]) + (" و" if _is_ar(lang) else " and ") + names[-1]


def _data_description(lang: str, services: dict | None, shop: dict | None, tree) -> str:
    """What the page's data blocks show, as sentences in the served language: the services
    catalogue (the services' names, then their short descriptions), a shop or category listing
    (the category and its first products), a product rail, the category tiles. The records are
    the ones already read for this page; the product page keeps its own description
    (render._shop_head), so product_detail is left out."""
    from app.platform.site.storefront.shop import shop_nodes

    parts: list[str] = []
    items = services.get("items") if isinstance(services, dict) else None
    if isinstance(items, list) and _has_catalog_block(tree):
        named = [(name, _in_language(i.get("description"), lang, sentence=True)) for i in items
                 if isinstance(i, dict) and (name := _in_language(i.get("name"), lang))]
        if named:
            parts.append(f"{_words('services', lang)}: {_name_list([n for n, _ in named], lang)}.")
            parts += [d if d[-1] in ".!?؟…" else d + "." for _, d in named if d]
    blocks = (shop or {}).get("blocks") or {} if isinstance(shop, dict) else {}
    for node in shop_nodes(tree):
        record = blocks.get(node["id"])
        if node["type"] == "product_detail" or not isinstance(record, dict):
            continue
        names = [n for i in record.get("items") or [] if isinstance(i, dict)
                 and (n := _in_language(i.get("name"), lang))]
        if not names:
            continue
        shown = names[:3]
        total = record.get("total") if isinstance(record.get("total"), int) else len(names)
        if node["type"] == "category_tiles":
            lead = _words("categories", lang)
        else:
            lead = _in_language(record.get("scope_name"), lang) or _words("products", lang)
        parts.append(f"{lead}: {_name_list(shown, lang, more=max(total, len(names)) > len(shown))}.")
    return " ".join(parts)


def _has_catalog_block(node) -> bool:
    if isinstance(node, dict):
        if node.get("type") == "services_catalog":
            return ((node.get("settings") or {}).get("desktop") or {}).get("visible") is not False
        return any(_has_catalog_block(c) for c in (node.get("children") or []))
    return False


def _page_description(tree, lang: str, data: str = "", functional: bool = False) -> str:
    """The page's meta description: an excerpt of its own words in the served language.

    Pages carry no written description, so this reads what a visitor reads first: the
    paragraphs of the page's visible text blocks, in order (with `functional`, the lead line
    of a title band, shop hero or request form when the page has no paragraph), then `data`,
    what its data blocks show (_data_description); its headings when it has neither; and with
    `functional`, before the headings, what its interactive blocks are for (_FUNCTION_LINES).
    Only copy written in `lang` counts, so the English page never describes itself in Arabic.
    Cut at a word near 160 characters; "" when the page has no words.
    """
    from html import unescape

    paragraphs: list[str] = []
    leads: list[str] = []
    headings: list[str] = []
    functions: list[str] = []

    def plain(value) -> str:
        if not isinstance(value, str):
            return ""
        out = ""
        for line in _BREAK_RE.split(value):
            words = " ".join(unescape(_TAG_RE.sub(" ", line)).split())
            if words:
                # A line that ends without a full stop (a list item) is kept apart from the next.
                out += ("" if not out else " " if out[-1] in ".!?؟…" else " · ") + words
        return out

    def visit(node) -> None:
        if not isinstance(node, dict):
            return
        if ((node.get("settings") or {}).get("desktop") or {}).get("visible") is False:
            return
        content = (node.get("content") or {}).get(lang) or {}
        ntype = node.get("type")
        if ntype in ("text", "html"):
            if plain(content.get("html")):
                paragraphs.append(content["html"])
        elif ntype == "heading":
            words = plain(content.get("text"))
            if words:
                headings.append(words)
        elif functional:
            line = content.get(_LEAD_FIELDS.get(ntype, ""))
            if isinstance(line, str) and line.strip():
                leads.append(html_escape(line, quote=False))
            if ntype == "page_band" and isinstance(content.get("title"), str) and content["title"].strip():
                headings.append(" ".join(content["title"].split()))
            if ntype in _FUNCTION_LINES and not line:
                ar, en = _FUNCTION_LINES[ntype]
                if (ar if _is_ar(lang) else en) not in functions:
                    functions.append(ar if _is_ar(lang) else en)
        for child in node.get("children") or []:
            visit(child)

    visit(tree)
    own = plain("<p>".join(paragraphs or leads))
    text = " ".join(t for t in (own, data) if t) or (functional and " ".join(functions)) or " · ".join(headings)
    if len(text) <= _DESCRIPTION_MAX:
        return text
    cut = text[:_DESCRIPTION_MAX - 1]
    if " " in cut[_DESCRIPTION_MAX // 2:]:
        cut = cut[:cut.rindex(" ")]
    return cut.rstrip(" ,.،؛:;-·") + "…"


def _page_language(titles, lang_override: str | None) -> str:
    """The language a page serves: the workspace default, or a requested one it carries.
    The renderer and the services read both use this, so the offerings a visitor sees are
    in the same language as the page around them."""
    languages = title_languages(titles)
    return lang_override if isinstance(lang_override, str) and lang_override in languages else languages[0]


async def _page_languages(db: AsyncSession, page) -> tuple[str, ...]:
    """The languages this page is served in, the default one first: the site document's for a page
    built from sections, otherwise those its titles carry."""
    from app.platform.site.documents import is_schema2
    from app.platform.site.service import site_languages
    titles = page.titles if isinstance(page.titles, dict) else {}
    if is_schema2(page.published_tree):
        return await site_languages(db) or tuple(k for k in titles if isinstance(k, str)) or ("ar",)
    return title_languages(titles)


_LISTING_KEYS = frozenset({"q", "cat", "brand", "min", "max", "stock", "p", "sort"})


def _tidy_query(request: Request) -> str | None:
    """The address without the empty fields a GET filter form sends (?q=&min=&max=), or None when
    it has none. The shop's filter and search forms submit every field, so a visitor who ticks one
    brand lands on "?q=&brand=logitech&min=&max=" (sf2 trial); one redirect gives the address a
    visitor can read and share. Only the listing's own keys are touched, page one has no "p", and
    the default order has no "sort" (the phone filter sheet sends its sort box: sf3 trial).
    """
    url = getattr(request, "url", None)
    raw = url.query if url is not None else ""
    if not raw:
        return None
    pairs = parse_qsl(raw, keep_blank_values=True)
    kept = [(k, v) for k, v in pairs
            if not (k in _LISTING_KEYS and (not v.strip() or (k == "p" and v.strip() == "1")
                                            or (k == "sort" and v.strip() == "new")))]
    if len(kept) == len(pairs):
        return None
    return urlencode(kept)


def _listing_page(request: Request) -> int | None:
    """The listing page a visitor asked for, or None for page one.

    Anything unparseable reads as page one, and the catalogue reader clamps a number
    past the end to the last page, so a visitor URL can never fail on its own shape.
    """
    raw = request.query_params.get("p")
    if not isinstance(raw, str) or not raw.isdigit():
        return None
    number = int(raw)
    return number if 1 <= number <= 10000 else None


def _here(request: Request) -> str | None:
    """The path and query the visitor asked for: the language switch keeps them (lang_switch.py)."""
    url = getattr(request, "url", None)
    asked = clean_path(request)
    if asked is not None:
        query = getattr(url, "query", "")
        return asked + ("?" + query if query else "")
    path = getattr(url, "path", None)
    if not isinstance(path, str):
        return None
    query = getattr(url, "query", "")
    return path + ("?" + query if query else "")


async def _render_public(db: AsyncSession, page, settings_value: dict, tenant_id: uuid.UUID, canonical: str,
                         link_base: str | None = None, query: str | None = None,
                         lang_override: str | None = None, route_item: str | None = None,
                         route_kind: str | None = None, form_action_base: str | None = None,
                         form_sent: str | None = None, cart_cookie: str | None = None,
                         cart_set_base: str | None = None, cart_allow_data: bool = False,
                         cart_add_base: str | None = None, checkout: dict | None = None,
                         cart_error: str | None = None,
                         cart_added: str | None = None, cart_href: str | None = None,
                         checkout_href: str | None = None,
                         services: dict | None = None,
                         track: dict | None = None, account: dict | None = None,
                         site_root: str | None = None, listing_page: int | None = None,
                         pagination_base: str | None = None, form_error: str | None = None,
                         categories: list | None = None, shop_params=None, shop_extra: dict | None = None,
                         indexable: bool = False, country: str | None = None, here: str | None = None,
                         prefixed: bool = False, category_segments: dict | None = None,
                         form_field: str | None = None, form_typed: dict | None = None) -> str:
    from app.framework.manifest import page_problems
    from app.platform.site import service, stand_ins
    from app.platform.site.render import readable_categories, render_document
    from app.platform.site.storefront.bindings import resolve_tree
    from app.platform.site.storefront.registry import (scalar_registry, collection_registry,
                                                       item_resolver, route_availability)
    from app.platform.site.storefront.repeats import has_repeat
    from app.platform.site.storefront.card_runtime import has_card, resolve_cards

    tree = stand_ins.shown(page.published_tree)
    titles = page.titles or {}
    languages = [k for k in titles.keys() if isinstance(k, str) and k] or ["en"]
    lang = _page_language(titles, lang_override)
    default_lang = _page_language(titles, None)

    await service.check_bound_tree(db, tree)
    ctx = SourceContext(tenant_id, lang, frozenset(await get_active_modules(db)), audience="public",
                        route_item=route_item)
    cart_data = None
    if cart_set_base and _find_cart(tree) is not None:
        cart_data = await _visitor_cart(db, ctx, cart_cookie, cart_set_base, cart_allow_data,
                                        error=cart_error)
        # A cart with something in it leads on to the checkout page.
        if checkout_href and cart_data.get("lines"):
            cart_data["checkout_href"] = checkout_href
    elif cart_error or cart_added:
        # A page without a cart block (a product page) still has to explain a
        # refused add: the add/checkout blocks render the same notice, so the
        # reason travels even when there is no cart to draw. An accepted add is
        # confirmed the same way.
        cart_data = {"error": cart_error}
    # The checkout's delivery choices (ADR-020 P2-D4): the active zones with the fee each would
    # cost for this cart, and pickup. None keeps the checkout as it was (no zone, no pickup).
    if checkout is not None and _find_cart(tree, "checkout") is not None:
        from app.platform.site.delivery import checkout_options, order_lead, zone_fee
        basket = cart_data if cart_data and "subtotal" in cart_data else (
            await _visitor_cart(db, ctx, cart_cookie, cart_set_base, cart_allow_data) if cart_set_base else {})
        # What the shop can't sell now is said on the form, before the order is sent as after it was refused.
        can_order = basket.get("can_order") or {}
        checkout = {**checkout, "blocked": [*(basket.get("unavailable") or []),
                                            *(x for x in basket.get("lines") or [] if x.get("problem"))],
                    "can_go_on": bool(can_order.get("lines")),
                    "can_go_without": any(not x.get("problem") for x in basket.get("lines") or [])}
        # Each zone's days are this cart's window: lines sold without stock add their preparation time.
        options = await checkout_options(db, await order_lead(db, ctx.tenant_id, _cart_lines(can_order)))
        if options is not None:
            from decimal import Decimal
            subtotal = Decimal(can_order.get("subtotal") or "0")
            currency = basket.get("currency") or "EGP"
            for zone in options["zones"]:
                zone["charge"] = str(zone_fee(zone, subtotal))
            checkout = {**checkout, "delivery": {**options, "subtotal": str(subtotal), "currency": currency,
                                                 "has_lines": bool(can_order.get("lines"))}}
        if not checkout.get("ordered"):
            # Who asks whether they may write to the customer about the order.
            from app.platform.settings.shop_name import shop_of
            from app.platform.site.render import site_brand
            checkout = {**checkout, "updates": {"shop": site_brand(settings_value, lang) or (await shop_of(db, lang))["name"]}}
    from app.platform.site.render import storefront_of as _storefront_of
    if checkout is not None and (cart_error or checkout.get("draft")):
        # A refused checkout comes back filled with what the visitor sent (sf7 trial).
        checkout = {**checkout, "draft": checkout.get("draft") if cart_allow_data else None}
    if checkout is not None and _find_cart(tree, "checkout") is not None:
        # After the order, its confirmation (ADR-020 P2-D3): only for the browser whose cart placed
        # it or the holder of its token, on every site. Without it the block confirms nothing, so
        # an address with any number in it cannot show an order as received (sf5 trial).
        ordered = checkout.get("ordered")
        if isinstance(ordered, str) and cart_allow_data:
            checkout = {**checkout, "confirmation": await _order_confirmation(
                db, cart_cookie, ordered, ctx.language, checkout.get("order_token"))}
        if _storefront_of(settings_value) is not None:
            # The storefront checkout's summary aside.
            checkout = {**checkout, "summary": {"lines": can_order.get("lines") or [], "total": can_order.get("total") or ""}}
    if cart_data is not None and cart_data.get("lines") and _storefront_of(settings_value) is not None:
        from app.platform.site.delivery import checkout_options, order_lead
        options = await checkout_options(db, await order_lead(db, ctx.tenant_id, _cart_lines(cart_data)))
        if options is not None:
            from decimal import Decimal
            from app.platform.site.delivery import zone_fee
            subtotal = Decimal(str(cart_data.get("subtotal") or "0"))
            fees = [zone_fee(z, subtotal) for z in options["zones"]]
            if len(options["zones"]) == 1:
                # One area: its name, its fee for this cart and its days, not "from".
                cart_data["delivery_zone"] = {**options["zones"][0], "charge": str(fees[0])}
            elif fees and cart_data.get("currency"):
                cart_data["delivery_from"] = _money(min(fees), cart_data["currency"], ctx.language)
            cart_data["delivery_pickup"] = bool(options.get("pickup"))
            cart_data["delivery_choice"] = True
    if cart_added and cart_data is not None:
        cart_data["added"] = cart_added
        if cart_href:
            cart_data["cart_href"] = cart_href
    if route_item is not None and route_kind in ("p", "c"):
        # Visitor-facing missing-record notice: only a page that actually reads
        # this route segment can have a missing record. The availability gate
        # uses the same consent-checked readers as the render, so it cannot
        # diverge from what the page would show, and one generic notice covers
        # nonexistent, unconsented, revoked and unpublished records alike.
        if service.route_references(tree).get(route_kind) and not await route_availability(db)(
                ctx, route_kind, route_item):
            raise RouteRecordUnavailable()
    listing = None
    if has_card(tree):
        resolved, listing = await resolve_cards(db, tree, ctx, page=listing_page, query=query)
    elif has_repeat(tree):
        from app.platform.site.storefront.composition import resolve_composition
        resolved = await resolve_composition(tree, scalar_registry(db), collection_registry(db), ctx,
                                             item_resolver(db), query=query)
    else:
        resolved = await resolve_tree(tree, scalar_registry(db), ctx, lambda t: page_problems(t, ("en", "ar")),
                                      item_resolver(db))
    if cart_allow_data:
        from app.activities.general.modules.inventory.storefront.medicines import mark_page
        await mark_page(db, ctx.tenant_id, resolved)
    # The shop's blocks (ADR-020 P2-D3) read their records here; a synthetic activation has no
    # connected data, so its shop blocks get none and draw nothing.
    shop = None
    from app.platform.site.storefront.shop import category_card_photos, has_shop_block, resolve_shop
    if has_shop_block(resolved):
        if cart_allow_data:
            extra = shop_extra or {}
            shop = await resolve_shop(db, resolved, ctx, shop_params, route_kind=route_kind,
                                      wished=extra.get("wished") or (), account_href=extra.get("account_href"),
                                      shop_path=extra.get("shop_path"), category_path=extra.get("category_path"),
                                      policies_href=extra.get("policies_href"))
        else:
            shop = {"blocks": {}}
    category_photos = await category_card_photos(db, resolved, ctx) if cart_allow_data else {}
    if route_kind == "p" and route_item is not None:
        # The product page keeps its description: the product's own (render._shop_head) over
        # the page's words.
        description = _page_description(resolved, lang)
    else:
        description = _page_description(resolved, lang, _data_description(lang, services, shop, resolved),
                                         functional=True)
    meta = {"canonical": canonical, "titles": titles,
            "descriptions": {lang: description} if description else {}, "languages": languages,
            "default_language": default_lang, ("index" if indexable else "noindex"): True, "here": here,
            "prefixed": prefixed}
    # A paged listing: page one is the canonical address and the series is described by
    # rel=prev/next, so the later pages never read as duplicates of it.
    pagination = None
    listing_query = query.strip()[:80] if isinstance(query, str) and query.strip() else None
    if listing and pagination_base:
        number, pages = listing["page"], listing["pages"]

        def _paged(n: int) -> str:
            # Same rule as every other internal link (render._site_link): the language
            # the page is served in travels when it is not the default one.
            url = f"{pagination_base}?p={n}"
            if listing_query:
                # The pages of a search stay that search (the header search, ADR-020).
                url += "&q=" + quote(listing_query, safe="")
            return url + (f"&lang={lang}" if lang != default_lang and not prefixed else "")

        pagination = {"page": number, "pages": pages,
                      "prev": _paged(number - 1) if number > 1 else None,
                      "next": _paged(number + 1) if number < pages else None}
    from app.platform.site.render import storefront_of
    cart_count = None
    if storefront_of(settings_value) is not None and cart_allow_data:
        # The storefront's cart badge (ADR-020 D4): what the cart page draws when it read the
        # cart, else the quantity stored with the visitor's cart token (one indexed read).
        if cart_data and isinstance(cart_data.get("count"), int):
            cart_count = cart_data["count"]
        else:
            cart_count = await _cart_quantity(db, cart_cookie)
    home_slug = getattr(page, "home_slug", None)
    # The widths of the photos on the page: the logo, the products' and the cart's.
    from app.platform.site.assemble import media_facts, media_files
    module_strips = await module_pages.strips(db, resolved, ctx)
    photos = await media_facts(db, tenant_id, media_files(settings_value, shop, cart_data, category_photos,
                                                          module_pages.strip_photos(module_strips)))
    with readable_categories(category_segments):
        return render_document(resolved, meta, settings_value if isinstance(settings_value, dict) else None,
                               lang=lang, link_base=link_base, form_action_base=form_action_base,
                               form_sent=form_sent, cart=cart_data, cart_add_base=cart_add_base,
                               checkout=checkout, track=track, account=account, services=services,
                               brand_href=site_root, pagination=pagination, form_error=form_error,
                               page_path=getattr(page, "slug", None),
                               is_home=bool(home_slug) and home_slug == getattr(page, "slug", None),
                               cart_count=cart_count, categories=categories,
                               route_kind=route_kind if route_item is not None else None, shop=shop,
                               country=country, photos=photos, category_photos=category_photos,
                               form_field=form_field, form_typed=form_typed, module_strips=module_strips)


_ORDER_TOKEN_RE = re.compile(r"[0-9a-f]{32}")


async def _order_confirmation(db, cookie_token, ordered: str, language: str,
                              order_token: str | None = None) -> dict | None:
    """The order as the checkout confirmation shows it: its number, lines, zone, fee and total. Only
    for the browser whose cart placed it (the cart cookie's row carries that number), or for the
    holder of the order's secret token (E1-01, ADR-021 D15: the address the checkout redirects to).
    A number in an address alone reveals nothing."""
    from .public_cart import _CART_TOKEN_RE, _token_hash  # lazy: sibling module
    tid = bound_tenant_id()  # the site's workspace (bound by the caller); codes repeat across shops
    by_cookie = False
    if isinstance(cookie_token, str) and _CART_TOKEN_RE.fullmatch(cookie_token):
        number = await db.scalar(text("SELECT order_number FROM site_carts WHERE tenant_id = :t AND token_hash = :h"),
                                 {"t": tid, "h": _token_hash(cookie_token)})
        by_cookie = bool(number) and number == ordered
    by_token = isinstance(order_token, str) and _ORDER_TOKEN_RE.fullmatch(order_token) is not None
    if not by_cookie and not by_token:
        return None
    order = (await db.execute(text(
        "SELECT o.id, o.order_number, o.access_token, o.subtotal, o.delivery_fee, o.total_amount, o.delivery_type,"
        " o.zone_name, COALESCE(NULLIF(btrim(o.zone_name_en), ''), z.name_en) AS zone_name_en, o.status"
        " FROM storefront_orders o LEFT JOIN site_delivery_zones z ON z.id = o.zone_id AND z.tenant_id = o.tenant_id"
        " WHERE o.tenant_id = :t AND o.order_number = :n LIMIT 1"), {"t": tid, "n": ordered})).first()
    if order is None:
        return None
    if not by_cookie and not hmac.compare_digest(str(order.access_token or ""), order_token):
        return None
    from decimal import Decimal
    # Each line in the page's language (E1-06): the English name the order kept, else the product's
    # today (an order from before kept none), else the name the order kept.
    items = (await db.execute(text(
        "SELECT i.product_name, COALESCE(NULLIF(btrim(i.product_name_en), ''), p.name_en) AS product_name_en,"
        " i.quantity, i.total_price FROM storefront_order_items i"
        " LEFT JOIN products p ON p.id = i.product_id AND p.tenant_id = i.tenant_id"
        " WHERE i.tenant_id = :t AND i.order_id = :o ORDER BY i.product_name"), {"t": tid, "o": order.id})).all()
    from app.framework.storefront_values import product_name_for_language
    currency = "EGP"
    money = (lambda v: _money(Decimal(str(v or 0)), currency, language))
    fee = Decimal(str(order.delivery_fee or 0))
    where = None
    if order.delivery_type == "pickup":
        from app.platform.site.delivery import pickup
        shop = await pickup(db)
        where = (shop.get("address_en") if language != "ar" and shop.get("address_en") else shop.get("address")) or None
    # The stage the customer reads, as on their account page: a link opened again later says where the
    # order is now, cancelled or completed included.
    from app.framework.stages import by_id, for_customer, stages_for
    stages = await stages_for(db, "website_order")
    shown = for_customer(stages, order.status)
    stage = None if shown is None else {"name": shown["name"], "name_en": shown["name_en"], "renamed": shown["renamed"],
                                        "kind": (by_id(stages, shown["id"]) or {}).get("kind")}
    return {"number": order.order_number, "pickup_address": where, "delivery_type": order.delivery_type, "zone_name": order.zone_name,
            "zone_name_en": order.zone_name_en, "stage": stage,
            "lines": [{"name": product_name_for_language(i.product_name, i.product_name_en, language),
                       "qty": int(i.quantity), "total": money(i.total_price)} for i in items],
            "subtotal": money(order.subtotal), "fee": money(fee) if fee else None, "total": money(order.total_amount)}


async def _cart_quantity(db, cookie_token) -> int | None:
    """How many items the visitor's open cart holds, as stored (no re-pricing): what the cart page
    lists, the ones the shop can't sell now included."""
    from ..cart_lines import stored
    from .public_cart import _CART_TOKEN_RE, _token_hash  # lazy: sibling module
    if not isinstance(cookie_token, str) or not _CART_TOKEN_RE.fullmatch(cookie_token):
        return None
    row = (await db.execute(text(
        "SELECT items FROM site_carts WHERE tenant_id = :tid AND token_hash = :h AND status = 'open'"
    ), {"tid": bound_tenant_id(), "h": _token_hash(cookie_token)})).first()
    return sum(qty for _, qty in stored(row.items if row is not None else None))


async def _home_page_path(db: AsyncSession, host: str, slug: str) -> str | None:
    """The workspace's home page path for this site, or None when it has not marked one.

    Minimum unbound lookup under the request-local bypass, like _activation: the
    activation rows say which workspace owns this (host, slug), and the workspace's
    home page says which path to serve. On a shop's own host they have to be that shop's, as in
    _activation: a page another shop left on this address doesn't count.
    """
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    tenant = (await db.execute(text(
        "SELECT a.tenant_id FROM site_activation a JOIN tenants t ON t.id = a.tenant_id"
        " WHERE a.host = :h AND a.slug = :s AND a.enabled IS TRUE"
        + (" AND t.slug = :s" if _workspace_label(host) is not None else "")
        + " LIMIT 1"
    ), {"h": host, "s": slug})).scalar()
    if tenant is None:
        return None
    return await db.scalar(text(
        "SELECT slug FROM site_pages WHERE tenant_id = :t AND is_home AND status = 'published'"
        " AND published_tree IS NOT NULL"
    ), {"t": tenant})


async def _route_item_by_slug(db: AsyncSession, tid, route_slug: str) -> str | None:
    """The consented record a public product address (/product/<slug>) names.

    Same resolver the page-scoped id route is checked against, so the slug address
    can never widen what the id address allows."""
    from app.framework.storefront_runtime import SourceContext
    from app.platform.site.storefront.registry import route_item_by_slug
    context = SourceContext(tid, "ar", frozenset(await get_active_modules(db)),
                            audience="public", route_item=None)
    return await route_item_by_slug(db)(context, route_slug)


async def _public_slug_for_item(db: AsyncSession, tid, item_key: str) -> str | None:
    """The canonical public address segment for a consented product id.

    One hop through the same consent-checked resolver the /product/<slug> route
    uses, so the id address can only ever redirect to an address that resolves
    back to the same record."""
    from app.framework.storefront_runtime import SourceContext
    from app.platform.site.storefront.registry import public_slug_for_item
    context = SourceContext(tid, "ar", frozenset(await get_active_modules(db)),
                            audience="public", route_item=None)
    return await public_slug_for_item(db)(context, item_key)


async def _moved_product_slug(db: AsyncSession, tid, route_slug: str) -> str | None:
    """The address a product answers on now, for an address it used to answer on.

    Same consent-checked resolver family as the two above: nothing outside the recorded
    consent is ever named, and an address another product answers on, or one that more
    than one product used to have, moves nowhere."""
    from app.framework.storefront_runtime import SourceContext
    from app.platform.site.storefront.registry import moved_product_slug
    context = SourceContext(tid, "ar", frozenset(await get_active_modules(db)),
                            audience="public", route_item=None)
    return await moved_product_slug(db)(context, route_slug)


async def _hidden_product_category(db: AsyncSession, tid, route_slug: str) -> str | None:
    """For a product address that answers nothing: the published category (or subcategory)
    the product it names is filed under, so the notice can lead on to it. None when the
    address names no single product or its category is not on the site; never anything
    else about the product."""
    from app.framework.storefront_runtime import SourceContext
    from app.platform.site.storefront.registry import hidden_product_category
    context = SourceContext(tid, "ar", frozenset(await get_active_modules(db)),
                            audience="public", route_item=None)
    return await hidden_product_category(db)(context, route_slug)


async def _product_notice_links(db: AsyncSession, host: str, slug: str, tid, route_slug: str,
                                has_home: bool) -> list:
    """The ways on from a product address that answers nothing: the shop (the home page
    when the site has no shop page), and the product's category page when its category is
    still on the site."""
    links = []
    shop = await _shop_page_path(db, host, slug, tid)
    if shop is not None:
        links.append((_PRODUCT_NOTICE_SHOP, shop))
    elif has_home:
        links.append((_PRODUCT_NOTICE_SHOP, "/"))
    try:
        category = await _hidden_product_category(db, tid, route_slug)
    except SourceUnavailable:
        category = None
    if category:
        category_page = await _category_page_path(db, host, slug, tid)
        if category_page is not None:
            links.append((_PRODUCT_NOTICE_CATEGORY, f"{category_page}/c/{category}"))
    return links


async def _code_sent(db: AsyncSession, request: Request, slug: str, row) -> dict | None:
    """Where the code the visitor just asked for went (sf9 trial), from the code row their cookie
    names (public_accounts.code_cookie_name): the number, written masked, and whether the system
    sent it on WhatsApp or the shop passes it on from its list (`sent_via`). The code's life and
    when a new one may be asked for are the request route's own. None without a live code."""
    from app.platform.settings import countries
    from app.platform.settings.countries import phone as country_phone

    from .public_accounts import _CODE_TTL_SECONDS, _RESEND_COOLDOWN_SECONDS, code_cookie_name
    try:
        code_id = uuid.UUID(str((getattr(request, "cookies", None) or {}).get(code_cookie_name(slug))))
    except ValueError:
        return None
    sent = (await db.execute(text(
        "SELECT phone_e164, sent_via, now() >= created_at + make_interval(secs => :cool) AS can_resend"
        " FROM site_customer_codes"
        " WHERE tenant_id = :t AND id = :id AND used_at IS NULL AND expires_at > now()"
    ), {"t": row.tid, "id": code_id, "cool": _RESEND_COOLDOWN_SECONDS})).first()
    if sent is None:
        return None
    country = countries.known(getattr(row, "country", None))
    return {"phone": sent.phone_e164, "masked": country_phone.masked(sent.phone_e164, country) or sent.phone_e164,
            "via": "whatsapp" if sent.sent_via == "whatsapp" else "shop",
            "minutes": _CODE_TTL_SECONDS // 60, "resend_after": _RESEND_COOLDOWN_SECONDS,
            "can_resend": bool(sent.can_resend)}


@router.api_route("/site/{slug}", methods=["GET", "HEAD"], response_class=HTMLResponse)
@router.api_route("/site/{slug}/", methods=["GET", "HEAD"], response_class=HTMLResponse)
async def public_home(slug: str, request: Request, db: AsyncSession = Depends(get_db)):
    """The site root: the page the workspace marked as its home."""
    return await _serve_public(slug, "", None, None, request, db, at_root=True)


@router.api_route("/site/{slug}/{page_path}", methods=["GET", "HEAD"], response_class=HTMLResponse)
async def public_page(slug: str, page_path: str, request: Request, db: AsyncSession = Depends(get_db)):
    return await _serve_public(slug, page_path, None, None, request, db)


# Dynamic template routes (Phase 3): /p/<product_uuid> renders the page at
# page_path as the product detail template with the URL-selected record;
# /c/<category_uuid> renders it as the category template. The activation row
# stays keyed by (host, slug, page_path): the template's per-page publish
# approval covers these URLs because the v4 consent wording names both
# behaviors. The record id never widens consent: gates re-check it per read.
@router.api_route("/site/{slug}/{page_path}/{kind}/{item_id}", methods=["GET", "HEAD"], response_class=HTMLResponse)
async def public_page_item(slug: str, page_path: str, kind: str, item_id: str, request: Request,
                           db: AsyncSession = Depends(get_db)):
    if kind not in ("p", "c"):
        return await _unknown_address(slug, request, db)
    try:
        normalized = str(uuid.UUID(item_id))
    except (ValueError, TypeError, AttributeError):
        return await _unknown_address(slug, request, db)
    return await _serve_public(slug, page_path, kind, normalized, request, db)


_PRODUCT_SLUG_RE = re.compile(r"[^\s/]{1,120}")


# Public product pages: one published template page (its own slug is the page
# path below) rendered once per catalogue record, addressed by the product's
# own slug. Arabic by default, ?lang=en for English, like every other page.
@router.api_route("/site/{slug}/product/{item_slug}", methods=["GET", "HEAD"], response_class=HTMLResponse)
async def public_product(slug: str, item_slug: str, request: Request, db: AsyncSession = Depends(get_db)):
    if not _PRODUCT_SLUG_RE.fullmatch(item_slug):
        return await _unknown_address(slug, request, db)
    return await _serve_public(slug, "product", "p", None, request, db, route_slug=item_slug)


# A category's readable address (PLAN M1-09c): the category template drawn for the category the
# segment names. /category/c/<id> answers 301 to it.
@router.api_route("/site/{slug}/category/{item_slug}", methods=["GET", "HEAD"], response_class=HTMLResponse)
async def public_category(slug: str, item_slug: str, request: Request, db: AsyncSession = Depends(get_db)):
    if not _PRODUCT_SLUG_RE.fullmatch(item_slug):
        return await _unknown_address(slug, request, db)
    return await _serve_public(slug, "category", "c", None, request, db, route_slug=item_slug)


# Last on purpose: any other site address (/site/<slug>/en/about, /site/<slug>/a/b/c)
# answers with the site's not-found page instead of the framework's JSON 404.
@router.api_route("/site/{slug}/{rest:path}", methods=["GET", "HEAD"], response_class=HTMLResponse)
async def public_unknown(slug: str, rest: str, request: Request, db: AsyncSession = Depends(get_db)):
    _workspace_gate(_public_host(request), slug)
    trimmed = rest.rstrip("/")
    if trimmed != rest and trimmed and not trimmed.startswith("/") and _SLUG_RE.fullmatch(slug):
        # /site/<slug>/shop/ is the shop page: the framework used to redirect a trailing
        # slash when no route matched, and this route now matches everything.
        url = getattr(request, "url", None)
        query = url.query if url is not None else ""
        return RedirectResponse(f"/site/{slug}/{quote(trimmed, safe='/')}" + (f"?{query}" if query else ""),
                                status_code=307)
    return await _unknown_address(slug, request, db, rest)


async def _unknown_address(slug: str, request: Request, db: AsyncSession, address: str = "") -> Response:
    """An address no visitor route serves, behind the same host gate and rate limit."""
    host = _public_host(request)
    _workspace_gate(host, slug)
    if not _SLUG_RE.fullmatch(slug):
        raise _not_found()
    if not await _page_rate_ok(request, host):
        raise _slow_down()
    return await _no_page_of_its_own(db, host, slug, request, address)


def wants_json(request: Request) -> bool:
    """Whether the runtime sent this post, and not the browser on its own."""
    accept = request.headers.get("accept", "")
    return "application/json" in accept and "text/html" not in accept


def _cart_said(request: Request) -> str | None:
    """What the cart's redirect says of an add, as one of the words the page knows."""
    query = getattr(request, "query_params", None) or {}
    return "added" if query.get("cart_added") else query.get("cart_error")


async def section_page(db: AsyncSession, request: Request, row, page, slug: str, page_path: str, *, lang: str | None,
                       canonical_host: str | None = None, at_root: bool = False, indexable: bool = False,
                       forms: dict | None = None, address: str | None = None, made=None, tried=None) -> str:
    """A page built from sections as this visitor gets it: a view, a form that came back with something to
    correct (public_forms.py), the site's not-found page, or one a module brings (public_module_pages.py), which
    has its own `address`. `row`: its activation; `page`: the page; `tried`: the try-out it is part of
    (website_api/tryout.py)."""
    from app.platform.site import stand_ins
    from app.platform.site.assemble import public_html
    from app.platform.site.render import _whatsapp_href
    from app.platform.site.shop_details import contacts

    host = _public_host(request)
    clean = is_clean(request)
    base = Addresses(slug, _page_language(page.titles or {}, None), prefixed=clean).root
    path = (base or "/") if at_root else encoded(f"{base}/{address or page_path}")
    details = _shown_details(row)
    theme = row.activation_theme if isinstance(row.activation_theme, dict) else {}
    served = await _served_pages(db, host, slug, row.tid)
    page = SimpleNamespace(slug=page.slug, titles=page.titles, published_tree=stand_ins.shown(page.published_tree))
    return await public_html(
        db, tenant_id=row.tid, page_row=page, lang=lang, link_base=base, path=path,
        canonical=f"https://{canonical_host}{path}" if canonical_host else None,
        contacts=contacts(details, _whatsapp_href(theme)), details=details,
        served=set(served), allow_data=bool(row.allow_data), allow_frame_data=any(served.values()), indexable=indexable,
        here=_here(request), prefixed=clean, form_base=f"/forms/{slug}/{page_path}", cart_base=f"/cart/{slug}/{page_path}",
        cart_said=_cart_said(request),
        country=getattr(row, "country", None), forms=forms, made=made, tried=tried,
        counts={"cart": await _cart_quantity(db, (getattr(request, "cookies", None) or {}).get("mizan_cart"))})


async def _serve_public(slug: str, page_path: str, kind: str | None, route_item: str | None,
                        request: Request, db: AsyncSession, route_slug: str | None = None,
                        at_root: bool = False):
    host = _public_host(request)
    # The request must have arrived through the registered domain this
    # deployment is configured for; a matching Host alone is never enough.
    # Per-workspace host: the workspace is the tenant whose own slug fills the
    # configured pattern. The URL path never selects it; it must agree with it.
    _workspace_gate(host, slug)
    if not _SLUG_RE.fullmatch(slug):
        raise _not_found()
    # Before any lookup, the site root's home page included.
    if not await _page_rate_ok(request, host):
        raise _slow_down()
    if at_root:
        # The root carries no page path, and serving is keyed by (host, slug, page_path).
        # Resolve the page the workspace marked as its home and serve it through that
        # page's own activation; the canonical below stays at the root, so the same
        # page is not published at two addresses as far as search is concerned.
        home = await _home_page_path(db, host, slug)
        if home is None:
            raise _not_found()
        page_path = home
    if not _SLUG_RE.fullmatch(page_path):
        return await _site_not_found(db, host, slug, request)
    tidy = _tidy_query(request)
    if tidy is not None:
        path = getattr(getattr(request, "url", None), "path", None) or f"/site/{slug}/{page_path}"
        return RedirectResponse(path + (f"?{tidy}" if tidy else ""), status_code=302)

    row = await _activation(db, host, slug, page_path)
    if row is None or row.tstatus != "active":
        # Unknown, draft and archived pages of a live site all get the site's own
        # not-found page; a site that is not live here gets the generic 404.
        return await _no_page_of_its_own(db, host, slug, request, page_path)

    try:
        await bind_tenant(db, row.tid)
        page = (await db.execute(text(
            "SELECT slug, COALESCE(published_titles, titles) AS titles, published_tree,"
            " (SELECT h.slug FROM site_pages h WHERE h.tenant_id = :t AND h.is_home"
            "  AND h.status = 'published' AND h.published_tree IS NOT NULL LIMIT 1) AS home_slug"
            " FROM site_pages WHERE tenant_id = :t AND slug = :p AND status = 'published' AND published_tree IS NOT NULL"
        ), {"p": page_path, "t": row.tid})).first()
        if page is None:
            return await _no_page_of_its_own(db, host, slug, request, page_path)
        from website_api.tryout import in_new_look, tried_site
        tried = await tried_site(db, request, row, host, slug)
        page = in_new_look(tried, request, page, page_path)
        # The header's brand links to the site root only when the workspace has a home
        # page that address can serve. The home lookup rides along with the page read, so
        # a page view costs no extra round trip.
        # On a shop's own host the visitor came by a clean address (/about, /en/about; PLAN M1-09a):
        # its links are drawn clean too. The routes' own shapes stay for the literal host.
        clean = is_clean(request)
        site = Addresses(slug, _page_language(page.titles or {}, None), prefixed=clean)
        base = site.root
        lang_base = site.link_base(_page_language(page.titles or {}, request.query_params.get("lang")))
        if clean and request.query_params.get("lang"):
            # The default language has no prefix and a language the page does not have has no address:
            # /ar/about on an Arabic site, /fr/about on one without French.
            offered = await _page_languages(db, page)
            if request.query_params["lang"] not in offered[1:]:
                from app.platform.site.lang_switch import switch_href
                return RedirectResponse(switch_href(_here(request), offered[0], offered[0], "/", prefixed=True),
                                        status_code=302)
        site_root = (lang_base or "/") if getattr(page, "home_slug", None) else None
        # Connected and synthetic scope both take the activation row's approval-time theme
        # snapshot; the tenant's shared site_settings are never read on this anonymous
        # route. Read here so the missing-record notice below wears the same chrome.
        theme = row.activation_theme if isinstance(row.activation_theme, dict) else {}
        # What the shop shows of its business profile: the details switched on, live from its settings.
        details = _shown_details(row)
        # «يظهر في جوجل», as this page's snapshot carries it; one site per host, so a literal host
        # stays noindex (public_robots.py). A visitor's own page (the cart, checkout, account,
        # repair tracking) is never for search engines.
        from app.platform.site.render import visitor_only_page
        from app.platform.site.service import search_indexable
        indexable = (_workspace_label(host) is not None and search_indexable(theme)
                     and not visitor_only_page(page.published_tree))
        lang_q = request.query_params.get("lang")
        lang_suffix = f"?lang={lang_q}" if isinstance(lang_q, str) and PAGE_LANGUAGE.fullmatch(lang_q) else ""
        from app.platform.site.documents import is_schema2
        if is_schema2(page.published_tree):
            # A page built from sections (ADR-021) is drawn by the page assembler (PLAN M1-04). It has
            # no record routes yet, and in synthetic scope it reads no business data: its data
            # sections draw empty.
            if route_item is not None or route_slug is not None:
                return await _site_not_found(db, host, slug, request)
            from app.platform.site.form_posts import State
            sent = request.query_params.get("form_sent")
            html = await section_page(db, request, row, page, slug, page_path, lang=lang_q, canonical_host=host,
                                      at_root=at_root, indexable=indexable and tried is None,
                                      forms={sent: State(sent=True)} if sent else None, tried=tried)
            if indexable and tried is None:
                from .public_robots import allow_indexing
                allow_indexing(request)
            return HTMLResponse(html, headers=_SECTION_HEADERS)

        theme = _with_details(theme, details)
        categories = await _category_addresses(db, host, slug, row.tid)

        def notice(**wording) -> HTMLResponse:
            return HTMLResponse(_route_notice_document(page.titles, lang_q, theme, lang_base,
                                                       back=site_root is not None, prefixed=clean,
                                                       categories=categories.by_id, **wording),
                                status_code=404, headers=_HEADERS)

        if route_item is None and route_slug is None and not at_root and _reads_url_record(page.published_tree):
            # A product or category template opened at its bare address (/product) has no
            # record to show and rendered an empty page between header and footer. The
            # visitor is sent on to the shop, or to the home page when there is no shop page.
            target = await _shop_page_path(db, host, slug, row.tid)
            if target is None or target == f"/{page_path}":
                target = ""
            return RedirectResponse(f"/site/{slug}{target}{lang_suffix}", status_code=302)
        if kind == "c" and page_path == "category":
            # A category's page is at its readable address; its id, an address it had before a rename
            # and another spelling of the address all move there, with the visitor's filters.
            from app.platform.site.storefront.registry import public_segment
            if route_slug is not None:
                segment = public_segment(route_slug)
                route_item = categories.by_segment.get(segment)
                at = segment if route_item else categories.moved.get(segment)
                if at is None:
                    return notice()
            else:
                at = categories.by_id.get(route_item)
            if at is not None and at != route_slug:
                query = getattr(getattr(request, "url", None), "query", "")
                return RedirectResponse(f"/site/{slug}/category/{at}" + (f"?{query}" if query else ""), status_code=301)
        elif route_slug is not None:
            # Public product address: the URL segment selects the record, and the
            # resolver only ever matches records the recorded consent already
            # names, so an unconsented product answers like a missing one: the same
            # visitor notice the id address gives, in the visitor's language, with
            # the way back to the shop. The page row is read first, so a workspace
            # whose product page is unpublished still gets the plain 404.
            route_item = await _route_item_by_slug(db, row.tid, route_slug)
            if route_item is None:
                # An address the product used to answer on (its name's address before it
                # got one of its own, or an address it has since changed) moves to the
                # one it answers on now, like the old /product/p/<id> shape does.
                moved = await _moved_product_slug(db, row.tid, route_slug)
                if moved:
                    return RedirectResponse(f"/site/{slug}/product/{moved}{lang_suffix}", status_code=301)
                # Still a 404 (the item is gone as far as search is concerned), but one
                # that leads on: to the shop, and to the product's category when that is
                # still on the site.
                links = await _product_notice_links(db, host, slug, row.tid, route_slug,
                                                    has_home=site_root is not None)
                return notice(wording=_PRODUCT_NOTICE, links=links, own_title=True)
            kind = "p"
        if route_slug is None and kind == "p" and page_path == "product":
            # The canonical product address is /product/<slug> (owner decision). The
            # page-scoped /product/p/<id> shape stays reachable so old links and a
            # changed slug keep working, and answers here with a permanent redirect to
            # the canonical address. The page row is read first, so a workspace whose
            # product page is unpublished still gets the plain 404 rather than a
            # redirect into one.
            canonical_slug = await _public_slug_for_item(db, row.tid, route_item)
            if canonical_slug:
                return RedirectResponse(f"/site/{slug}/product/{canonical_slug}{lang_suffix}", status_code=301)
        if not row.allow_data:
            # Synthetic scope: enforceable boundary - no bound/provider nodes, no
            # off-host destinations, and chrome only from the activation row's own
            # synthetic theme. Shared business profile settings are never read.
            if not _synthetic_ok(page.published_tree, host):
                raise _not_found()
        # Maintenance tracking (design D4): a one-time ?tr= token is spent here, on a
        # real GET only (HEAD must not burn it), then the tenant is bound again
        # because the commit that persists the spend clears the transaction-local
        # binding. A spent, expired or unknown token renders the plain form.
        track = {"post_base": f"/track/{slug}/{page_path}",
                 "not_found": request.query_params.get("trn") == "1", "result": None,
                 # After an answer to a price: its token was spent or out of time, or the price had changed.
                 "expired": request.query_params.get("tre") == "1",
                 "price_changed": request.query_params.get("trc") == "1"}
        tr_token = request.query_params.get("tr")
        if tr_token and request.method == "GET":
            from .public_track import _has_block, consume_lookup
            if _has_block(page.published_tree):
                track["result"] = await consume_lookup(db, tr_token)
                await db.commit()
                await bind_tenant(db, row.tid)
        # Storefront accounts (D11): which of the Account block's three states this
        # visitor gets. A session cookie decides "signed in"; the redirect marker
        # decides "code entry"; anything else is signed out. A refresh of the
        # sliding expiry commits, so the tenant is bound again afterwards.
        account = None
        checkout_prefill = None
        services_data = None
        needs_account = _has_account_block(page.published_tree)
        needs_addresses = _has_address_block(page.published_tree)
        needs_orders = _has_orders_block(page.published_tree)
        needs_wishlist = _has_wishlist_block(page.published_tree)
        needs_cards = _has_card_block(page.published_tree)
        needs_checkout = _has_checkout_block(page.published_tree)
        from app.platform.site.storefront.shop import has_shop_block
        needs_shop = has_shop_block(page.published_tree)
        shop_extra = None
        if (needs_account or needs_addresses or needs_orders or needs_wishlist
                or needs_cards or needs_checkout or needs_shop):
            token = (getattr(request, "cookies", None) or {}).get(f"mizan_acct_{slug}")
            visitor, wrote = await read_visitor(db, token)
            if wrote:
                await db.commit()
                await bind_tenant(db, row.tid)
            marker = request.query_params.get("account")
            state = "signed_in" if visitor else (
                "code_entry" if marker in ("sent", "wait", "bad") else "signed_out")
            account = {
                "post_base": f"/account/{slug}/{page_path}",
                "state": state,
                "error": marker == "bad",
                "name": (visitor or {}).get("name"),
                "phone": (visitor or {}).get("phone_e164"),
                "marker": marker,
            }
            if state == "code_entry":
                account["code"] = await _code_sent(db, request, slug, row)
            if needs_addresses and visitor:
                saved = (await db.execute(text(
                    "SELECT id, label, recipient_name, phone_e164, address_text, is_default"
                    " FROM site_customer_addresses WHERE tenant_id = :tid AND customer_id = :c"
                    " ORDER BY is_default DESC, created_at NULLS LAST, id"
                ), {"tid": row.tid, "c": visitor["customer_id"]})).all()
                account["addresses"] = [dict(r._mapping) for r in saved]
            if needs_orders and visitor:
                from app.platform.site.customer_orders import read_orders
                account["orders"] = await read_orders(db, visitor["phone_e164"],
                                                      visitor["customer_id"])
            if needs_wishlist and visitor:
                from app.platform.site.wishlist import read_wishlist
                account["wishlist"] = await read_wishlist(db, row.tid, visitor["customer_id"])
            if needs_checkout and visitor:
                checkout_prefill = await _checkout_prefill(db, visitor["customer_id"])
            if needs_shop and row.allow_data:
                # The cards' hearts: a signed-in visitor's saved products are pressed, and a
                # visitor who is not signed in is sent to the account page to sign in.
                wished = []
                if visitor:
                    from app.platform.site.wishlist import read_wishlist
                    wished = [w.get("product_id") for w in await read_wishlist(db, row.tid, visitor["customer_id"])
                              if isinstance(w, dict)]
                shop_extra = {"wished": wished,
                              "account_href": await _function_page_path(db, host, slug, row.tid, "account"),
                              "shop_path": await _shop_page_path(db, host, slug, row.tid),
                              "category_path": await _category_page_path(db, host, slug, row.tid),
                              # The product page's warranty and returns lines link to the policies.
                              "policies_href": "/policies" if kind == "p" and await _activation(
                                  db, host, slug, "policies") is not None else None}
        # The services catalogue is not account data: it is the merchant's published
        # selection, so it reads in connected scope only (a synthetic activation has
        # no connected data by definition) and needs no session.
        if _has_services_block(page.published_tree) and row.allow_data:
            # The offerings follow the page's own language, so an English page never shows
            # Arabic service names.
            services_data = await _services_items(db, row.tid,
                                                  with_keys=_has_request_block(page.published_tree),
                                                  language=_page_language(page.titles,
                                                                          request.query_params.get("lang")))
            if not services_data["items"] and page_path != "services" and await _services_off(db, row.tid):
                services_data["off"] = True  # its own page still says that there are none
            service_q = request.query_params.get("service")
            if isinstance(services_data, dict) and isinstance(service_q, str) and _SERVICE_KEY.fullmatch(service_q):
                # Matched against the published options at render time; a key that is not
                # one of them selects nothing.
                services_data = {**services_data, "preselect": service_q.lower()}
            error_q = request.query_params.get("form_error")
            if isinstance(services_data, dict) and isinstance(error_q, str) and PAGE_NODE_ID.fullmatch(error_q):
                services_data = {**services_data, "error_node": error_q}
                if request.query_params.get("form_field") == "phone":  # the country's phone rule refused it
                    services_data["error_field"] = "phone"
            sent_ref = request.query_params.get("ref")
            if isinstance(services_data, dict) and isinstance(sent_ref, str) and _ENQUIRY_REF.fullmatch(sent_ref):
                # Only echoed back, escaped, in the success message. It is never looked up.
                services_data = {**services_data, "sent_ref": sent_ref}
        # The shopping path's own links: a cart leads on to checkout, and an accepted add
        # says so with a link to the cart. Both point at this site's published pages that
        # carry those blocks, looked up only when the page will use the answer.
        checkout_href = None
        if row.allow_data and _find_cart(page.published_tree) is not None:
            checkout_href = await _function_page_path(db, host, slug, row.tid, "checkout")
            if checkout_href == f"/{page_path}":
                checkout_href = None  # the checkout form is on this very page
        # The checkout names what it can't order and leads back to the cart to change it.
        from .. import checkout_cookie
        checkout_cart, checkout_typed, form_typed = None, {}, {}
        if request.query_params.get("form_error"):
            from .public_forms import TYPED_LIMITS
            form_typed = checkout_cookie.read(request, TYPED_LIMITS, checkout_cookie.FORM)
        if row.allow_data and _find_cart(page.published_tree, "checkout") is not None:
            from .public_cart import DRAFT_LIMITS
            checkout_typed = checkout_cookie.read(request, DRAFT_LIMITS)
            checkout_cart = await _function_page_path(db, host, slug, row.tid, "cart")
            if checkout_cart == f"/{page_path}":
                checkout_cart = None  # the cart is on this very page
        cart_added = None
        cart_href = None
        added_q = request.query_params.get("cart_added")
        if isinstance(added_q, str) and _SERVICE_KEY.fullmatch(added_q):
            cart_added = added_q.lower()
            cart_href = await _function_page_path(db, host, slug, row.tid, "cart")
        try:
            suffix = "" if route_item is None else f"/{kind}/{route_item}"
            # The canonical is the address the owner named for the record: the slug
            # address when the visitor arrived through it, never the id shape the
            # page-scoped route uses internally.
            if at_root:
                canonical = f"https://{host}{base or '/'}"
            elif route_slug is not None:
                canonical = f"https://{host}{base}/{page_path}/{route_slug}"
            else:
                canonical = f"https://{host}{base}/{page_path}{suffix}"
            html = await _render_public(
                db, page, theme, row.tid,
                canonical,
                link_base=lang_base,
                prefixed=clean,
                category_segments=categories.by_id,
                query=request.query_params.get("q"),
                lang_override=request.query_params.get("lang"),
                route_item=route_item,
                route_kind=kind,
                form_action_base=f"/forms/{slug}/{page_path}",
                form_sent=request.query_params.get("form_sent"),
                form_error=request.query_params.get("form_error"),
                form_field=request.query_params.get("form_field"),
                form_typed=form_typed,
                country=countries.known(getattr(row, "country", None)),
                here=_here(request),
                cart_cookie=(getattr(request, "cookies", None) or {}).get("mizan_cart"),
                cart_set_base=f"/cart/{slug}/{page_path}/set",
                cart_allow_data=bool(row.allow_data),
                cart_error=request.query_params.get("cart_error"),
                cart_added=cart_added,
                cart_href=cart_href,
                checkout_href=checkout_href,
                cart_add_base=f"/cart/{slug}/{page_path}/add",
                checkout={"post_base": f"/cart/{slug}/{page_path}/checkout",
                          "ordered": request.query_params.get("ordered"),
                          "order_token": request.query_params.get("t"),
                          "prefill": checkout_prefill, "cart_href": checkout_cart,
                          **({"draft": checkout_typed} if checkout_typed else {})},
                track=track,
                account=account,
                services=services_data,
                site_root=site_root,
                listing_page=_listing_page(request),
                pagination_base=f"{lang_base}/{page_path}",
                # Site chrome, like the menu: every page of the site shows the same category bar.
                categories=await _shop_categories(db, host, slug, row.tid, theme),
                shop_params=request.query_params,
                shop_extra=shop_extra,
                indexable=indexable,
            )
        except RouteRecordUnavailable:
            return notice()
        except (SourceUnavailable, ProjectionInvalid, ValueError) as exc:
            # The client response stays opaque on purpose; the operator needs the reason.
            logger.warning("public page render unavailable: %s: %s", type(exc).__name__, exc)
            raise _unavailable() from None
        if indexable:
            from .public_robots import allow_indexing
            allow_indexing(request)
        return HTMLResponse(html, headers=_HEADERS)
    finally:
        current_tenant_id.set(None)
