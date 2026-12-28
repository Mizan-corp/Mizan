"""The page a site built from sections shows where it has none (ADR-021 D6: the `not-found` template), in the
site's own design: what the owner published for it, else the `empty-state` preset. The same block says that a
form was sent too many times (website_api/limits.py)."""
from __future__ import annotations

import copy
from collections.abc import Mapping

from .sections import registry

TEMPLATE = "not-found"
CORE = "empty-state"


def _document(section: dict) -> dict:
    t = registry().types[CORE]
    return {"schema": 2, "kind": "template", "template": TEMPLATE, "sections": [
        {"id": "s_notfound01", "type": CORE, "type_version": t.version, "variant_phone": None, "motion": {}, **section}]}


def default_document() -> tuple[dict, dict]:
    """(the document, its title per language) while the site has published none of its own."""
    preset = copy.deepcopy(next(p for p in registry().types[CORE].presets if p["id"] == TEMPLATE))
    return (_document({"variant": preset["variant"], "settings": preset.get("settings") or {}, "content": preset["content"]}),
            preset["content"]["title"])


def notice_document(wording: Mapping[str, tuple[str, str]], icon: str, links: list[dict]) -> tuple[dict, dict]:
    """The same page saying something else: `wording` is language → (title, line)."""
    title, line = ({lang: words[n] for lang, words in wording.items()} for n in (0, 1))
    return _document({"variant": "card-actions", "settings": {}, "content": {
        "icon": icon, "title": title, "text": line,
        "actions": [{"id": f"i_notice{n}", "link": link} for n, link in enumerate(links)]}}), title
