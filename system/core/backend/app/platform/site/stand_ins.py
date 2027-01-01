"""Words of ours that stand where a customer's belong: the lines a ready-made reviews section comes with. They are there
to be written over. A page can be saved with them; it can't be published with them (`added`), and a page that went out
with them before this rule shows visitors the rest of itself without them (`shown`). Nothing stored is changed."""
from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Iterable, Mapping

from .documents import is_schema2

QUOTE = ("اكتب هنا كلام العميل زي ما قاله.", "Write the customer’s words here, as they said them.")
NAME = ("اسم العميل الأول", "The customer’s first name")
# The advanced editor's cards had quotes made up to show the design, until r711. The first three could pass for a
# customer's words or a shop's own headline, so they count as the whole line and only with somebody's line under them.
_MADE_UP = ("A thoughtful experience from start to finish.", "The detail made all the difference.", "Good work starts with a different question.")
_UNDER = ("Sample testimonial. Replace with a real quote you have permission to use.", "Sample testimonial. Replace before publishing.",
          "Customer name · Role", "A thought worth sharing. Add your own attribution here.")

_COPY = {"heading": "text", "text": "html"}


def _bare(value) -> str:
    """The words alone: no tags, marks, punctuation or letter case, so a line of ours is known however it was pasted."""
    if not isinstance(value, str):
        return ""
    said = unicodedata.normalize("NFKC", html.unescape(re.sub(r"<[^>]+>", " ", value))).casefold()
    return " ".join(re.sub(r"[^\w\s]|_", " ", re.sub(r"[\u064b-\u065f\u0670\u0640]", "", said)).split())


_QUOTES, _NAMES, _MADE = (frozenset(map(_bare, lines)) for lines in (QUOTE, (*NAME, *_UNDER), _MADE_UP))


def _has(value, lines) -> bool:
    said = f" {_bare(value)} "
    return any(f" {line} " in said for line in lines)


def _title(content, field: str) -> dict:
    copy = {lang: (words.get(field) if field and isinstance(words, dict) else words) for lang, words in (content or {}).items()}
    return {lang: " ".join(html.unescape(re.sub(r"<[^>]+>", " ", words)).split()) for lang, words in copy.items() if isinstance(words, str) and words.strip()}


# ---- One customer's card: which of its parts are ours ---------------------------------------------


def _ours(copies: Mapping, lines) -> set[str]:
    return {lang for lang, words in copies.items() if _has(words, lines)}


def _without(content: Mapping, langs: set[str]) -> dict:
    return {lang: copy for lang, copy in content.items() if lang not in langs}


def _said(content) -> bool:
    return any(_bare(words) for words in content.values())


def _stops(copies: Mapping, ours: set[str], languages) -> bool:
    """Whether `ours` would be read: in a language the site doesn't have, only when it is all there is."""
    return bool(ours) and (languages is None or not ours.isdisjoint(languages) or not _said(_without(copies, ours)))


def _item(item, languages) -> tuple[dict | None, bool]:
    """A review of a page built from sections as visitors see it (itself when its words are the shop's, a copy without
    ours, or None when nobody said anything in it), and whether it stops publishing."""
    if not isinstance(item, dict):
        return item, False
    quote, name = (item.get(k) if isinstance(item.get(k), dict) else {} for k in ("quote", "name"))
    said, named = _ours(quote, _QUOTES), _ours(name, _NAMES)
    if not said and not named:
        return item, False
    left = {**item, "quote": _without(quote, said), "name": _without(name, named)}
    return left if _said(left["quote"]) else None, _stops(quote, said, languages) or _stops(name, named, languages)


def _copies(node) -> dict:
    field = _COPY.get(node.get("type"))
    return {lang: copy.get(field) for lang, copy in (node.get("content") or {}).items() if isinstance(copy, dict)} if field else {}


def _column(column: dict, languages) -> tuple[dict | None, bool]:
    """The same for a card of an older page: a column that holds the words, then whose they are."""
    kids = [k for k in column.get("children") or [] if isinstance(k, dict)]
    out, changed, stops = [], False, False
    for n, kid in enumerate(kids):
        copies = _copies(kid)
        quote = _ours(copies, _QUOTES)
        if kid.get("type") == "heading" and any(_copies(k) for k in kids[n + 1:]):
            quote |= {lang for lang, words in copies.items() if _bare(words) in _MADE}
        ours = quote | _ours(copies, _NAMES)
        if not ours:
            out.append(kid)
            continue
        changed, stops = True, stops or _stops(copies, ours, languages)
        if _said(_without(copies, ours)):
            out.append({**kid, "content": _without(kid["content"], ours)})
        elif quote:
            return None, True
    return {**column, "children": out} if changed else column, stops


