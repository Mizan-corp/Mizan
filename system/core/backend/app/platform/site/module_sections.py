"""A module's page (module_pages.py) on a site built from sections (ADR-021): the same page as a document of the
site's own sections, so it wears the theme the shop picked. allwirya.live's guides are laid out this way: a reading
band with the date and the reading time, what is in the page, its text, what it leads to, and the others.

The document is drawn and never saved: its `path` links are the one thing a saved one can't have."""
from __future__ import annotations

from html import escape
from types import SimpleNamespace

from app.framework.public_pages import PublicPage, PublicPages

from .assemble import Made
from .module_pages import CONTENTS_FROM, WORDS, day, reading_time, say
from .outside_links import allowed_outside
from .sections import registry

CARDS = 12  # what a `link-cards` section holds


def _to(href: str) -> dict:
    if href.startswith("tel:"):
        return {"kind": "phone", "number": href[4:]}
    return {"kind": "outside", "url": href} if allowed_outside(href) else {"kind": "path", "path": href}


def _text(node: dict, lang: str) -> tuple[int, str]:
    """(a heading's level or 0, its words or the markup)."""
    copy = (node.get("content") or {}).get(lang) or {}
    if node.get("type") == "heading":
        level = ((node.get("settings") or {}).get("desktop") or {}).get("level")
        return (3 if level == 3 else 2), " ".join(str(copy.get("text") or "").split())
    return 0, copy.get("html") or escape(str(copy.get("text") or ""))


def document(pages: PublicPages, page: PublicPage, lang: str, record: dict | None) -> dict:
    types = registry().types
    sections: list[dict] = []

    def add(kind: str, variant: str, content: dict, **settings) -> str:
        uid = f"s_module{len(sections):02d}"
        sections.append({"id": uid, "type": kind, "type_version": types[kind].version, "variant": variant,
                         "variant_phone": None, "motion": {}, "settings": settings, "content": content})
        return uid

    def said(words: str) -> dict:
        return {lang: words}

    chips = []
    if page.published and page.nodes:
        chips = [{"id": "i_module0day", "icon": "Clock", "text": said(day(page.published, lang))},
                 {"id": "i_module0min", "icon": "BookOpen", "text": said(reading_time(page.nodes, lang))}]
    photo = {"photo": {"file": page.photo, "kind": "image", "alt": said(page.title)}} if page.photo else {}
    add("page-header", "band-photo" if photo else "band-narrow" if page.nodes else "band-compact",
        {"title": said(page.title), "chips": chips, **photo})

    parts, contents = [], []
    for level, words in (_text(node, lang) for node in page.nodes):
        if level:
            parts.append(f"<h{level + 1}>{escape(words, quote=False)}</h{level + 1}>")
            contents.append((level, len(contents) + 1, words))
        else:
            parts.append(words)
    top = [(n, words) for level, n, words in contents if level == 2]
    if len(top) >= CONTENTS_FROM:
        text_id = f"s_module{len(sections) + 1:02d}"
        add("rich-text", "prose-card", {"title": said(say(WORDS["contents"], lang)), "body": said(
            "<ul>" + "".join(f'<li><a href="#{text_id}-{n}">{escape(words, quote=False)}</a></li>' for n, words in top) + "</ul>")},
            width="narrow", spacing="s")
    if parts:
        add("rich-text", "prose", {"body": said("".join(parts))}, width="narrow", anchors=True)
    if record:
        words, href = record["button"] or ("", "")
        add("cta-band", "icon-text-buttons", {
            "icon": "Wrench" if record["kind"] == "service" else "Package", "title": said(record["name"]),
            "text": said(escape(record["price"], quote=False)),
            "actions": [{"id": "i_module0ask", "link": {"label": said(words), "to": _to(href), "style": "primary"}}] if href else []})
    for start in range(0, len(page.cards), CARDS):
        add("link-cards", "intent-grid", {
            "title": said(page.cards_title if start == 0 else ""),
            "items": [{"id": f"i_module{start + i:04d}", "title": said(card.title), "hint": said(card.line),
                       "link": {"to": {"kind": "path", "path": f"/{pages.prefix}/{card.rest}"}}}
                      for i, card in enumerate(page.cards[start:start + CARDS])]}, columns=3)
    return {"schema": 2, "kind": "page", "sections": sections}


def as_page(pages: PublicPages, page: PublicPage, rest: str, lang: str, record: dict | None) -> tuple[SimpleNamespace, Made]:
    """The page as assemble.public_html draws one: a visitor's and the one in the module's own editor alike."""
    return (SimpleNamespace(slug=None, titles={lang: page.title}, published_tree=document(pages, page, lang, record)),
            Made(languages=page.languages, above=((dict(zip(("ar", "en"), pages.name, strict=True)), f"/{pages.prefix}"),) if rest else (),
                 description=page.description, photo=page.photo))
