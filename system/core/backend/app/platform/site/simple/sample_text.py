"""Sections that would go out with the lines written to show an owner where their own words go: «اكتب هنا …». Those that
stand in a customer's place stop publishing: site/stand_ins.py."""
from __future__ import annotations

import html
import re

from .sections import STARTER

# The rest of STARTER, a question or a heading, reads as the shop's own if it stays.
WRITE_HERE = ("banner_text", "faq_a1", "faq_a2", "faq_a3", "faq_a4", "hours_address", "hours_hours")


def _plain(value) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value)).split()) if isinstance(value, str) else ""


LINES = frozenset(_plain(line) for key in WRITE_HERE for line in STARTER[key])


def _said(node) -> dict:
    content = node.get("content")
    field = {"heading": "text", "text": "html"}.get(node.get("type"))
    if field is None or not isinstance(content, dict):
        return {}
    return {lang: _plain(copy.get(field)) for lang, copy in content.items() if isinstance(copy, dict)}


def _level(node) -> int:
    level = ((node.get("settings") or {}).get("desktop") or {}).get("level")
    return level if isinstance(level, int) else 2


def sections(tree) -> list[dict]:
    """The titles of the sections on this page that still have such a line, top to bottom: each is the heading above the
    line, {} when nothing is."""
    found: list[dict] = []
    title: dict = {}

    def walk(node):
        nonlocal title
        if not isinstance(node, dict):
            return
        said = _said(node)
        if node.get("type") == "heading" and _level(node) <= 2:
            title = {lang: words for lang, words in said.items() if words}
        elif LINES.intersection(said.values()) and title not in found:
            found.append(title)
        for child in node.get("children") or []:
            walk(child)

    walk(tree)
    return found


def survey(pages, tree_of) -> tuple[object | None, list[dict]]:
    """The first page that has one, and every such section's title."""
    first, titles = None, []
    for page in pages:
        found = sections(tree_of(page))
        if found and first is None:
            first = page
        titles += found
    return first, titles
