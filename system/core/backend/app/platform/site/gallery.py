"""The variant gallery (ADR-021, PLAN M1-06): every section type × variant × state drawn with the
type's fixture, under any theme, language and width. Reviewers open it; screenshot tests open one
entry at a time. Development only: the website API answers /_dev/sections outside production
(website_api/routers/dev_sections.py).

- `frame()` is a real schema-2 page drawn by the page assembler, so it links the same stylesheets
  and runtime modules as a visitor's page and is served under the same CSP. Each entry has a label
  and the anchor `<type>--<variant>--<state>`; `only` draws one entry alone. Before the first entry it
  has an opener for each overlay preset, and the theme's surfaces, each with the contrast its colours have on it (tokens.SURFACE_PAIRS).
- `page()` is the reviewer's page around it: links that switch theme, language and width (no
  script), the list of entries, and the frame at the chosen width, since a section's layout follows
  the width of the viewport it is drawn in.
- A state is drawn from the type's fixture as it is in that state: `ready` as it is stored, a form's
  `refused` and `sent` after a post. The first type with another state (M2's listings, `empty`) adds
  how its fixture reaches it. Until then an entry in any other state is listed as missing, and the registry test fails, so
  a state is never skipped without notice.
"""
from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

from markupsafe import Markup

from .assemble import PageRender, direction, environment, render_page
from .documents import GROUPS
from .form_posts import State, fields_of, read
from .sections.declare import SectionType
from .sections.validate import upgrade_section
from .site_document import THEMES
from .themes import themes
from .tokens import site_surfaces, surface_contrasts

PATH = "/_dev/sections"
FRAME_PATH = PATH + "/frame"
LANGUAGES = ("ar", "en")
WIDTHS = ("360", "390", "768", "1024", "1440", "full")
NAME = {"ar": "معرض الأقسام", "en": "Section gallery"}
# Example contacts, so that WhatsApp, phone, email and map links are drawn.
CONTACTS = {"whatsapp": "https://wa.me/201000000000", "phone": "+201000000000", "email": "shop@example.com",
            "map": "https://maps.google.com/?q=30.0444,31.2357"}
# What the example shop shows of its business profile.
DETAILS = {"phones": ["01000000000"], "whatsapp": {"digits": "201000000000", "number": "01000000000", "greeting": {}},
           "email": "shop@example.com", "address": {"ar": "شارع التحرير، القاهرة", "en": "Tahrir Street, Cairo"},
           "map": CONTACTS["map"], "facebook": "https://www.facebook.com/example", "instagram": "https://www.instagram.com/example"}


def _to(label_ar: str, label_en: str, template: str, children: list | None = None) -> dict:
    return {"link": {"label": {"ar": label_ar, "en": label_en}, "to": {"kind": "template", "template": template}},
            **({"children": children} if children else {})}


# What a site has around its sections: a menu, and the records the bindings read.
MENUS = {"main": {"items": [
    _to("المتجر", "Shop", "shop"),
    _to("الخدمات", "Services", "service-list", [_to("احجز صيانة", "Book a repair", "booking"),
                                                 _to("تتبع جهازك", "Track your device", "track")]),
    _to("المقالات", "Articles", "article-list"), _to("المقارنة", "Compare", "compare")]}}
ROWS = {"inventory.shop_categories": [
    {"key": f"c{n}", "name": {"ar": ar, "en": en}, "href": f"/category/{n}"} for n, (ar, en) in enumerate((
        ("لابتوبات", "Laptops"), ("قطع ومكونات", "Parts"), ("وحدات تخزين", "Storage"), ("شاشات", "Monitors"),
        ("إكسسوارات", "Accessories"), ("شبكات", "Networking")), 1)],
    "inventory.products": [
        {"key": f"p{n}", "name": {"ar": f"منتج للتجربة {n}", "en": f"Example product {n}"}, "href": f"/product/{n}", "price": None,
         "image": {"src": f"/uploads/gallery/product-{n}.webp", "alt": ""}} for n in (1, 2, 3)]}
