"""The Simple Studio's one-button publish and its plain checklist (ADR-017 D5, Phase 2).

`GET /site/simple/publish` says what one press of «انشر» would do: the pages with changes that
are not public yet, the home page it would mark, and a short checklist computed here from the
records the site reads. `POST /site/simple/publish` does it.

One press, one transaction. Every page with unpublished changes is published, in an order that
puts the product and category pages before the pages that link to them, and is made public: a
page that reads business data through the connected-data approval (the button carries that
audience wording, so pressing it is the approval), a static page through ordinary public access.
The existing per-page steps do the work (`site_service.publish`, `set_connected_data_access`,
`set_public_access`, `set_home_page`) with `commit=False`, so their validation, dry runs and route
probes run unchanged, and the first refusal rolls back every page before anything is committed.
The visitor never sees half a site: either every page goes out, or none does and the live site
stays exactly as it was. (The ADR sketched one commit per page; one transaction is the
"no half-published site" rule made literal, and the work per page is the same.)

Never touched: archived pages, pages the owner made private (an activation row switched off),
and kit pages for something the owner no longer sells that were never published.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import String, cast, exists, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.site import service as site_service
from app.platform.site import stand_ins
from app.platform.site.data_reads import data_read_sources, has_data_reads
from app.platform.site.simple import sample_text
from app.platform.site.storefront.shop import CATEGORY_PAGE
from app.platform.tenancy.context import current_tenant_id

from . import contact_phone, kit, menu, search, titles
from .service import MSG_STALE, SERVICES_PATH, SITE_LIMIT, Snapshot, _marks, load_snapshot, state_token

log = logging.getLogger(__name__)

MSG_WORDING = "صيغة النشر اتغيّرت. افتح الصفحة تاني قبل ما تنشر."
MSG_BLOCKED = "لسه فيه حاجة لازم تتصلّح قبل النشر: {items}."
MSG_FAILED_PAGE = "مقدرناش ننشر صفحة «{page}»، فما نشرناش أي صفحة والموقع زي ما هو. {hint}"
MSG_FAILED = "مقدرناش ننشر الموقع، فما نشرناش أي صفحة والموقع زي ما هو. جرّب تاني أو كلّم الدعم."
HINT_DATA = "البيانات اللي الصفحة بتعرضها (منتجات أو خدمات) مش متاحة للموقع دلوقتي. راجع «يظهر في الموقع» في المنتجات."
HINT_LINK = "فيها لينك لمكان برّه موقعك. شيله أو غيّره من الوضع المتقدّم."
HINT_OTHER = "افتح الصفحة في الوضع المتقدّم وشوف إيه اللي فيها."

MSG_ADD_SERVICE = "ضيف خدمة واحدة على الأقل من الدعم الفني"

# The labels the blocking message names, in the owner's words.
MUST_NAMES = {"products": "المنتجات", "pages": "الصفحات", "services": "الخدمات", "offsite": "لينك لبرّه موقعك",
              "menu": "القائمة", "reviews": "كلام مثال مكان كلام العملاء"}

# Pages a site links to by role: the product page first (cards link to /product/<slug> only
# once it is published), then the category page, then everything else, the home page last.
FIRST = ("product", "category")


@dataclass
class Entry:
    page: object
    role: str | None
    reason: str              # new | changed | not_public | needs_approval
    private: bool = False    # an activation row the owner switched off: publish, stay private


@dataclass
class Survey:
    host: str
    slug: str | None
    activations: dict
    pending: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    live_pages: list = field(default_factory=list)   # pages visitors get after a publish
    home: object | None = None                       # the page a publish marks as home
    has_home: bool = False
    chrome: str | None = None                        # the menu draft: "pending", "conflict" or None


# --- What a press would do ------------------------------------------------------------

async def _activations(db: AsyncSession, host: str, slug: str | None) -> dict:
    if not host or not slug:
        return {}
    rows = (await db.execute(text(
        "SELECT page_path, enabled, allow_connected_data, approved_sources FROM site_activation"
        " WHERE host = :h AND slug = :s"), {"h": host, "s": slug})).all()
    return {row.page_path: row for row in rows}


async def _host_and_slug(db: AsyncSession) -> tuple[str, str | None]:
    try:
        slug = await site_service._site_slug(db)
    except HTTPException:
        return "", None
    return site_service._public_host_for(slug) or "", slug


def _tree(page):
    return page.draft_tree if page.draft_tree is not None else page.published_tree


def _changed(page) -> bool:
    return (page.published_tree is None or page.status != "published"
            or page.draft_tree != page.published_tree
            or dict(page.titles or {}) != dict(page.published_titles or page.titles or {}))


def _not_wanted(snap: Snapshot) -> set[str]:
    """Kit roles the current answers no longer build (services switched off, say)."""
    answers = (snap.record or {}).get("answers")
    if not isinstance(answers, dict) or not isinstance(answers.get("sells"), dict):
        return set()
    try:
        facts = {"has_inventory": snap.has_inventory, "has_helpdesk": snap.has_helpdesk, "has_tracking": snap.has_tracking,
                 "categories": [1] if snap.category_count else []}
        wanted, _ = kit.wanted_roles(answers, facts)
    except (KeyError, TypeError):
        return set()
    return set(kit.ROLES) - set(wanted)


def survey(snap: Snapshot, host: str, slug: str | None, activations: dict) -> Survey:
    marks = _marks(snap)
    unwanted = _not_wanted(snap)
    out = Survey(host=host, slug=slug, activations=activations)
    for page in snap.pages:
        mark = marks.get(str(page.id))
        role = mark.get("role") if isinstance(mark, dict) else None
        if page.status == "archived":
            out.skipped.append({"page": page, "role": role, "reason": "archived"})
            continue
        if _tree(page) is None:
            out.skipped.append({"page": page, "role": role, "reason": "empty"})
            continue
        if role in unwanted and page.published_tree is None:
            out.skipped.append({"page": page, "role": role, "reason": "not_wanted"})
            continue
        row = activations.get(page.slug)
        private = row is not None and not row.enabled
        if _changed(page):
            out.pending.append(Entry(page, role, "new" if page.published_tree is None else "changed", private))
        elif host and row is None:
            out.pending.append(Entry(page, role, "not_public"))
        elif (host and row is not None and row.enabled and has_data_reads(page.published_tree)
              and (not row.allow_connected_data
                   or not set(data_read_sources(page.published_tree)) <= set(row.approved_sources or []))):
            out.pending.append(Entry(page, role, "needs_approval"))
        if not private:
            out.live_pages.append((page, role))
    out.has_home = any(p.is_home and p.status == "published" and p.published_tree is not None for p in snap.pages)
    if menu.conflict(snap):
        out.chrome = "conflict"
    elif menu.pending(snap):
        out.chrome = "pending"
    if not out.has_home:
        live = [p for p, _ in out.live_pages]
        by_role = {role: p for p, role in out.live_pages if role}
        out.home = by_role.get("home") or next((p for p in live if p.slug == "home"), None) \
            or next((p for p in live if p.is_home), None)
    return out


def _path(href: str) -> str:
    cut = href.split("#")[0].split("?")[0]
    if len(cut) > 1:
        cut = cut.rstrip("/")
    return cut or "/"


def internal_targets(tree, settings: dict | None) -> list[str]:
    """Every site-relative link a page and the header and footer carry (deadLinks.ts)."""
    out: list[str] = []

    def walk(node):
        if not isinstance(node, dict):
            return
        here = set()
        for fields in (node.get("content") or {}).values():
            if isinstance(fields, dict) and isinstance(fields.get("href"), str):
                here.add(fields["href"])
        out.extend(sorted(here))
        for child in node.get("children") or []:
            walk(child)

    def hrefs(value):
        for item in value if isinstance(value, list) else []:
            if isinstance(item, dict) and isinstance(item.get("href"), str):
                out.append(item["href"])

    walk(tree)
    header = (settings or {}).get("header") or {}
    footer = (settings or {}).get("footer") or {}
    if isinstance(header, dict):
        for key in ("links", "actions", "bar_links"):
            hrefs(header.get(key))
    if isinstance(footer, dict):
        hrefs(footer.get("links"))
        for group in footer.get("groups") or []:
            if isinstance(group, dict):
                hrefs(group.get("links"))
    return [h for h in out if h.startswith("/") and not h.startswith("//")]


def dead_links(targets, slugs: set[str], has_home: bool) -> int:
    """Links with no page behind them after the publish. A route address (/product/<slug>,
    /category/c/<id>) is served by the page its first segment names."""
    dead = 0
    for href in targets:
        path = _path(href)
        if path == "/":
            dead += 0 if has_home else 1
            continue
        if path.strip("/").split("/")[0] not in slugs:
            dead += 1
    return dead


def link_order(entries: list[Entry], pages=None) -> list[Entry]:
    """Pages other pages link to go first, the home page last; otherwise the build's order.
    `pages`: every page visitors get after the publish, whose links count (default: entries)."""
    linked_by = {e.page.slug: 0 for e in entries}
    for page in (pages if pages is not None else [e.page for e in entries]):
        for href in internal_targets(_tree(page), None):
            target = _path(href).strip("/").split("/")[0]
            if target in linked_by and target != page.slug:
                linked_by[target] += 1

    def key(pair):
        index, e = pair
        role = e.role or (e.page.slug if e.page.slug in FIRST + ("home",) else None)
        if role in FIRST:
            return (0, FIRST.index(role), index)
        if role == "home" or e.page.is_home:
            return (3, 0, index)
        return (1 if linked_by.get(e.page.slug) else 2, -linked_by.get(e.page.slug, 0), index)

    return [e for _, e in sorted(enumerate(entries), key=key)]


# --- Untranslated text --------------------------------------------------------------

def _declared(content, lang: str) -> bool:
    return isinstance(content, dict) and content.get(lang) is not None


def _has_copy(node: dict, lang: str) -> bool:
    fields = (node.get("content") or {}).get(lang)
    return isinstance(fields, dict) and any(isinstance(v, str) and v.strip() for v in fields.values())


def _preset_covered(node: dict, lang: str) -> bool:
    from app.platform.site.render import _PRESET_COPY
    keys = _PRESET_COPY.get(str(node.get("type")))
    if not keys or lang not in ("ar", "en"):
        return False
    for other, fields in (node.get("content") or {}).items():
        if other == lang or not isinstance(fields, dict):
            continue
        for key, pair in keys.items():
            value = fields.get(key)
            if isinstance(value, str) and value.strip():
                default = pair[0] if other == "ar" else pair[1] if other == "en" else None
                if value != default:
                    return False
    return True


def walk_gaps(tree, languages, visit) -> None:
    """Call visit(node, present, missing) for every element whose copy exists in some site
    languages and not in others, by the Studio's contentLang rule (copy filled from data and an
    interactive block's untouched preset line are not gaps)."""
    seen = [0]

    def walk(node, from_parent):
        seen[0] += 1
        if not isinstance(node, dict) or seen[0] > 2000:
            return
        data = set(from_parent)
        bindings, repeat, card = node.get("bindings"), node.get("repeat"), node.get("card")
        for lang in languages:
            if isinstance(bindings, dict) and _declared(bindings.get("content"), lang):
                data.add(lang)
            if isinstance(repeat, dict) and not repeat.get("slots") and _declared(repeat.get("content"), lang):
                data.add(lang)
        present = [lang for lang in languages
                   if _has_copy(node, lang) or lang in data or _preset_covered(node, lang)]
        missing = [lang for lang in languages if lang not in present]
        if present and missing:
            visit(node, present, missing)
        targets = set()
        if isinstance(card, dict) and isinstance(card.get("content"), dict):
            for plan in card["content"].values():
                if isinstance(plan, dict) and isinstance(plan.get("targets"), dict):
                    targets.update(v for v in plan["targets"].values() if isinstance(v, str))
        repeated = ([lang for lang in languages if _declared(repeat.get("content"), lang)]
                    if isinstance(repeat, dict) and repeat.get("slots") else [])
        for child in node.get("children") or []:
            walk(child, languages if isinstance(child, dict) and child.get("id") in targets else repeated)

    walk(tree, [])