# ---- A whole page ----------------------------------------------------------------------------------


def _older(node: dict, found: list, title: dict, languages) -> dict | None:
    """`node` of an older page as visitors see it. `found`: (id, the heading above it) of every card whose words of ours stop
    publishing."""
    kids, out, changed = node.get("children"), [], False
    if not isinstance(kids, list):
        return node
    for kid in kids:
        if not isinstance(kid, dict):
            out.append(kid)
            continue
        if kid.get("type") == "heading" and _level(kid) <= 2:
            title.clear()
            title.update(_title(kid.get("content"), "text"))
        left = _older(kid, found, title, languages)
        if left is not None and kid.get("type") in ("column", "card"):
            left, stops = _column(left, languages)
            if stops:
                found.append((kid.get("id"), dict(title)))
        changed = changed or left is not kid
        if left is not None:
            out.append(left)
        elif kid.get("type") == "columns" and out and _only_a_heading(out[-1]):
            out.pop()  # «قالوا عننا» with nobody under it
    if not changed:
        return node
    if node.get("type") == "columns":
        if not out:
            return None
        return {**node, "children": out, "settings": _fewer(node.get("settings"), len(out))} if len(out) < len(kids) else {**node, "children": out}
    return {**node, "children": out}


def _level(node) -> int:
    level = ((node.get("settings") or {}).get("desktop") or {}).get("level")
    return level if isinstance(level, int) else 2


def _only_a_heading(row) -> bool:
    inside = [leaf for column in row.get("children") or [] for leaf in column.get("children") or []] if isinstance(row, dict) else []
    return len(inside) == 1 and inside[0].get("type") == "heading"


def _fewer(settings, columns: int) -> dict:
    return {device: {k: columns if k == "columns" else v for k, v in values.items() if k != "tracks"} if isinstance(values, dict) else values
            for device, values in (settings or {}).items()}


def _walk(tree, languages=None) -> tuple[dict, list]:
    """The page as visitors see it (the same object when nothing on it is ours), and what stops publishing it: (the card's
    id, its section's title, the section's place on a page built from sections). `languages`: the site's."""
    found: list = []
    if not isinstance(tree, dict):
        return tree, found
    if not is_schema2(tree):
        cards: list = []
        left = _older(tree, cards, {}, languages)
        return left or {**tree, "children": []}, [(id_, title, None) for id_, title in cards]
    sections, changed = [], False
    for n, section in enumerate(tree.get("sections") or []):
        content = section.get("content") if isinstance(section, dict) and section.get("type") == "reviews" else None
        items = content.get("items") if isinstance(content, dict) else None
        if isinstance(items, list):
            seen = [_item(item, languages) for item in items]
            found += [(item.get("id"), _title(content.get("title"), ""), n) for item, (_, stops) in zip(items, seen, strict=True) if stops]
            left = [now for now, _ in seen if now is not None]
            if len(left) < len(items) or any(now is not item for now, item in zip(left, items, strict=True)):
                changed = True
                if not left:
                    continue
                section = {**section, "content": {**content, "items": left}}
        sections.append(section)
    return ({**tree, "sections": sections} if changed else tree), found


def shown(tree):
    """What visitors get of a published page: everything but words of ours in a customer's place."""
    return _walk(tree)[0]


def _once(rows: Iterable) -> list:
    out: list = []
    for row in rows:
        if row not in out:
            out.append(row)
    return out


def sections(tree) -> list[dict]:
    """The title of each section that has such words, top to bottom ({} when it has none)."""
    return [title for title, _ in _once((title, place) for _, title, place in _walk(tree)[1])]


def added(draft, published=None, languages=None) -> list[tuple[dict, int | None]]:
    """(title, place) of each section where the draft has such words and the page as it is published doesn't: what stops
    publishing it. A page that is out with them already goes on being published with everything else on it changed."""
    live = {id_ for id_, _, _ in _walk(published)[1]}
    return _once((title, place) for id_, title, place in _walk(draft, languages)[1] if id_ not in live)


def refusal(title: Mapping) -> str:
    named = title.get("ar") or title.get("en")
    if named:
        return f"قسم «{named}» فيه كلام مثال مكان كلام العملاء. اكتب كلام عميل حقيقي واسمه، أو امسح القسم، وبعدين انشر."
    return "الصفحة فيها كلام مثال مكان كلام العملاء. اكتب كلام عميل حقيقي واسمه، أو امسح القسم، وبعدين انشر."