ROWS["inventory.category_photos"] = [{**row, "count": str(n * 3 - 2), "image": {"src": f"/uploads/gallery/product-{n}.webp", "alt": ""} if n < 4 else None}
                                     for n, row in enumerate(ROWS["inventory.shop_categories"], 1)]
# One card for each thing a product can be: on sale, to order, without a price, sold out.
ROWS["inventory.category_rows"] = [
    {"key": f"r{n}{k}", "name": {"ar": f"{category['name']['ar']} للتجربة، موديل X{n}{k} بشاشة 15.6″", "en": f"Example {category['name']['en'].lower()}, model X{n}{k} with a 15.6″ screen"},
     "href": f"/product/{n}{k}", "price": price and {"amount": price, "currency": "EGP"}, "compare_at": {"amount": "1500", "currency": "EGP"} if k == 1 else None,
     "image": {"src": f"/uploads/gallery/product-{k}.webp", "alt": ""} if k < 4 else None, "stock": stock, "offer": offer,
     "tag": {"ar": "مستعمل", "en": "Used"} if k == 2 else None, "category": category["name"], "category_path": category["href"]}
    for n, category in enumerate(ROWS["inventory.shop_categories"][:2], 1)
    for k, (price, stock, offer) in enumerate((("1250", "in_stock", "add"), ("43200", "on_order", "add"), (None, "in_stock", "ask"), ("780", "out_of_stock", "none")), 1)]
ROWS["inventory.shop_products"] = [{**row, "category": None, "category_path": None} for row in ROWS["inventory.category_rows"][:4]]
# A service for each way of pricing: free, from an amount, after a look, one price, and prices kept off the site.
ROWS["helpdesk.service_prices"] = [
    {"key": f"s{n}", "name": {"ar": ar, "en": en}, "href": None, "icon": icon, "price_kind": kind,
     "price": amount and {"amount": amount, "currency": "EGP"}}
    for n, (ar, en, icon, kind, amount) in enumerate((
        ("فحص الجهاز", "Checking the device", "Stethoscope", "fixed", "0.00"),
        ("استعادة ملفات محذوفة", "Recovering deleted files", "HardDriveDownload", "starting_at", "200.00"),
        ("استعادة بيانات من هارد لا يُقرأ", "Recovering data from a drive that can't be read", "HardDriveDownload", "quote", None),
        ("تثبيت ويندوز", "Installing Windows", "MonitorCog", "fixed", "100.00"),
        ("تنظيف وتغيير المعجون الحراري", "Cleaning and new thermal paste", "Fan", "starting_at", "80.00"),
        ("دعم فني للشركات", "IT support for companies", None, None, None)), 1)]
PHOTOS = Path(__file__).resolve().parent / "assets" / "gallery"  # the example photos (/uploads/gallery/), drawn for it


def example_data(sections: list[dict], lang: str) -> dict[str, dict[str, list[dict]]]:
    """The example records these sections read: section id -> slot -> rows."""
    return {s["id"]: {slot: _bound(b, lang) for slot, b in (s.get("data") or {}).items()} for s in sections}


def _bound(binding: dict, lang: str) -> list[dict]:
    rows = _rows(binding["source"], lang)
    picked = [r for r in rows if r["key"] in (binding.get("ids") or ())]
    return (picked or rows)[:binding.get("limit")]


def _rows(source: str, lang: str) -> list[dict]:
    return [{k: v[lang] if isinstance(v, dict) and set(v) == {"ar", "en"} else v for k, v in row.items()} for row in ROWS.get(source, [])]


@dataclass(frozen=True)
class Entry:
    type: str
    variant: str
    state: str
    section: dict | None  # None: the type declares this state and the gallery can't draw it yet

    @property
    def anchor(self) -> str:
        return f"{self.type}--{self.variant}--{self.state}"