def missing_copy_counts(tree, languages=("ar", "en")) -> dict:
    """Elements whose copy exists in one site language and not in another: the same count as
    the Studio's contentLang.missingCopyCounts."""
    counts = {lang: 0 for lang in languages}

    def visit(_node, _present, missing):
        for lang in missing:
            counts[lang] += 1
    walk_gaps(tree, languages, visit)
    return counts


def _chrome_gaps(settings: dict, languages) -> dict:
    """Header and footer labels written in one site language only."""
    counts = {lang: 0 for lang in languages}

    def check(labels):
        if not isinstance(labels, dict):
            return
        have = [lang for lang in languages if isinstance(labels.get(lang), str) and labels[lang].strip()]
        if have:
            for lang in languages:
                if lang not in have:
                    counts[lang] += 1

    header, footer = settings.get("header") or {}, settings.get("footer") or {}
    for key in ("links", "bar_links", "actions"):
        for item in header.get(key) or [] if isinstance(header, dict) else []:
            if isinstance(item, dict):
                check(item.get("labels"))
    if isinstance(footer, dict):
        for item in footer.get("links") or []:
            if isinstance(item, dict):
                check(item.get("labels"))
        for line in footer.get("lines") or []:
            check(line)
        for group in footer.get("groups") or []:
            if isinstance(group, dict):
                check(group.get("title_labels"))
                for item in group.get("links") or []:
                    if isinstance(item, dict):
                        check(item.get("labels"))
    return counts


