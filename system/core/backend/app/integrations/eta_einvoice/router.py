"""The e-receipt's set-up (/eta), for whoever runs the workspace. The module is planned: it is in no module
list or menu, and answers 404 in every workspace that isn't in ETA_WORKSPACES."""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.integrations.eta_einvoice import codes, service
from app.integrations.eta_einvoice.codes_import import EtaCodesImporter
from app.integrations.eta_einvoice.messages import EtaError
from app.integrations.eta_einvoice.schemas import (
    BranchIn, CodeIn, CodesOut, ConnectionIn, ProductCodesPage, ProfileIn, SetupOut, TillIn, TillState, UnitIn,
)
from app.platform.auth.models.user import User
from app.platform.imports.routes import import_router
from app.platform.tenancy.models import Tenant

router = APIRouter(prefix="/eta", tags=["eta"])


async def runs_it(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("settings"))) -> User:
    tenant = await db.get(Tenant, user.tenant_id) if user.tenant_id else None
    if tenant is None or not service.on_for(tenant.slug):
        raise HTTPException(404, "Not Found")
    return user


async def _done(db: AsyncSession, user: User, change, now=service.setup) -> dict:
    """Make the change, or none of it, and answer with the set-up (or the codes) as it is now."""
    tenant_id = user.tenant_id
    try:
        await change
    except EtaError as e:
        await db.rollback()
        raise HTTPException(e.status, str(e)) from None
    await db.commit()
    return await now(db, tenant_id)


@router.get("/setup", response_model=SetupOut)
async def get_setup(db: AsyncSession = Depends(get_db), user: User = Depends(runs_it)):
    return await service.setup(db, user.tenant_id)


@router.put("/profile", response_model=SetupOut)
async def put_profile(data: ProfileIn, lang: str = "ar", db: AsyncSession = Depends(get_db), user: User = Depends(runs_it)):
    return await _done(db, user, service.save_profile(db, user.tenant_id, data.model_dump(exclude_unset=True), lang))


@router.put("/branches/{warehouse_id}", response_model=SetupOut)
async def put_branch(warehouse_id: uuid.UUID, data: BranchIn, lang: str = "ar", db: AsyncSession = Depends(get_db),
                     user: User = Depends(runs_it)):
    return await _done(db, user, service.save_branch(db, user.tenant_id, warehouse_id, data.model_dump(), lang))


@router.post("/tills", response_model=SetupOut)
async def post_till(data: TillIn, lang: str = "ar", db: AsyncSession = Depends(get_db), user: User = Depends(runs_it)):
    return await _done(db, user, service.add_till(db, user.tenant_id, data.warehouse_id, data.name, data.serial, lang))


@router.put("/tills/{till_id}", response_model=SetupOut)
async def put_till(till_id: uuid.UUID, data: TillState, lang: str = "ar", db: AsyncSession = Depends(get_db),
                   user: User = Depends(runs_it)):
    return await _done(db, user, service.set_till_active(db, user.tenant_id, till_id, data.active, lang))


@router.delete("/tills/{till_id}", response_model=SetupOut)
async def delete_till(till_id: uuid.UUID, lang: str = "ar", db: AsyncSession = Depends(get_db), user: User = Depends(runs_it)):
    return await _done(db, user, service.remove_till(db, user.tenant_id, till_id, lang))


@router.put("/connection", response_model=SetupOut)
async def put_connection(data: ConnectionIn, lang: str = "ar", db: AsyncSession = Depends(get_db), user: User = Depends(runs_it)):
    return await _done(db, user, service.save_connection(db, user, data.client_id, data.client_secret, data.expires_on, lang))


@router.delete("/connection", response_model=SetupOut)
async def delete_connection(db: AsyncSession = Depends(get_db), user: User = Depends(runs_it)):
    return await _done(db, user, service.remove_connection(db, user))


# ── the codes of what the shop sells ─────────────────────────────────────────────────────────

@router.get("/codes", response_model=CodesOut)
async def get_codes(db: AsyncSession = Depends(get_db), user: User = Depends(runs_it)):
    return await codes.overview(db, user.tenant_id)


@router.get("/codes/products", response_model=ProductCodesPage)
async def get_products(show: Literal["without", "waiting", "own", "all"] = "without", q: str = Query("", max_length=100), page: int = Query(1, ge=1),
                       db: AsyncSession = Depends(get_db), user: User = Depends(runs_it)):
    return await codes.products(db, user.tenant_id, show, q, page)


@router.put("/codes/products/{product_id}", response_model=CodesOut)
async def put_product_code(product_id: uuid.UUID, data: CodeIn, lang: str = "ar", db: AsyncSession = Depends(get_db),
                           user: User = Depends(runs_it)):
    return await _done(db, user, codes.save(db, user.tenant_id, "product", product_id, data.code, data.approved, lang), codes.overview)


@router.put("/codes/categories/{category_id}", response_model=CodesOut)
async def put_category_code(category_id: uuid.UUID, data: CodeIn, lang: str = "ar", db: AsyncSession = Depends(get_db),
                            user: User = Depends(runs_it)):
    return await _done(db, user, codes.save(db, user.tenant_id, "category", category_id, data.code, True, lang), codes.overview)


@router.put("/codes/delivery", response_model=CodesOut)
async def put_delivery_code(data: CodeIn, lang: str = "ar", db: AsyncSession = Depends(get_db), user: User = Depends(runs_it)):
    return await _done(db, user, codes.save_delivery(db, user.tenant_id, data.code, lang), codes.overview)


@router.post("/codes/barcodes", response_model=CodesOut)
async def post_barcodes(db: AsyncSession = Depends(get_db), user: User = Depends(runs_it)):
    """The factory barcode of each product that has one becomes its code, where it has no code yet."""
    return await _done(db, user, codes.use_barcodes(db, user.tenant_id), codes.overview)


@router.put("/units", response_model=CodesOut)
async def put_unit(data: UnitIn, lang: str = "ar", db: AsyncSession = Depends(get_db), user: User = Depends(runs_it)):
    return await _done(db, user, codes.save_unit(db, user.tenant_id, data.unit, data.code, lang), codes.overview)


router.include_router(import_router("/codes/import", EtaCodesImporter, "settings", "eta"), dependencies=[Depends(runs_it)])