def entries(types: Mapping[str, SectionType]) -> list[Entry]:
    """Every type (by group, then id) × each current variant × each declared state."""
    out: list[Entry] = []
    for t in sorted(types.values(), key=lambda t: (t.group, t.id)):
        newest = max(t.fixtures) if t.fixtures else None
        fixture = upgrade_section(t, t.fixtures[newest]) if newest is not None else None
        for v in t.live_variants:
            for state in t.states:
                section = None
                if state in ("ready", "refused", "sent") and fixture is not None:
                    section = copy.deepcopy(fixture)
                    section.update(id=f"s_gallery{len(out) + 1:04d}", variant=v.id, variant_phone=None,
                                   show_on=["phone", "computer"], languages=list(LANGUAGES))
                out.append(Entry(t.id, v.id, state, section))
    return out


def _posted(entry: Entry) -> State:
    """The entry's form after a post: sent, or sent back with a wrong number and the rest empty."""
    if entry.state == "sent":
        return State(sent=True)
    content = entry.section["content"]
    return read(content, {f["id"]: "0123" for f in fields_of(content) if f["kind"] == "phone"})[1]


def _query(**params) -> str:
    return urlencode({k: v for k, v in params.items() if v is not None})


def _label(t: SectionType, entry: Entry, lang: str) -> Markup:
    v = t.variant(entry.variant)
    variant = (v.name or {}).get(lang) if v is not None and v.name else None
    return Markup('<strong>{}</strong> <code dir="ltr">{}</code> · {}<code dir="ltr">{}</code> · '
                  '<code dir="ltr">{}</code>').format(
        t.name.get(lang) or t.name.get("en") or t.id, t.id,
        Markup("{} ").format(variant) if variant else "", entry.variant, entry.state)


def _contrasts(theme: str) -> str:
    """Each surface of the theme with the contrast its colours have on it, and what each needs."""
    rows = []
    for name, roles in site_surfaces(themes()[theme]["colors"]).items():
        cells = Markup("").join(
            Markup('<li><b style="color:var(--mz-{});background:var(--mz-{});padding:0 .35em">أب Aa</b> {} / {} '
                   '<strong>{}</strong>{}</li>').format(a, b, a, b, ratio, "" if ratio >= need else f" (needs {need})")
            for a, b, ratio, need in surface_contrasts(roles))
        rows.append(Markup('<div class="mz-surface-{}" id="surface--{}"><div class="mz-wrap" dir="ltr" lang="en" '
                           'style="padding-block:1rem"><p><strong>{}</strong> <code>{}</code></p><ul style="columns:15rem;'
                           'list-style:none;padding:0;margin:0;font-size:.8125rem">{}</ul></div></div>')
                    .format(name, name, name, roles["bg"], cells))
    return str(Markup("").join(rows))


_OVERLAYS = """
{% from "partials/overlay.html" import overlay with context %}
{% set ar = P.lang == "ar" %}
{% set presets = [("side-drawer", "bottom-sheet"), ("bottom-sheet", None), ("full-screen", None), ("menu-stagger", None), ("lightbox", None)] %}
<div class="mz-wrap" id="overlays" style="padding-block:1rem"><p><strong>{{ "ما يُفتح فوق الصفحة" if ar else "What opens over the page" }}</strong></p>
<p class="mz-actions" style="margin:0">
{%- for preset, phone in presets %}
<a class="mz-link mz-link--secondary" href="#ov-{{ preset }}" data-mz-open="ov-{{ preset }}" dir="ltr">{{ preset }}</a>
{%- endfor %}
<span style="position:relative"><a class="mz-link mz-link--secondary" href="#ov-dropdown" data-mz-open="ov-dropdown" dir="ltr">dropdown</a>
<span class="mz-drop" id="ov-dropdown" data-mz-overlay="dropdown" hidden>
{%- for i in range(1, 4) %}<a href="#mz-main" style="display:block;padding:.6rem .75rem">{{ "رابط" if ar else "Link" }} {{ i }}</a>{% endfor %}</span></span></p></div>
{%- for preset, phone in presets %}
{% call overlay("ov-" ~ preset, preset, preset, phone=phone, surface="ink" if preset in ("menu-stagger", "lightbox") else "default") %}
{%- for i in range(1, 9) %}<p data-mz-item style="margin:0;padding-block:.7rem;border-block-end:1px solid var(--mz-border)"><a href="#mz-main">{{ "سطر للتجربة رقم" if ar else "Example line" }} {{ i }}</a></p>{% endfor %}
<p class="mz-actions"><a class="mz-link mz-link--primary" href="#ov-bottom-sheet" data-mz-open="ov-bottom-sheet" dir="ltr">bottom-sheet</a></p>
{% endcall %}
{%- endfor %}
"""