def site_languages(snap: Snapshot, pages) -> list[str]:
    answers = (snap.record or {}).get("answers")
    if isinstance(answers, dict) and isinstance(answers.get("languages"), list):
        langs = [lang for lang in ("ar", "en") if lang in answers["languages"]]
        if langs:
            return langs
    found = {lang for page in pages for lang in (page.titles or {}) if lang in ("ar", "en")}
    return [lang for lang in ("ar", "en") if lang in found] or ["ar"]


# --- The checklist --------------------------------------------------------------------

def _item(id_, level, ok, *, count=None, fix=None, **extra) -> dict:
    return {"id": id_, "level": level, "ok": bool(ok), "count": count, "fix": fix, **extra}


MAX_NAMED = 8
SIMPLE_ANSWERS = {"kind": "simple", "screen": "answers"}
SIMPLE_REBUILD = {"kind": "simple", "screen": "rebuild"}
SIMPLE_MENU = {"kind": "simple", "screen": "menu"}
SIMPLE_TRANSLATE = {"kind": "simple", "screen": "translate"}
SIMPLE_PRODUCTS = {"kind": "simple", "screen": "products", "filter": "off"}
SIMPLE_NO_PHOTO = {"kind": "simple", "screen": "products", "filter": "no_photo"}
ERP_PRODUCTS = {"kind": "erp", "path": "/products"}
ERP_HELPDESK = {"kind": "erp", "path": "/helpdesk"}
ERP_CATALOGUE = {"kind": "erp", "path": "/settings/services"}  # where helpdesk/settings.json puts `service_catalog`
ERP_MODULES = {"kind": "erp", "path": "/modules"}
ACTION_SERVICES = {"kind": "action", "action": "services"}


