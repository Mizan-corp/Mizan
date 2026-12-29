"""What an owner chooses from when a section shows records or a link leads to one (ADR-021 D2, D19): the products, categories
or services a module offers the site, by name. Read by the same trusted providers, and under the same consent, as the page."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.activation import get_active_modules
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.platform.tenancy.context import bound_tenant_id

records_router = APIRouter(prefix="/site/records", tags=["Site pages"], dependencies=[Depends(require_perm("site.design"))])


class Record(BaseModel):
    id: str
    name: str
    image: str | None


class RecordsOut(BaseModel):
    """`offered`: false while the module that has them is off, or keeps them off the site."""
    offered: bool
    items: list[Record]


@records_router.get("", response_model=RecordsOut)
async def list_records(source: str = Query(pattern=r"^[a-z][a-z0-9_]{0,47}\.[a-z][a-z0-9_]{0,47}$"), q: str = Query("", max_length=80),
                       ids: str = Query("", max_length=1600), lang: Literal["ar", "en"] = "ar", db: AsyncSession = Depends(get_db)):
    """The records named like `q`, or with `ids` (separated by commas) those ones, in that order."""
    from app.platform.site.storefront.registry import collection_registry

    module, name = source.split(".")
    runtime = collection_registry(db)
    context = SourceContext(bound_tenant_id(), lang, frozenset(await get_active_modules(db)), audience="public")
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