def _overlays(page: PageRender) -> str:
    """An opener for each overlay preset with example lines in it (PLAN M1-16)."""
    page.runtime.add("overlay")
    return environment().from_string(_OVERLAYS).render(P=page)


def frame(types: Mapping[str, SectionType], *, theme: str = "classic", lang: str = "ar",
          only: str | None = None) -> str:
    """The gallery page in `lang` under `theme`: every drawable entry, or the one named `only`
    (KeyError when there is none)."""
    drawn = [e for e in entries(types) if e.section is not None and (only is None or e.anchor == only)]
    if only is not None and not drawn:
        raise KeyError(only)
    by_id = {e.section["id"]: e for e in drawn}

    def caption(section: dict) -> str:
        entry = by_id[section["id"]]
        return str(Markup(
            '<div class="mz-wrap" id="{}" style="padding-block:1.25rem .25rem;border-block-start:1px dashed '
            'var(--mz-border);font-size:.8125rem;color:var(--mz-muted)">{}</div>')
            .format(entry.anchor, _label(types[entry.type], entry, lang)))

    page = PageRender(lang=lang, languages=LANGUAGES, path=FRAME_PATH + "?" + _query(theme=theme, only=only),
                      served=None, contacts=CONTACTS, details=DETAILS, counts={"cart": 2}, form_base="/forms/example/page", cart_base="/cart/example/page",
                      forms={e.section["id"]: _posted(e) for e in drawn if e.state != "ready"}, data=example_data([e.section for e in drawn], lang))
    if only is None:
        first = drawn[0].section["id"] if drawn else None
        entry_caption, before = caption, _overlays(page) + _contrasts(theme)

        def caption(section: dict) -> str:  # the overlays and the theme's surfaces come before the first entry
            return (before if section["id"] == first else "") + entry_caption(section)

    shell = {"actions": ["search", "share"]}
    for e in drawn if only else []:  # the phone's bars, as on the kind of page their variant is for
        if types[e.type].variant_from:
            shell[types[e.type].variant_from] = e.variant
    # One part of a group is drawn in that group, over example sections, as it sits on a site.
    places = types[drawn[0].type].allowed_in if only and drawn else ("page",)
    group = None if "page" in places else next((n for n in GROUPS if f"group:{n}" in places), None)
    if group:
        groups = {group: {"schema": 2, "kind": "group", "template": group, "sections": [drawn[0].section]}}
        if group == "overlays":  # with the header, whose buttons open them
            groups["header"] = {"schema": 2, "kind": "group", "template": "header", "sections": [
                e.section for e in entries(types) if e.section is not None and (e.type, e.variant) in (
                    ("header", "two-row"), ("category-bar", "pill-row"))]}
            page.data.update({s["id"]: {"nav": _rows("inventory.shop_categories", lang)}
                              for s in groups["header"]["sections"]})
        first = {}
        for e in entries(types):
            if e.section is not None and "page" in types[e.type].allowed_in:
                first.setdefault(e.type, e)
        drawn = list(first.values())[:4]
        by_id.update({e.section["id"]: e for e in drawn})
    doc = {"schema": 2, "kind": "page", "sections": [e.section for e in drawn]}
    site = {"theme": {"id": theme, "overrides": {}}, "identity": {"name": NAME}, "menus": MENUS, "shell": {"page": shell}}
    return render_page(doc, page, types=types, title=NAME, site=site, groups=groups if group else None, home="/",
                       caption=caption)


