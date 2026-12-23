"""Texts written in one language only, fixed where the checklist shows them (ADR-017 Phase 3).

`GET /site/simple/translations` lists every text the publish checklist counts as untranslated:
an element's copy, a page title, a header or footer label. Each comes with the language it is
written in, the text there, and the language it is missing.

`PUT /site/simple/translations {token, changes:[{id, value}]}` writes the missing language:
into the page's draft (snapshotted first, like every save, and validated like every save), into
the page's titles, or into the menu (a draft on a live site, see menu.py). Nothing becomes public
until «انشر».
"""
from __future__ import annotations

import copy
import html as html_lib
import json
import re

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.platform.site import service as site_service

from . import menu

SKIP_KEYS = {"href", "src", "url", "icon", "art", "target", "value", "image", "embed"}
TEXT_MAX, TITLE_MAX = 5000, 120
MSG_TOO_LONG = "النص ده أطول من المسموح."
MSG_GONE = "النص ده اتغيّر أو اتشال. افتح القايمة تاني."

_TAG = re.compile(r"<[^>]+>")
_BREAK = re.compile(r"(?i)</p\s*>|<br\s*/?>|</li\s*>|</h[1-6]\s*>")


def html_to_text(value: str) -> str:
    text = _BREAK.sub("\n", value or "")
    text = html_lib.unescape(_TAG.sub("", text))
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def text_to_html(value: str) -> str:
    return "".join(f"<p>{html_lib.escape(line.strip(), quote=False)}</p>" for line in value.splitlines() if line.strip())


def _tree(page):
    return page.draft_tree if page.draft_tree is not None else page.published_tree


def _fields(node: dict, lang: str) -> list[tuple[str, str, bool]]:
    """(key, text, is_html) for each translatable text of `node` in `lang`."""
    fields = (node.get("content") or {}).get(lang)
    out = []
    if not isinstance(fields, dict):
        return out
    for key, value in fields.items():
        if key in SKIP_KEYS:
            continue
        if isinstance(value, str) and value.strip():
            is_html = key == "html"
            text = html_to_text(value) if is_html else value.strip()
            if text:
                out.append((key, text, is_html))
        elif isinstance(value, list) and key in ("items", "images"):
            inner = "text" if key == "items" else "alt"
            for i, entry in enumerate(value):
                if isinstance(entry, dict) and isinstance(entry.get(inner), str) and entry[inner].strip():
                    out.append((f"{key}.{i}.{inner}", entry[inner].strip(), False))
    return out


def _title(page) -> dict:
    return {k: v for k, v in (page.titles or {}).items() if k in ("ar", "en")}


def node_items(snap, languages) -> list[dict]:
    from .publish import walk_gaps
    items = []
    for page in snap.pages:
        if page.status == "archived" or _tree(page) is None:
            continue
        where = {"page_id": str(page.id), "page": {"slug": page.slug, "titles": _title(page)}}
        titles = page.titles or {}
        have = [lang for lang in languages if isinstance(titles.get(lang), str) and titles[lang].strip()]
        for to in languages:
            if to not in have and have:
                items.append({"id": f"t:{page.id}:{to}", "kind": "title", **where, "type": "title", "key": "title",
                              "from": have[0], "to": to, "source": titles[have[0]].strip(), "html": False})

        def visit(node, present, missing, where=where):
            source_lang = present[0]
            fields = _fields(node, source_lang)
            if not fields:
                return
            for to in missing:
                for key, text, is_html in fields:
                    items.append({"id": f"n:{where['page_id']}:{node.get('id')}:{to}:{key}", "kind": "node", **where,
                                  "node_id": node.get("id"), "type": node.get("type"), "key": key,
                                  "from": source_lang, "to": to, "source": text, "html": is_html})
        walk_gaps(_tree(page), languages, visit)
    return items


def _chrome_entries(value: dict):
    """(path, labels-holder, labels key) for every translatable label in the header and footer."""
    header, footer = value.get("header") or {}, value.get("footer") or {}
    if isinstance(header, dict):
        for key in ("links", "bar_links", "actions", "icons"):
            for i, item in enumerate(header.get(key) or []):
                if isinstance(item, dict):
                    yield f"header.{key}.{i}", item, "labels"
    if isinstance(footer, dict):
        for i, line in enumerate(footer.get("lines") or []):
            yield f"footer.lines.{i}", line, None
        for i, item in enumerate(footer.get("links") or []):
            if isinstance(item, dict):
                yield f"footer.links.{i}", item, "labels"
        for g, group in enumerate(footer.get("groups") or []):
            if isinstance(group, dict):
                yield f"footer.groups.{g}.title", group, "title_labels"
                for i, item in enumerate(group.get("links") or []):
                    if isinstance(item, dict):
                        yield f"footer.groups.{g}.links.{i}", item, "labels"


def chrome_items(snap, languages) -> list[dict]:
    items = []
    for path, holder, key in _chrome_entries(menu.effective(snap)):
        labels = holder if key is None else holder.get(key)
        if not isinstance(labels, dict):
            continue
        have = [lang for lang in languages if isinstance(labels.get(lang), str) and labels[lang].strip()]
        for to in languages:
            if to not in have and have:
                items.append({"id": f"c:{path}:{to}", "kind": "chrome", "path": path, "type": "line" if key is None else "link",
                              "key": path, "from": have[0], "to": to, "source": labels[have[0]].strip(), "html": False,
                              "page_id": None, "page": None})
    return items