def _advanced(page=None) -> dict:
    return {"kind": "advanced", "page_id": str(page.id) if page is not None else None}


async def _products_item(db: AsyncSession, snap: Snapshot) -> list[dict]:
    from app.activities.general.modules.inventory.models.product import Product
    from app.activities.general.modules.inventory.storefront import cards
    from app.activities.general.modules.inventory.storefront import simple as switches
    tid = current_tenant_id.get()
    try:
        records = await switches.load_records(db, tid)
    except HTTPException:
        return [_item("products", "must", False, count=0, reason="stored_invalid", fix=_advanced())]
    active = await switches.active_filing(db, tid, [*records.publication["products"], *records.policy["products"]])
    on_site = [x for x in records.publication["products"] if x in active]
    categories = {active[x][0] for x in on_site if active[x][0] is not None}
    v4 = records.recorded_schema in cards.LINKED
    reason = None if v4 and on_site else ("consent" if not v4 else "none_on_site")
    items = [_item("products", "must", reason is None, count=len(on_site), categories=len(categories),
                   reason=reason, fix=SIMPLE_ANSWERS if reason == "consent" else SIMPLE_PRODUCTS)]
    if reason:  # with no product on the site there is no price or photo to speak of
        return items
    policy = records.policy
    items.append(_item("prices", "can_wait", policy["show_price"], value=policy.get("currency"), fix=SIMPLE_ANSWERS))
    no_photo = 0
    if on_site:
        from app.framework.files import WorkspaceFile
        has_image = exists().where(
            WorkspaceFile.tenant_id == Product.tenant_id, WorkspaceFile.kind == "product_image",
            WorkspaceFile.owner_id == cast(Product.id, String), WorkspaceFile.url == Product.image_url,
            WorkspaceFile.content_type.in_(switches.IMAGE_TYPES))
        no_photo = int(await db.scalar(select(func.count()).select_from(Product).where(
            Product.tenant_id == tid, Product.id.in_(on_site), ~has_image)) or 0)
    if not policy["show_image"]:
        items.append(_item("photos", "can_wait", False, count=no_photo, reason="off", fix=SIMPLE_ANSWERS))
    else:
        items.append(_item("photos", "can_wait", no_photo == 0, count=no_photo, fix=SIMPLE_NO_PHOTO))
    return items


def _phone(snap: Snapshot) -> str:
    answers = (snap.record or {}).get("answers") or {}
    number = answers.get("whatsapp") if isinstance(answers, dict) else None
    return (number or snap.store_phone or "").strip()


