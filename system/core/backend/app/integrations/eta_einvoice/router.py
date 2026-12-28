"""The e-receipt's set-up (/eta), for whoever runs the workspace. The module is planned: it is in no module
list or menu, and answers 404 in every workspace that isn't in ETA_WORKSPACES."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.integrations.eta_einvoice import service
from app.integrations.eta_einvoice.schemas import BranchIn, ConnectionIn, ProfileIn, SetupOut, TillIn, TillState
from app.platform.auth.models.user import User
from app.platform.tenancy.models import Tenant

router = APIRouter(prefix="/eta", tags=["eta"])


async def runs_it(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("settings"))) -> User:
    tenant = await db.get(Tenant, user.tenant_id) if user.tenant_id else None
    if tenant is None or not service.on_for(tenant.slug):
        raise HTTPException(404, "Not Found")
    return user


async def _done(db: AsyncSession, user: User, change) -> dict:
    """Make the change, or none of it, and answer with the set-up as it is now."""
    tenant_id = user.tenant_id
    try:
        await change
    except service.EtaError as e:
        await db.rollback()
        raise HTTPException(e.status, str(e)) from None
    await db.commit()
    return await service.setup(db, tenant_id)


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
