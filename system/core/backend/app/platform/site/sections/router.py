"""GET /site/sections: the section types this workspace may use, as JSON Schema with editor hints
(ADR-021 D3), and what the forms for the whole site offer (`site`). A module's types are listed only while the module is active."""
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
    return {**registry_schema(registry().available(await get_active_modules(db)).values()), "site": describe()}