def _services_item(snap: Snapshot, user) -> dict:
    """The site has a services block: what it shows, and else the one place that mends it. It stops the publish only
    when this user can open that place: nobody is asked for something he has no way to give."""
    from app.activities.general.modules.helpdesk.storefront import provider
    from app.framework.storefront_runtime import SourceUnavailable
    from app.platform.permissions.access import can

    def may(perm: str) -> bool:
        return user is None or can(user, perm)
    active = {str(x) for x in snap.offerings} if snap.has_helpdesk else set()
    try:
        policy = provider.service_policy(snap.h_row.value if snap.h_row else None)
        offered = len(active & {str(x) for x in (policy or {}).get("offerings", ())})
    except SourceUnavailable:
        policy, offered = None, 0
    on = snap.has_helpdesk and snap.helpdesk_catalog_on
    if not snap.has_helpdesk:
        fix, able = ERP_MODULES, False  # a module is the owner's choice: the site goes out without its services
    elif not on:
        fix, able = ERP_CATALOGUE, may("settings")
    elif active:  # services the site was built before, or without: one tap shows them (service.show_services)
        fix, able = ACTION_SERVICES, may("helpdesk:manage") and len(active) <= SITE_LIMIT
    else:
        fix, able = ERP_HELPDESK, may("helpdesk:manage")
    ok = on and offered > 0
    # Added after the site was made, or taken off it: never put there by themselves, only by the same tap.
    left = len(active) - offered if ok else 0
    if left:
        return _item("services", "can_wait", False, count=offered, module=True, catalog=True, existing=len(active), left=left,
                     fix=ACTION_SERVICES if able else None, agree=policy["schema"] != provider.SCHEMA_V1)
    if not ok and snap.services_off:  # his word, not a fault; their page stays in the menu until he takes it out
        linked = menu.in_menu(menu.effective(snap), SERVICES_PATH)
        return _item("services", "can_wait", True, count=0, module=snap.has_helpdesk, catalog=snap.helpdesk_catalog_on, existing=len(active),
                     off=True, in_menu=linked, taken_out=not linked and bool((snap.record or {}).get(menu.TAKEN)), fix=fix if able else None,
                     agree=(policy or {}).get("schema") != provider.SCHEMA_V1)
    # `agree`: the owner never said services may show, so the tap is that word and says what will show.
    return _item("services", "must" if ok or able else "can_wait", ok, count=offered, module=snap.has_helpdesk,
                 catalog=snap.helpdesk_catalog_on, existing=len(active), fix=fix if ok or able or fix is ERP_MODULES else None,
                 may_hide=not ok, agree=(policy or {}).get("schema") != provider.SCHEMA_V1)