_PAGE_CSS = """
*{box-sizing:border-box}body{margin:0;font:14px/1.5 system-ui,sans-serif;color:#1d2433;background:#eef0f3}
header{position:sticky;top:0;z-index:1;display:flex;flex-wrap:wrap;gap:.5rem 1.5rem;align-items:center;
padding:.6rem 1rem;background:#111827;color:#fff}
h1{margin:0;font-size:1rem}nav{display:flex;flex-wrap:wrap;gap:.25rem;align-items:center}
nav span{color:#c9ced8;margin-inline-end:.25rem}
nav a{color:#fff;text-decoration:none;padding:.15rem .55rem;border-radius:999px;border:1px solid #4b5563}
nav a[aria-current]{background:#fff;color:#111827;border-color:#fff}
details{padding:.5rem 1rem;background:#fff;border-block-end:1px solid #e3e6eb}
summary{cursor:pointer;font-weight:600}ol{margin:.5rem 0;columns:18rem}li{break-inside:avoid}
.missing{color:#b42318;font-weight:600}
.stage{overflow-x:auto;padding:1rem}@media (max-width:640px){.stage{padding:0}}
iframe{display:block;margin-inline:auto;block-size:calc(100vh - 8rem);border:0;background:#fff;
box-shadow:0 1px 2px rgb(17 24 39 / .08),0 6px 24px rgb(17 24 39 / .08)}
"""


def page(types: Mapping[str, SectionType], *, theme: str = "classic", lang: str = "ar", width: str = "390") -> str:
    """The reviewer's page: the switches, the entries and the gallery's frame at `width` px."""
    def switch(label: str, key: str, values, current: str) -> Markup:
        state = {"theme": theme, "lang": lang, "width": width}
        links = []
        for value in values:
            href = PATH + "?" + _query(**{**state, key: value})
            links.append(Markup('<a href="{}"{}>{}</a>').format(
                href, Markup(' aria-current="true"') if value == current else "", value))
        return Markup('<nav aria-label="{}"><span>{}</span>{}</nav>').format(label, label, Markup("").join(links))

    src = FRAME_PATH + "?" + _query(theme=theme, lang=lang)
    items = []
    all_entries = entries(types)
    for e in all_entries:
        label = _label(types[e.type], e, "en")
        if e.section is None:
            items.append(Markup('<li class="missing">{} (no fixture for this state)</li>').format(label))
        else:
            items.append(Markup('<li><a href="{}#{}" target="mz-gallery">{}</a></li>').format(src, e.anchor, label))
    size = "inline-size:100%" if width == "full" else f"inline-size:{int(width)}px"
    return str(Markup(
        '<!doctype html>\n<html lang="en" dir="ltr">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n<meta name="robots" content="noindex">\n'
        '<title>Section gallery</title>\n<style>{}</style>\n</head>\n<body>\n<header><h1>Section gallery</h1>{}{}{}</header>\n'
        '<details><summary>{} entries: {} types, every variant and state</summary><ol>{}</ol></details>\n'
        '<div class="stage"><iframe name="mz-gallery" title="{}" src="{}" style="{}" lang="{}" dir="{}"></iframe></div>\n'
        '</body>\n</html>\n').format(
        Markup(_PAGE_CSS), switch("Theme", "theme", THEMES, theme), switch("Language", "lang", LANGUAGES, lang),
        switch("Width", "width", WIDTHS, width), len(all_entries), len(types), Markup("").join(items),
        NAME[lang], src, size, lang, direction(lang)))
