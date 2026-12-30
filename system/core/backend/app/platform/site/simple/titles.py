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
import hashlib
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
    # The home hero (ADR-020 Phase 2) carries its main heading as `title`.
    key = "title" if node.get("type") == "shop_hero" else "text"
    return {lang: _plain((values or {}).get(key)) for lang, values in content.items()
            if lang in ("ar", "en") and isinstance(values, dict) and _plain(values.get(key))}


def main_headings(tree) -> list[dict]:
    return [n for n in _walk(tree) if (n.get("type") == "heading" and _level(n) == 1 or n.get("type") == "shop_hero")
            and _text(n)]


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
    return await publish.publish_view(db, user)


# --- Title cards become title bands (ADR-020 D9) --------------------------------------

def _parent_column(tree, node_id):
    """The column holding node `node_id` as a direct child, or None."""
    for node in _walk(tree):
        if node.get("type") == "column" and any(isinstance(k, dict) and k.get("id") == node_id
                                                for k in node.get("children") or []):
            return node
    return None


def band_card(tree, titles) -> dict | None:
    """A page that opens with its own main heading instead of a title band (the white card the
    advanced Studio's new page made before ADR-020, or an owner's card such as «سياسات وريا» on the
    policies page): the page's first heading is level 1. {column_id, node_id, title, alone, band};
    None when the page opens with a band or some other heading.
    `alone`: the heading is the only thing in its column (the whole card becomes the band).
    `band`: the band's own copy per language: the heading's words where they are not the page's
    title in that language (so «سياسات وريا» stays «سياسات وريا»), nothing where they are (the band
    prints the page title and follows a rename)."""
    first = next((n for n in _walk(tree) if n.get("type") in ("heading", "page_band")), None)
    if first is None or first.get("type") != "heading" or _level(first) != 1 or not _text(first):
        return None
    column = _parent_column(tree, first["id"])
    if column is None:
        return None
    heading = _text(first)
    band = {lang: {"title": text[:120]} for lang, text in heading.items()
            if _plain((titles or {}).get(lang)) != text}
    return {"column_id": column["id"], "node_id": first["id"], "title": heading,
            "alone": len(column.get("children") or []) == 1, "band": band}


def with_band(tree: dict, found: dict) -> dict:
    """`tree` opening with a title band instead of its own main heading. A heading alone in its
    column turns the column into the band (it loses the card surface: the band is its own); a
    heading with more under it leaves its column, and the band takes a row of its own at the top
    of the page."""
    out = copy.deepcopy(tree)
    digest = lambda what: "n_" + hashlib.sha256((what + "|" + found["node_id"]).encode()).hexdigest()[:16]  # noqa: E731
    band = {"id": digest("title-band"), "type": "page_band", "settings": {}, "content": copy.deepcopy(found.get("band") or {})}
    for node in _walk(out):
        if node.get("id") != found["column_id"]:
            continue
        if found.get("alone", True):
            node["children"] = [band]
            node["settings"] = {"desktop": {"padding": "none"}}
            return out
        node["children"] = [k for k in node.get("children") or [] if not (isinstance(k, dict) and k.get("id") == found["node_id"])]
        row = {"id": digest("title-band-row"), "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {},
               "children": [{"id": digest("title-band-col"), "type": "column", "settings": {"desktop": {"padding": "none"}},
                             "content": {}, "children": [band]}]}
        out["children"] = [row] + list(out.get("children") or [])
        return out
    raise HTTPException(409, MSG_GONE)


def band_pages(sv) -> list:
    """[(page, found)] for every page visitors get that opens with its own main heading instead of a
    title band. The home page is left out (its title card is the «احذف العنوان المكرر» item above),
    and so are product and category templates (their heading is the record's name)."""
    from . import publish
    home = home_page(sv)
    out = []
    for page, _role in sv.live_pages:
        if home is not None and page.id == home.id:
            continue
        tree = publish._tree(page)
        # A product or category template prints the record's name as its heading (render.py makes
        # it the product page's h1): it is never a title card.
        refs = site_service.route_references(tree)
        if refs.get("p") or refs.get("c"):
            continue
        found = band_card(tree, page.titles)
        if found is not None:
            out.append((page, found))
    return out


class TitleBandsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    # One page («حطّ شريط العنوان» on its row), or every page the list names when left out.
    page_id: str | None = Field(default=None, max_length=64)


async def title_bands(db, body: TitleBandsIn, user) -> dict:
    """«حطّ شريط العنوان»: the page (or every page) that opens with its own main heading gets a title
    band in its place, in its draft (snapshotted first, like every save). Public after «انشر»."""
    from app.platform.audit import service as audit
    from . import publish
    from .service import MSG_STALE, load_snapshot, state_token
    snap = await load_snapshot(db, lock=True)
    if body.state_token != state_token(snap):
        await db.rollback()
        raise HTTPException(409, MSG_STALE)
    host, slug = await publish._host_and_slug(db)
    sv = publish.survey(snap, host, slug, await publish._activations(db, host, slug))
    found = band_pages(sv)
    if body.page_id is not None:
        found = [(page, card) for page, card in found if str(page.id) == body.page_id]
    if not found:
        await db.rollback()
        raise HTTPException(409, MSG_GONE)
    done = []
    try:
        for page, card in found:
            tree = with_band(publish._tree(page), card)
            await site_service.check_bound_tree(db, tree)
            await site_service._snapshot_draft(db, page, user.id)
            page.draft_tree = json.loads(json.dumps(tree))
            done.append(page.slug)
    except HTTPException:
        await db.rollback()
        raise
    await audit.log(db, "site_simple_title_bands", "replace", user.id, getattr(user, "full_name", None),
                    changes={"pages": done})
    await db.commit()
    return await publish.publish_view(db, user)