async def checklist(db: AsyncSession, snap: Snapshot, sv: Survey, user=None) -> list[dict]:
    live = [page for page, _ in sv.live_pages]
    sources = {source for page in live for source in data_read_sources(_tree(page))}
    reads_inventory = any(s.startswith("inventory.") for s in sources)
    reads_helpdesk = any(s.startswith("helpdesk.") for s in sources)
    items: list[dict] = []
    if snap.has_inventory and reads_inventory:
        items += await _products_item(db, snap)

    languages = site_languages(snap, live)
    if len(languages) > 1:
        missing = {lang: 0 for lang in languages}
        for page in live:
            counts = missing_copy_counts(_tree(page), languages)
            for lang in languages:
                if lang not in (page.titles or {}):
                    counts[lang] += 1
            for lang in languages:
                missing[lang] += counts[lang]
        chrome = _chrome_gaps(menu.effective(snap), languages)
        for lang in languages:
            missing[lang] += chrome[lang]
        total = sum(missing.values())
        items.append(_item("translation", "can_wait", total == 0, count=missing.get("en", 0),
                           count_ar=missing.get("ar", 0), fix=SIMPLE_TRANSLATE))

    phone = _phone(snap)
    items.append(_item("phone", "can_wait", bool(kit.whatsapp_digits(phone)), value=phone or None,
                       wa=kit.whatsapp_digits(phone), fix=SIMPLE_ANSWERS))

    slugs = {page.slug for page in live} | {address for address, _ in snap.module_pages}
    has_home = sv.has_home or sv.home is not None
    product_page = "product" in slugs or not reads_inventory or not snap.has_inventory
    linked = [h for page in live for h in internal_targets(_tree(page), None)]
    linked += internal_targets(None, menu.effective(snap))
    category_page = "category" in slugs or not any(_path(h).startswith("/category/") for h in linked)
    missing_pages = [slug for slug, ok in (("product", product_page), ("category", category_page)) if not ok]
    items.append(_item("pages", "must" if missing_pages else "can_wait", not missing_pages and has_home,
                       count=len(live), pending=len(sv.pending), missing=missing_pages, home=has_home,
                       fix=SIMPLE_REBUILD))

    # Two main headings on the home page: its title card above the hero (titles.py).
    home = titles.home_page(sv)
    card = titles.title_card(_tree(home), home.titles) if home is not None else None
    if card is not None:
        items.append(_item("home_title", "can_wait", False, count=card["count"], title=card["title"],
                           hero=card["hero"], page=home.slug,
                           fix={"kind": "action", "action": "home_title", "node_id": card["node_id"]}))

    # Inner pages that open with their own main heading instead of a title band (ADR-020 D9), each
    # offered on its own row with the heading the band would print.
    bands = titles.band_pages(sv)
    if bands:
        items.append(_item("title_bands", "can_wait", False, count=len(bands),
                           pages=[{"id": str(page.id), "titles": page.titles, "heading": card["title"]}
                                  for page, card in bands][:8],
                           fix={"kind": "action", "action": "title_bands"}))

    # Our words in a customer's place: they stop the press, unless they are out already, where visitors don't get them.
    said = [(p, stand_ins.added(_tree(p), p.published_tree, languages), stand_ins.sections(_tree(p))) for p in live]
    page, new, old = next((row for row in said if row[1]), None) or next((row for row in said if row[2]), (None, [], []))
    if page is not None:
        named = [title for _, new_there, _ in said for title, _ in new_there] if new else [title for _, _, there in said for title in there]
        items.append(_item("reviews", "must" if new else "can_wait", False, count=len(named), titles=named[:MAX_NAMED],
                           fix={"kind": "simple", "screen": "edit", "page_id": str(page.id)}))

    page, sampled = sample_text.survey(live, _tree)
    if page is not None:
        items.append(_item("sample_text", "can_wait", False, count=len(sampled), titles=sampled[:MAX_NAMED],
                           fix={"kind": "simple", "screen": "edit", "page_id": str(page.id)}))

    # Contact forms that don't ask for a phone, so their messages can't be answered on WhatsApp.
    contact = contact_phone.survey(live)
    if contact is not None:
        items.append(_item("contact_phone", "can_wait", contact["draft"], count=contact["count"],
                           on_page=contact["page"], draft=contact["draft"],
                           fix=None if contact["draft"] else {"kind": "action", "action": "contact_phone"}))

    worst, worst_dead, total = None, 0, 0
    for page in live:
        dead = dead_links(internal_targets(_tree(page), None), slugs, has_home)
        total += dead
        if dead > worst_dead:
            worst, worst_dead = page, dead
    total += dead_links(internal_targets(None, menu.effective(snap)), slugs, has_home)
    items.append(_item("links", "can_wait", total == 0, count=total, fix=_advanced(worst)))

    # The menu: how many links it has, which visitor pages nothing links to, and its draft.
    chrome = menu.effective(snap)
    header_links = (chrome.get("header") or {}).get("links") or [] if isinstance(chrome.get("header"), dict) else []
    reachable = menu.linked_paths(chrome)
    unlinked = [page for page, role in sv.live_pages
                if (role or (page.slug if page.slug in menu.JOIN_ROLES else None)) in menu.JOIN_ROLES
                and "/" + page.slug not in reachable
                and not (snap.services_off and "/" + page.slug == SERVICES_PATH)]
    # The draft can hold «يظهر في جوجل» alone: that is not a change to the menu.
    menu_draft = sv.chrome == "pending" and search.without_seo(chrome) != search.without_seo(snap.settings_value)
    items.append(_item("menu", "must" if sv.chrome == "conflict" else "can_wait",
                       sv.chrome != "conflict" and not unlinked, count=len(header_links),
                       draft=menu_draft, conflict=sv.chrome == "conflict",
                       unlinked=[(p.titles or {}).get("ar") or (p.titles or {}).get("en") or p.slug for p in unlinked],
                       fix=SIMPLE_MENU))

    # A page about to go out with a link off the site is refused by publish (the visitor
    # contract allows only this site's own addresses): say so before the press, by name.
    if sv.host:
        offsite = [e.page for e in sv.pending if e.reason in ("new", "changed")
                   and site_service.synthetic_scope_violations(e.page.draft_tree, sv.host, include_bound=False)]
        if offsite:
            first = offsite[0]
            items.append(_item("offsite", "must", False, count=len(offsite), fix=_advanced(first),
                               page=(first.titles or {}).get("ar") or (first.titles or {}).get("en") or first.slug))

    if reads_helpdesk:
        items.append(_services_item(snap, user))

    # «يظهر في جوجل» (search.py): the owner's choice, off by default, so never a warning. `on` is
    # what «انشر» puts out, `live_on` what visitors get now.
    on = site_service.search_indexable(chrome)
    live_on = site_service.search_indexable(snap.settings_value)
    items.append(_item("google", "can_wait", True, on=on, draft=snap.live and on != live_on,
                       fix={"kind": "action", "action": "google"}))
    return items


def _title(page) -> dict:
    return {k: v for k, v in (page.titles or {}).items() if k in ("ar", "en")}


def _page_view(entry: Entry) -> dict:
    return {"id": str(entry.page.id), "slug": entry.page.slug, "role": entry.role, "titles": _title(entry.page),
            "reason": entry.reason, "private": entry.private}


def public_url(host: str, slug: str | None) -> str | None:
    return site_service.public_address(host, slug) if host and slug else None


async def publish_view(db: AsyncSession, user=None) -> dict:
    snap = await load_snapshot(db)
    host, slug = await _host_and_slug(db)
    sv = survey(snap, host, slug, await _activations(db, host, slug))
    items = await checklist(db, snap, sv, user)
    return _view(snap, sv, items)


