"""Schema-2 site documents: pages, templates and groups (ADR-021 D2, D6).

One shape for the three kinds, stored in `site_pages.draft_tree` / `published_tree`:

    {"schema": 2, "kind": "page" | "template" | "group", "template": <name> | null,
     "sections": [<section>, …]}

A template is the page for one system route (the product page, the cart, …) and holds exactly one
core section, which cannot be deleted or duplicated. A group is a part of every page (header, phone
bars, footer, overlays) and accepts only its own section types. Documents are checked when they
are saved and when they are published, never when a visitor opens a page.
"""
from __future__ import annotations

import copy
import json
from collections.abc import Iterable, Mapping

from .sections.declare import SectionType
from .sections.kinds import Problem, _join
from .sections.validate import clean_section, section_problems

SCHEMA = 2
KINDS = ("page", "template", "group")
DOCUMENT_KEYS = ("schema", "kind", "template", "sections")
MAX_SECTIONS = 40
MAX_DOCUMENT_BYTES = 200_000

# Each system route's template and its core section type (D6).
TEMPLATES: dict[str, str] = {
    "shop": "product-listing", "category": "product-listing", "brand": "product-listing",
    "product": "product-main", "search": "search-results", "cart": "cart", "checkout": "checkout",
    "order": "order-status", "service-list": "service-menu", "service": "service-main",
    "booking": "booking-form", "track": "status-lookup", "ticket": "status-tracker",
    "article-list": "article-list", "article": "article-main", "digital-product": "product-main",
    "account": "account", "wishlist": "saved-products", "compare": "comparison-table",
    "not-found": "empty-state",
}
# The groups every site has and the section types each accepts (D6).
GROUPS: dict[str, tuple[str, ...]] = {
    "header": ("announcement-bar", "header", "category-bar", "mega-menu"),
    "phone": ("phone-app-bar", "tab-bar", "action-bar"),
    "footer": ("trust-strip", "newsletter", "footer", "payment-chips"),
    "overlays": ("cart-drawer", "search-overlay", "nav-drawer", "consent-banner", "toasts", "back-to-top",
                 "install-card", "floating-actions"),
}


def is_schema2(tree) -> bool:
    return isinstance(tree, dict) and tree.get("schema") == SCHEMA


def new_document(kind: str, template: str | None = None) -> dict:
    return {"schema": SCHEMA, "kind": kind, "template": template, "sections": []}


def section_ids(tree) -> set[str]:
    """The section ids a stored document holds (any schema-2 tree; others hold none)."""
    if not is_schema2(tree) or not isinstance(tree.get("sections"), list):
        return set()
    return {s["id"] for s in tree["sections"] if isinstance(s, dict) and isinstance(s.get("id"), str)}


def place_problems(kind: str, template: str | None) -> list[Problem]:
    """Whether a document of this kind and name can exist at all."""
    if kind not in KINDS:
        return [Problem("kind", "must be page, template or group")]
    if kind == "page" and template is not None:
        return [Problem("template", "a page has no template name")]
    if kind == "template" and template not in TEMPLATES:
        return [Problem("template", f"isn't a template: {', '.join(TEMPLATES)}")]
    if kind == "group" and template not in GROUPS:
        return [Problem("template", f"isn't a group: {', '.join(GROUPS)}")]
    return []


def _allowed(t: SectionType, kind: str, template: str | None) -> bool:
    if kind == "page":
        return "page" in t.allowed_in
    if kind == "template":
        return "template:*" in t.allowed_in or f"template:{template}" in t.allowed_in
    return t.id in GROUPS.get(template or "", ()) and (
        "group:*" in t.allowed_in or f"group:{template}" in t.allowed_in)


def document_problems(doc, *, kind: str, template: str | None, types: Mapping[str, SectionType],
                      site_languages: Iterable[str] | None = None, publish: bool = False,
                      other_ids: Iterable[str] = ()) -> list[Problem]:
    """What is wrong with one document stored as `kind`/`template`; [] when it is fine.

    `types`: the section types the workspace may use. `other_ids`: the section ids every other
    document of the site holds (drafts and published), since ids are unique in the site.
    `publish`: also report what stops publishing (`must`) or is listed (`can_wait`)."""
    if not isinstance(doc, dict):
        return [Problem("", "a document must be a JSON object")]
    out = [Problem(k, "isn't a document field") for k in doc if k not in DOCUMENT_KEYS]
    if doc.get("schema") != SCHEMA:
        return [*out, Problem("schema", f"must be {SCHEMA}")]
    if len(json.dumps(doc, ensure_ascii=False).encode()) > MAX_DOCUMENT_BYTES:
        return [*out, Problem("", f"a document holds at most {MAX_DOCUMENT_BYTES // 1000} KB")]
    out += place_problems(kind, template)
    if doc.get("kind") != kind:
        out.append(Problem("kind", f"must be {kind}, as the document was created"))
    if doc.get("template") != template:
        out.append(Problem("template", f"must be {template!r}, as the document was created"))
    sections = doc.get("sections")
    if not isinstance(sections, list):
        return [*out, Problem("sections", "must be a list")]
    if len(sections) > MAX_SECTIONS:
        out.append(Problem("sections", f"a page holds at most {MAX_SECTIONS} sections"))

    languages = tuple(site_languages) if site_languages is not None else None
    taken = set(other_ids)
    seen: set[str] = set()
    for n, section in enumerate(sections):
        path = _join("sections", n)
        out += section_problems(section, types, site_languages=languages, publish=publish, path=path)
        if not isinstance(section, dict):
            continue
        sid = section.get("id")
        if isinstance(sid, str):
            if sid in seen:
                out.append(Problem(_join(path, "id"), "is used twice in this document"))
            elif sid in taken:
                out.append(Problem(_join(path, "id"), "is already used by another page of the site"))
            seen.add(sid)
        t = types.get(section.get("type")) if isinstance(section.get("type"), str) else None
        if t is not None and kind in KINDS and not _allowed(t, kind, template):
            where = {"page": "a page", "template": f"the {template} template", "group": f"the {template} group"}[kind]
            out.append(Problem(_join(path, "type"), f"{t.id} can't sit in {where}"))

    if kind == "template" and template in TEMPLATES:
        core = TEMPLATES[template]
        count = sum(1 for s in sections if isinstance(s, dict) and s.get("type") == core)
        if core not in types:
            out.append(Problem("sections", f"the {template} template needs the {core} section, which this site doesn't offer"))
        elif count != 1:
            out.append(Problem("sections", f"the {template} template holds its {core} section exactly once"
                                           + (" (it can't be deleted)" if count == 0 else " (it can't be duplicated)")))
    return out


def clean_document(doc: dict, types: Mapping[str, SectionType]) -> dict:
    """A copy as a save stores it: every section's rich text sanitized."""
    out = copy.deepcopy(doc)
    out["sections"] = [clean_section(types[s["type"]], s) if isinstance(s, dict) and s.get("type") in types else s
                       for s in out.get("sections", [])]
    return out
