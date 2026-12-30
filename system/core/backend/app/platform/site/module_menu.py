"""What a module brings to the shop's site (framework/public_pages.py), in the site's menu with one press. The module's
own screen offers it once it has something to show; nothing joins a menu without the shop's yes, and it is asked once."""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.settings.models import StoreSetting
from app.platform.tenancy.context import bound_tenant_id

from . import service
from .documents import is_schema2
from .simple import menu

ANSWERED_KEY = "site_menu_answered"  # store_settings: the addresses the shop said yes or no to
MSG_NOTHING_TO_ADD = "الصفحة دي في قائمة موقعك خلاص، أو مش ظاهرة على الموقع دلوقتي."

module_menu_router = APIRouter(prefix="/site/module-menu", tags=["Site pages"])


class MenuOfferOut(BaseModel):
    offered: bool


class MenuAnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    add: StrictBool


class MenuAnswerOut(BaseModel):
    where: Literal["header", "footer"] | None  # the page bottom takes it when the menu is full


async def _answered(db: AsyncSession) -> tuple[StoreSetting | None, list[str]]:
    row = (await db.execute(select(StoreSetting).where(
        StoreSetting.tenant_id == bound_tenant_id(), StoreSetting.key == ANSWERED_KEY))).scalars().first()
    try:
        kept = json.loads(row.value) if row else []
    except (TypeError, ValueError):
        kept = []
    return row, [x for x in kept if isinstance(x, str)] if isinstance(kept, list) else []


def _join(value: dict, page: SimpleNamespace, languages: list[str], follows) -> tuple[dict, str | None]:
    """`value` with the page linked, and where; as it was when there is no room."""
    joined, added, _, _ = menu.join_pages(value, [(page.slug, page)], languages, (), menu.following(value, follows))
    return (joined, added[0]["where"]) if added else (value, None)


def _to_add(snap, prefix: str) -> tuple[SimpleNamespace, list[str]] | None:
    """The page to link with the languages its name is said in, or None when there is nothing to ask: the module shows
    nothing yet, a page of the shop's own has the address, or it is linked already, waiting to be, or was unticked. A
    site built from sections has its menu in its own editor."""
    from .simple.publish import site_languages

    name = dict(snap.module_pages).get(prefix)
    pages = [p for p in snap.pages if p.status != "archived"]
    home = next((p for p in pages if p.is_home), None)
    if name is None or home is None or is_schema2(home.draft_tree or home.published_tree) or prefix in {p.slug for p in pages}:
        return None
    if not isinstance(snap.settings_value.get("header"), dict):
        return None
    record = snap.record or {}
    unticked = {menu._path(link["href"]) for links in (record.get(menu.PARKED) or {}).values() for link in links
                if isinstance(link, dict) and isinstance(link.get("href"), str)}
    if f"/{prefix}" in menu.linked_paths(snap.settings_value) | menu.linked_paths(menu.effective(snap)) | unticked:
        return None
    page = SimpleNamespace(slug=prefix, titles={"ar": name[0], "en": name[1]})
    languages = site_languages(snap, pages)
    return (page, languages) if _join(snap.settings_value, page, languages, record.get(menu.FOLLOWS))[1] else None


@module_menu_router.get("/{prefix}", response_model=MenuOfferOut)
async def offer(prefix: str, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.design"))):
    """Whether to ask the shop if its menu should lead to what this module shows."""
    from .simple.service import load_snapshot

    if prefix in (await _answered(db))[1]:
        return {"offered": False}
    return {"offered": _to_add(await load_snapshot(db), prefix) is not None}


@module_menu_router.post("/{prefix}", response_model=MenuAnswerOut)
async def answer(prefix: str, data: MenuAnswerIn, db: AsyncSession = Depends(get_db),
                 user: User = Depends(require_perm("site.design"))):
    """A yes is in the menu visitors see at once, and in the one being edited. Only the link: anything else that waits
    for «انشر» keeps waiting."""
    from app.framework import public_pages
    from app.framework.activation import get_active_modules
    from app.platform.audit import service as audit

    from .simple.service import load_snapshot

    if prefix not in {p.prefix for p in public_pages.pages(await get_active_modules(db))}:
        raise HTTPException(404, "Page not found")
    snap = await load_snapshot(db, lock=True)
    row, answered = await _answered(db)
    where = None
    if data.add:
        found = _to_add(snap, prefix)
        if found is None:
            await db.rollback()
            raise HTTPException(409, MSG_NOTHING_TO_ADD)
        where = await _add(db, snap, *found)
        await audit.log(db, "site_simple_menu", "module_pages", user.id, getattr(user, "full_name", None),
                        changes={"address": prefix, "where": where, "live": snap.live})
    if prefix not in answered:
        kept = json.dumps([*answered, prefix])
        if row is None:
            db.add(StoreSetting(tenant_id=bound_tenant_id(), key=ANSWERED_KEY, value=kept))
        else:
            row.value = kept
    await db.commit()
    return {"where": where}


async def _add(db: AsyncSession, snap, page: SimpleNamespace, languages: list[str]) -> str | None:
    record = snap.record or {}
    follows, draft, clash = record.get(menu.FOLLOWS), menu.draft_of(record), menu.conflict(snap)
    live, where = _join(snap.settings_value, page, languages, follows)
    live = service.check_settings(live)
    snap.settings_row.value = live
    if draft is not None:
        kept = menu.with_draft(record, service.check_settings(_join(draft, page, languages, follows)[0]), live)
        # The draft follows the menu it now starts from; one that clashed with an edit elsewhere still does.
        if menu.DRAFT in kept and not clash:
            kept[menu.BASE] = service.settings_token(live)
        snap.record_row.value = json.dumps(kept, sort_keys=True)
    shown = (await db.execute(text(
        "SELECT host, slug, page_path, theme FROM site_activation WHERE tenant_id = :t FOR UPDATE"),
        {"t": bound_tenant_id()})).all()
    for at in shown:
        theme = json.loads(at.theme) if isinstance(at.theme, str) else at.theme
        if not isinstance(theme, dict) or not isinstance(theme.get("header"), dict) or f"/{page.slug}" in menu.linked_paths(theme):
            continue
        joined, added = _join(theme, page, languages, follows)
        if added:
            await db.execute(text(
                "UPDATE site_activation SET theme = CAST(:theme AS jsonb), updated_at = now()"
                " WHERE tenant_id = :t AND host = :h AND slug = :s AND page_path = :p"),
                {"theme": json.dumps(joined, ensure_ascii=False), "t": bound_tenant_id(), "h": at.host, "s": at.slug, "p": at.page_path})
    return where
