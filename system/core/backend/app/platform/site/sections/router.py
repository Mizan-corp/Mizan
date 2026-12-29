"""GET /site/sections: the section types this workspace may use, as JSON Schema with editor hints
(ADR-021 D3), what the forms for the whole site offer (`site`), and the
records a section may show or a link lead to (`records`). A module's types are listed only while the module is active."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.activation import get_active_modules
from app.platform.auth.models.user import User

from ..site_document import describe
from .registry import registry
from .schema import registry_schema

sections_router = APIRouter(prefix="/site/sections", tags=["Site sections"])


@sections_router.get("")
async def list_section_types(db: AsyncSession = Depends(get_db),
                             user: User = Depends(require_perm("site.design"))):
    from ..storefront.registry import collection_registry

    modules = await get_active_modules(db)
    return {**registry_schema(registry().available(modules).values()), "site": describe(), "records": collection_registry(db).offers(modules)}