async def get_translations(db) -> dict:
    from .publish import site_languages
    from .service import load_snapshot, state_token
    snap = await load_snapshot(db)
    return _view(snap, site_languages(snap, [p for p in snap.pages if p.status != "archived"]), state_token(snap))


def _view(snap, languages, token) -> dict:
    items = node_items(snap, languages) + chrome_items(snap, languages) if len(languages) > 1 else []
    return {"languages": languages, "items": items, "token": token, "live": snap.live}


class ChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=3, max_length=300)
    value: str = Field(max_length=TEXT_MAX)


class TranslationsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(pattern=r"^[0-9a-f]{64}$")
    changes: list[ChangeIn] = Field(min_length=1, max_length=50)


def _find(node, node_id):
    if not isinstance(node, dict):
        return None
    if node.get("id") == node_id:
        return node
    for child in node.get("children") or []:
        found = _find(child, node_id)
        if found is not None:
            return found
    return None


def _set_node(tree: dict, item: dict, value: str) -> None:
    node = _find(tree, item["node_id"])
    if node is None:
        raise HTTPException(409, MSG_GONE)
    content = node.setdefault("content", {})
    source = content.get(item["from"]) or {}
    target = content.setdefault(item["to"], {})
    key = item["key"]
    if "." in key:
        listed, index, inner = key.split(".")
        if not isinstance(target.get(listed), list):
            target[listed] = copy.deepcopy(source.get(listed) or [])
            for entry in target[listed]:
                if isinstance(entry, dict) and isinstance(entry.get(inner), str):
                    entry[inner] = ""
        entries = target[listed]
        i = int(index)
        if i >= len(entries) or not isinstance(entries[i], dict):
            raise HTTPException(409, MSG_GONE)
        entries[i][inner] = value
    else:
        target[key] = text_to_html(value) if item["html"] else value


def _set_chrome(value: dict, item: dict, text: str) -> None:
    parts = item["path"].split(".")
    holder = value
    for part in parts[:-1] if parts[-1] == "title" else parts:
        holder = holder[int(part)] if isinstance(holder, list) else holder.get(part)
        if holder is None:
            raise HTTPException(409, MSG_GONE)
    limit = menu.LINE_MAX if item["type"] == "line" else menu.LABEL_MAX
    if len(text) > limit:
        raise HTTPException(422, MSG_TOO_LONG)
    if parts[-1] == "title":
        holder.setdefault("title_labels", {})[item["to"]] = text
    elif item["type"] == "line":
        index = int(parts[-1])
        lines = value["footer"]["lines"]
        line = lines[index]
        if isinstance(line, str):
            line = {item["from"]: line}
        line[item["to"]] = text
        lines[index] = line
    else:
        holder.setdefault("labels", {})[item["to"]] = text


async def put_translations(db, body: TranslationsIn, user) -> dict:
    from app.platform.audit import service as audit
    from .publish import site_languages
    from .service import MSG_STALE, load_snapshot, state_token
    uid = user.id
    snap = await load_snapshot(db, lock=True)
    if body.token != state_token(snap):
        await db.rollback()
        raise HTTPException(409, MSG_STALE)
    languages = site_languages(snap, [p for p in snap.pages if p.status != "archived"])
    known = {i["id"]: i for i in _view(snap, languages, "")["items"]}
    by_page: dict = {}
    chrome_changes = []
    try:
        for change in body.changes:
            item = known.get(change.id)
            if item is None:
                raise HTTPException(409, MSG_GONE)
            text = change.value.strip()
            if not text:
                continue
            if item["kind"] == "chrome":
                chrome_changes.append((item, text))
            else:
                by_page.setdefault(item["page_id"], []).append((item, text))
        pages = {str(p.id): p for p in snap.pages}
        for page_id, changes in by_page.items():
            page = pages[page_id]
            tree = copy.deepcopy(_tree(page))
            titles = dict(page.titles or {})
            tree_changed = False
            for item, text in changes:
                if item["kind"] == "title":
                    if len(text) > TITLE_MAX:
                        raise HTTPException(422, MSG_TOO_LONG)
                    titles[item["to"]] = text
                else:
                    _set_node(tree, item, text)
                    tree_changed = True
            if tree_changed:
                await site_service.check_bound_tree(db, tree)
            await site_service._snapshot_draft(db, page, uid)
            page.draft_tree = json.loads(json.dumps(tree))
            page.titles = site_service.check_titles(titles)
        if chrome_changes:
            value = copy.deepcopy(menu.effective(snap))
            for item, text in chrome_changes:
                _set_chrome(value, item, text)
            value = menu.unless_same(site_service.check_settings(value), menu.effective(snap))
            if snap.record is None:
                raise HTTPException(409, menu.MSG_NOT_BUILT)
            await menu.write_chrome(db, snap, dict(snap.record), value)
    except HTTPException:
        await db.rollback()
        raise
    saved = sum(len(v) for v in by_page.values()) + len(chrome_changes)
    await audit.log(db, "site_simple_translate", "save", uid, getattr(user, "full_name", None), changes={
        "texts": saved, "pages": sorted(by_page), "chrome": len(chrome_changes)})
    await db.commit()
    fresh = await load_snapshot(db)
    out = _view(fresh, site_languages(fresh, [p for p in fresh.pages if p.status != "archived"]), state_token(fresh))
    out["saved"] = saved
    return out