def _view(snap: Snapshot, sv: Survey, items: list[dict]) -> dict:
    from app.platform.site.service import AUDIENCE_POLICY_CONNECTED
    published = any(p.published_tree is not None and p.status == "published" for p in snap.pages)
    return {
        "live": snap.live,
        "public_url": public_url(sv.host, sv.slug),
        "published": published,
        "pending": [_page_view(e) for e in sv.pending],
        "chrome": {"pending": sv.chrome is not None, "conflict": sv.chrome == "conflict"},
        "skipped": [{"id": str(s["page"].id), "slug": s["page"].slug, "role": s["role"], "reason": s["reason"]}
                    for s in sv.skipped],
        "home": ({"id": str(sv.home.id), "slug": sv.home.slug} if sv.home is not None else None),
        "checklist": items,
        "blocking": [i["id"] for i in items if i["level"] == "must" and not i["ok"]],
        "audience_version": AUDIENCE_POLICY_CONNECTED,
        "state_token": state_token(snap),
    }


# --- The press ------------------------------------------------------------------------

class PublishFailed(Exception):
    """A refusal after the rollback: the owner's message plus what support needs."""

    def __init__(self, status: int, detail: str, *, page: dict | None = None, reason: str = ""):
        super().__init__(detail)
        self.status, self.detail, self.page, self.reason = status, detail, page, reason

    def body(self) -> dict:
        out = {"detail": self.detail}
        if self.page is not None:
            out["page"] = {"id": self.page["id"], "slug": self.page["slug"]}
        if self.reason:
            out["reason"] = self.reason
        return out


def _hint(reason: str) -> str:
    low = reason.lower()
    if "exposable" in low or "consent" in low or "data source" in low or "unavailable" in low:
        return HINT_DATA
    if "references" in low or "addresses on" in low or "links" in low:
        return HINT_LINK
    return HINT_OTHER


async def _publish_one(db: AsyncSession, sv: Survey, entry: Entry, uid) -> dict:
    from app.platform.site.service import AUDIENCE_POLICY_CONNECTED
    page = entry.page
    row = sv.activations.get(page.slug)
    tree = page.draft_tree if entry.reason in ("new", "changed") else page.published_tree
    bound = has_data_reads(tree)
    steps = []
    if entry.reason in ("new", "changed"):
        if (sv.host and bound and row is not None and row.enabled
                and (not row.allow_connected_data
                     or not set(data_read_sources(tree)) <= set(row.approved_sources or []))):
            # A live page that is about to read data it was not approved for: approve first
            # (the approval covers the draft's sources), so the publish below is not refused.
            await site_service.set_connected_data_access(db, page.id, enabled=True, user_id=uid,
                                                         audience_version=AUDIENCE_POLICY_CONNECTED, commit=False)
            steps.append("approved")
        await site_service.publish(db, page.id, uid, commit=False)
        steps.append("published")
    if not sv.host:
        return {"public": False, "steps": steps}
    if entry.private:
        steps.append("kept_private")
        return {"public": False, "steps": steps}
    if bound:
        await site_service.set_connected_data_access(db, page.id, enabled=True, user_id=uid,
                                                     audience_version=AUDIENCE_POLICY_CONNECTED, commit=False)
        steps.append("connected")
    elif row is not None and row.allow_connected_data and row.enabled:
        steps.append("connected_kept")
    else:
        await site_service.set_public_access(db, page.id, enabled=True, user_id=uid, commit=False)
        steps.append("public")
    return {"public": True, "steps": steps}


async def _bring_linked_categories(db: AsyncSession, snap: Snapshot, pages) -> None:
    """A category a published page leads to is on the site when a product of its is, or its card leads nowhere."""
    if not snap.has_inventory:
        return
    from app.activities.general.modules.inventory.storefront import simple as switches
    linked = {uuid.UUID(m[1]) for page in pages for href in internal_targets(page.published_tree, None)
              if (m := CATEGORY_PAGE.fullmatch(_path(href)))}
    if linked:
        await switches.bring_categories(db, current_tenant_id.get(), categories=linked)


