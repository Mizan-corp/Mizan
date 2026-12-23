"""One main heading on the home page (owner trial, round 5).

A page made in the advanced Studio starts with a card holding its title as the level-1 heading
(newPage.ts). On the home page that card says «الرئيسية» above the hero, whose heading is level 1
too, so the page has two main headings and opens with a word no visitor needs. The kit's own home
has one (its hero). The publish checklist names the pair, and «احذف العنوان المكرر» takes the title
card out of the draft: an ordinary edit, snapshotted first like every save, public after «انشر»
and undoable from the page's saved drafts in the advanced Studio.
"""
from __future__ import annotations

import copy
import json
import re

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.platform.site import service as site_service

CONTAINERS = {"section", "columns", "column", "card"}
MSG_GONE = "العنوان ده اتغيّر أو اتشال. افتح قايمة النشر تاني."
_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def _plain(value) -> str:
    return _SPACE.sub(" ", _TAG.sub("", value)).strip() if isinstance(value, str) else ""


def _walk(node):
    if not isinstance(node, dict):
        return
    yield node
    for child in node.get("children") or []:
        yield from _walk(child)


def _level(node) -> int | None:
    settings = node.get("settings") if isinstance(node.get("settings"), dict) else {}
    desktop = settings.get("desktop") if isinstance(settings.get("desktop"), dict) else {}
    return desktop.get("level")


def _text(node) -> dict:
    content = node.get("content") if isinstance(node.get("content"), dict) else {}
    return {lang: _plain((values or {}).get("text")) for lang, values in content.items()
            if lang in ("ar", "en") and isinstance(values, dict) and _plain(values.get("text"))}


def main_headings(tree) -> list[dict]:
    return [n for n in _walk(tree) if n.get("type") == "heading" and _level(n) == 1 and _text(n)]


def title_card(tree, titles) -> dict | None:
    """The first main heading when it is only the page's title and another main heading follows:
    {node_id, title:{ar?,en?}, hero:{ar?,en?}, count}. None otherwise."""
    headings = main_headings(tree)
    if len(headings) < 2:
        return None
    first = headings[0]
    names = {_plain(v) for v in (titles or {}).values() if _plain(v)}
    if not names or not set(_text(first).values()) & names:
        return None
    return {"node_id": first["id"], "title": _text(first), "hero": _text(headings[1]), "count": len(headings)}


def without_node(tree: dict, node_id: str) -> dict:
    """`tree` without the node, and without the rows, columns and cards that held only it."""
    def prune(node):
        if node.get("id") == node_id:
            return None
        children = node.get("children")
        if not isinstance(children, list):
            return node
        pruned = [prune(child) if isinstance(child, dict) else child for child in children]
        if all(a is b for a, b in zip(pruned, children)):
            return node
        kept = [c for c in pruned if c is not None]
        if not kept and node.get("type") in CONTAINERS:
            return None
        return {**node, "children": kept}
    out = prune(copy.deepcopy(tree))
    if out is None:
        raise HTTPException(409, MSG_GONE)
    return out


def home_page(sv):
    """The page visitors get at the site's address after the next «انشر»."""
    return sv.home or next((page for page, _ in sv.live_pages if page.is_home), None)


class HomeTitleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    node_id: str = Field(min_length=1, max_length=64)


async def drop_home_title(db, body: HomeTitleIn, user) -> dict:
    from app.platform.audit import service as audit
    from . import publish
    from .service import MSG_STALE, load_snapshot, state_token
    snap = await load_snapshot(db, lock=True)
    if body.state_token != state_token(snap):
        await db.rollback()
        raise HTTPException(409, MSG_STALE)
    host, slug = await publish._host_and_slug(db)
    sv = publish.survey(snap, host, slug, await publish._activations(db, host, slug))
    page = home_page(sv)
    found = title_card(publish._tree(page), page.titles) if page is not None else None
    if found is None or found["node_id"] != body.node_id:
        await db.rollback()
        raise HTTPException(409, MSG_GONE)
    try:
        tree = without_node(publish._tree(page), body.node_id)
        await site_service.check_bound_tree(db, tree)
    except HTTPException:
        await db.rollback()
        raise
    await site_service._snapshot_draft(db, page, user.id)
    page.draft_tree = json.loads(json.dumps(tree))
    await audit.log(db, "site_simple_home_title", "remove", user.id, getattr(user, "full_name", None),
                    changes={"page": page.slug, "node": body.node_id, "title": found["title"]})
    await db.commit()
    return await publish.publish_view(db)
