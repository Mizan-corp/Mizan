"""What an owner chooses from when a section shows records or a link leads to one (ADR-021 D2, D19): the products, categories
or services a module offers the site, by name. Read by the same trusted providers, and under the same consent, as the page."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_current_user, require_perm
from app.framework.activation import get_active_modules
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.platform.tenancy.context import bound_tenant_id

records_router = APIRouter(prefix="/site/records", tags=["Site pages"], dependencies=[Depends(require_perm("site.design"))])


class Record(BaseModel):
    id: str
    name: str
    image: str | None


class Words(BaseModel):
    ar: str
    en: str


class LeftOutRecords(BaseModel):
    """Records the site has a section for and doesn't show. `agree`: the wording the owner agrees to by pressing, when he
    never did; `can`: whether this person may put them there; `live`: a published section draws them, so they show at once."""
    source: str
    line: Words
    detail: Words
    agree: str | None
    can: bool
    live: bool


class RecordsOut(BaseModel):
    """`offered`: false while the module that has them is off, or keeps them off the site."""
    offered: bool
    items: list[Record]


async def _runtime(db: AsyncSession, lang: str = "ar"):
    from app.platform.site.storefront.registry import collection_registry

    return collection_registry(db), SourceContext(bound_tenant_id(), lang, frozenset(await get_active_modules(db)), audience="public")


def _sources(trees) -> set[str]:
    return {binding["source"] for tree in trees if isinstance(tree, dict) for section in tree.get("sections") or []
            for binding in (section.get("data") or {}).values() if isinstance(binding, dict) and "." in str(binding.get("source"))}


async def left_out(db: AsyncSession, pages, user) -> list[dict]:
    """What the sections of this site, published or about to be, could show and the owner hasn't put there: once per source."""
    from app.platform.permissions.access import can

    live = _sources(p.published_tree for p in pages)
    sources = live | _sources(p.draft_tree for p in pages)
    if not sources:
        return []
    runtime, context = await _runtime(db)
    found = []
    for source in sorted(sources):
        try:
            rule = runtime.left_out(context, *source.split("."))
            said = await rule.look(context) if rule else None
        except SourceUnavailable:
            continue
        if said:
            found.append({"source": source, **said, "can": user is None or can(user, rule.perm), "live": source in live})
    return found


class ShowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(pattern=r"^[a-z][a-z0-9_]{0,47}\.[a-z][a-z0-9_]{0,47}$")
    agree: str | None = Field(None, max_length=120)


class ShownOut(BaseModel):
    shown: int


@records_router.post("/show", response_model=ShownOut)
async def show_left_out(data: ShowIn, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """The owner's press: every record of this source goes on the site, at once for a site that is already public."""
    from app.platform.audit import service as audit
    from app.platform.permissions.access import can

    runtime, context = await _runtime(db)
    try:
        rule = runtime.left_out(context, *data.source.split("."))
    except SourceUnavailable:
        rule = None
    if rule is None:
        raise HTTPException(404, "مش موجود على الموقع.")
    if not can(user, rule.perm):
        raise HTTPException(403, "محتاج صلاحية إدارتها عشان تعرضها على الموقع.")
    try:
        shown = await rule.show(context, data.agree)
    except HTTPException:
        await db.rollback()
        raise
    await audit.log(db, "site_records", "show", user.id, getattr(user, "full_name", None),
                    changes={"source": data.source, "shown": shown, **({"agreed_to": data.agree} if data.agree else {})})
    await db.commit()
    return {"shown": shown}


@records_router.get("", response_model=RecordsOut)
async def list_records(source: str = Query(pattern=r"^[a-z][a-z0-9_]{0,47}\.[a-z][a-z0-9_]{0,47}$"), q: str = Query("", max_length=80),
                       ids: str = Query("", max_length=1600), lang: Literal["ar", "en"] = "ar", db: AsyncSession = Depends(get_db)):
    """The records named like `q`, or with `ids` (separated by commas) those ones, in that order."""
    module, name = source.split(".")
    runtime, context = await _runtime(db, lang)
    try:
        if ids:
            keys = tuple(key for key in ids.split(",") if key)[:24]
            found = {i.key: i for i in await runtime.items(context, module, name, runtime.declaration(context, module, name)["max_items"], keys)}
            items = [found[key] for key in keys if key in found]
        else:
            items = await runtime.named(context, module, name, q)
    except SourceUnavailable:
        return {"offered": False, "items": []}
    return {"offered": True, "items": [{"id": i.key, "name": i.values.get("name") or i.key, "image": (i.values.get("image") or {}).get("src")} for i in items]}