async def publish_all(db: AsyncSession, body, user) -> dict:
    from app.platform.audit import service as audit
    from app.platform.site.service import AUDIENCE_POLICY_CONNECTED
    if body.audience_version != AUDIENCE_POLICY_CONNECTED:
        raise PublishFailed(409, MSG_WORDING)
    # Plain values: a rollback expires every ORM object in the session, and the error path
    # below still has to name the user and the page.
    uid, user_name = user.id, getattr(user, "full_name", None)
    snap = await load_snapshot(db, lock=True)
    host, slug = await _host_and_slug(db)
    sv = survey(snap, host, slug, await _activations(db, host, slug))
    if not sv.pending and sv.home is None and sv.chrome is None:
        # Nothing to do: a second press (or a double tap) gets the same answer as the first.
        await db.rollback()
        return {"result": "nothing_to_publish", "pages": [], "home": None,
                **(await publish_view(db, user))}
    if body.state_token != state_token(snap):
        await db.rollback()
        raise PublishFailed(409, MSG_STALE)
    items = await checklist(db, snap, sv, user)
    blocking = [i for i in items if i["level"] == "must" and not i["ok"]]
    if blocking:
        await db.rollback()
        said = next((i for i in blocking if i["id"] == "reviews"), None)
        if said is not None and len(blocking) == 1:
            raise PublishFailed(409, stand_ins.refusal(said["titles"][0]), reason="checklist:reviews")
        names = [MSG_ADD_SERVICE if i["id"] == "services" and i.get("catalog") and not i.get("existing")
                 else MUST_NAMES.get(i["id"], i["id"]) for i in blocking]
        raise PublishFailed(409, MSG_BLOCKED.format(items="، ".join(names)),
                            reason="checklist:" + ",".join(i["id"] for i in blocking))
    ordered = link_order(sv.pending, [p for p, _ in sv.live_pages]) if sv.pending else []
    results: list[dict] = []
    current = None
    try:
        chrome = None
        if sv.chrome == "pending":
            # The menu and page bottom go out first, so every page published below snapshots
            # the new header and footer into its public activation.
            draft = menu.draft_of(snap.record)
            if snap.settings_row is None:
                from app.platform.site.models import SiteSettings
                db.add(SiteSettings(value=draft))
            else:
                snap.settings_row.value = draft
            snap.record_row.value = json.dumps(menu.without_draft(snap.record), sort_keys=True)
            await db.flush()
            chrome = "published"
        for entry in ordered:
            current = {"id": str(entry.page.id), "slug": entry.page.slug,
                       "name": (entry.page.titles or {}).get("ar") or (entry.page.titles or {}).get("en") or entry.page.slug}
            done = await _publish_one(db, sv, entry, uid)
            results.append({"id": str(entry.page.id), "slug": entry.page.slug, "role": entry.role,
                            "reason": entry.reason, **done})
        current = None
        await _bring_linked_categories(db, snap, [p for p, _ in sv.live_pages])
        home = {"id": str(sv.home.id), "slug": sv.home.slug} if sv.home is not None else None
        if home is not None:
            await site_service.set_home_page(db, sv.home.id, commit=False)
        if chrome and host and slug:
            # Pages this press did not touch render the header and footer from their own
            # activation snapshot: refresh every one of them.
            theme = await site_service.resolved_settings(db)
            await db.execute(text("UPDATE site_activation SET theme = CAST(:theme AS jsonb), updated_at = now()"
                                  " WHERE host = :h AND slug = :s"),
                             {"theme": json.dumps(theme, ensure_ascii=False), "h": host, "s": slug})
        await audit.log(db, "site_simple_publish", "publish", uid, user_name, changes={
            "audience_version": AUDIENCE_POLICY_CONNECTED, "pages": results, "home": home, "chrome": chrome,
            "skipped": [{"id": str(s["page"].id), "slug": s["page"].slug, "reason": s["reason"]} for s in sv.skipped],
            "warnings": [i["id"] for i in items if not i["ok"]]})
        await db.commit()
    except HTTPException as exc:
        await db.rollback()
        reason = str(exc.detail)
        log.warning("simple publish refused on %s: %s", (current or {}).get("slug"), reason)
        await _audit_failure(db, uid, user_name, current, reason)
        status = exc.status_code if exc.status_code in (409, 422) else 422
        if current is None:
            raise PublishFailed(status, MSG_FAILED, reason=reason) from None
        raise PublishFailed(status, MSG_FAILED_PAGE.format(page=current["name"], hint=_hint(reason)),
                            page=current, reason=reason) from None
    except Exception:
        await db.rollback()
        log.exception("simple publish failed on %s", (current or {}).get("slug"))
        await _audit_failure(db, uid, user_name, current, "internal error")
        raise PublishFailed(500, MSG_FAILED, page=current) from None
    view = await publish_view(db, user)
    return {"result": "published", "pages": results, "home": home, **view, "menu": chrome}


async def _audit_failure(db: AsyncSession, uid, user_name, page: dict | None, reason: str) -> None:
    """The refusal is recorded on its own, after the rollback that undid the attempt."""
    from app.platform.audit import service as audit
    try:
        await audit.log(db, "site_simple_publish", "publish_refused", uid, user_name, changes={
            "page": {"id": page["id"], "slug": page["slug"]} if page is not None else None,
            "reason": re.sub(r"\s+", " ", reason)[:500]})
        await db.commit()
    except Exception:  # the audit of a failure must never hide the failure itself
        await db.rollback()
        log.exception("could not audit a refused simple publish")
