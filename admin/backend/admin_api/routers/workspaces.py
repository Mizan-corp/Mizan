"""Workspaces (tenants): find, inspect and manage every company on Mizan."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.common import get_tenant, invoice_out, iso, record
from admin_api.routers.activity import recent_activity
from app.framework.activation import set_active_modules
from app.catalog import canonical_activity, canonical_modules, family_of
from app.framework.loader import manifest_index
from app.platform.billing.plans import PLANS_CONFIG
from app.platform.billing.services import payments
from app.catalog.plans import TRIAL_DAYS
from app.catalog.sectors import SECTORS
from app.platform.auth.security import hash_password
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from app.db.base import get_db
from app.platform.auth.admin_session import require_admin
from app.platform.billing.models import BillingInvoice
from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.sales.models.sale import Sale
from app.platform.tenancy.models import Tenant
from app.platform.auth.models.staff import PlatformStaff
from app.platform.auth.models.user import User
from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.platform.auth.services import auth as auth_service
from app.platform.auth.models.owner import OwnerAccount
from app.platform.auth.services.owners import normalize_login
from app.platform.tenancy.service import create_workspace as new_workspace
from app.platform.billing.services.subscriptions import monthly_price
from app.platform.licensing.keys import LicenceError
from app.platform.licensing.models import Installation
from app.platform.licensing.services.licences import ensure_licence, get_licence, is_on_premise, issue_key
from app.platform.licensing.services.licences import status as licence_status

router = APIRouter(prefix="/admoon", tags=["admin: workspaces"])


# ─── Serialization ─────────────────────────────────────────────────────────


def _trial_days_left(t: Tenant) -> int | None:
    if t.plan != "trial" or not t.trial_ends_at:
        return None
    return clock.days_left(t.trial_ends_at)


def _summary(t: Tenant) -> dict:
    return {
        "id": str(t.id),
        "name": t.name,
        "slug": t.slug,
        "sector": t.sector,
        "status": t.status,
        "plan": t.plan,
        "monthly_price_egp": monthly_price(t.plan),
        # When its paid or free time ends; None on a trial, and on a plan given before plans had an end.
        "paid_until": iso(t.paid_until) if t.plan != "trial" else None,
        "paid_days_left": clock.days_left(t.paid_until) if t.plan != "trial" and t.paid_until else None,
        "trial_ends_at": iso(t.trial_ends_at),
        "trial_days_left": _trial_days_left(t),
        "created_at": iso(t.created_at),
        "deployment_mode": t.deployment_mode,
    }


# ─── List ──────────────────────────────────────────────────────────────────


@router.get("/tenants")
async def list_workspaces(
    q: str | None = None,
    status: Literal["active", "suspended", "trial", "paying"] | None = None,
    sector: str | None = None,
    db: AsyncSession = Depends(get_db),
    _: PlatformStaff = Depends(require_admin),
):
    stmt = select(Tenant).order_by(Tenant.created_at.desc())
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(func.lower(Tenant.name).like(like) | func.lower(func.coalesce(Tenant.slug, "")).like(like))
    if status == "trial":
        stmt = stmt.where(Tenant.plan == "trial", Tenant.status != "suspended")
    elif status == "paying":
        stmt = stmt.where(Tenant.plan != "trial", Tenant.status == "active")
    elif status:
        stmt = stmt.where(Tenant.status == status)
    if sector:
        stmt = stmt.where(Tenant.sector == sector)
    tenants = (await db.execute(stmt)).scalars().all()

    users = dict((await db.execute(select(User.tenant_id, func.count(User.id)).group_by(User.tenant_id))).all())
    sales = {
        tid: (count, float(volume or 0), last)
        for tid, count, volume, last in (await db.execute(
            select(Sale.tenant_id, func.count(Sale.id), func.sum(Sale.net_total), func.max(Sale.created_at))
            .where(Sale.is_demo.is_(False)).group_by(Sale.tenant_id)
        )).all()
    }
    items = []
    for t in tenants:
        count, volume, last = sales.get(t.id, (0, 0.0, None))
        items.append({
            **_summary(t),
            "users_count": users.get(t.id, 0),
            "sales_count": count,
            "sales_volume_egp": volume,
            "last_sale_at": iso(last),
        })
    return {"items": items, "sectors": sorted({t.sector for t in tenants} | set(SECTORS[:30]))}


# ─── Detail ────────────────────────────────────────────────────────────────


@router.get("/tenants/{tenant_id}")
async def get_workspace(
    tenant_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: PlatformStaff = Depends(require_admin),
):
    t = await get_tenant(db, tenant_id)
    users = (await db.execute(select(User).where(User.tenant_id == t.id).order_by(User.created_at))).scalars().all()
    branches = (await db.execute(select(Warehouse).where(Warehouse.tenant_id == t.id).order_by(Warehouse.created_at))).scalars().all()
    # The shop's own, without its sample data.
    products = await db.scalar(select(func.count(Product.id)).where(Product.tenant_id == t.id, Product.is_demo.is_(False))) or 0
    sales_count, sales_volume, last_sale = (await db.execute(
        select(func.count(Sale.id), func.coalesce(func.sum(Sale.net_total), 0), func.max(Sale.created_at))
        .where(Sale.tenant_id == t.id, Sale.is_demo.is_(False))
    )).one()
    invoices = (await db.execute(
        select(BillingInvoice).where(BillingInvoice.tenant_id == t.id).order_by(BillingInvoice.created_at.desc()).limit(20)
    )).scalars().all()
    owner = next((u for u in users if u.role == "admin"), users[0] if users else None)

    return {
        "workspace": {
            **_summary(t),
            "scale": t.scale,
            "active_modules": t.active_modules or [],
            "limits": t.limits or {},
            "system_path": f"/c/{t.slug}" if t.slug else None,
        },
        "owner": {"id": str(owner.id), "username": owner.username, "full_name": owner.full_name} if owner else None,
        # The owner account (#73): who signs in to the owner panel and pays for this workspace.
        "owner_account": await _owner_account(db, t.owner_account_id),
        "stats": {
            "users": len(users),
            "branches": len(branches),
            "products": products,
            "sales": sales_count,
            "sales_volume_egp": float(sales_volume),
            "last_sale_at": iso(last_sale),
        },
        "users": [
            {"id": str(u.id), "username": u.username, "full_name": u.full_name, "role": u.role,
             "is_active": u.is_active, "created_at": iso(u.created_at)}
            for u in users
        ],
        "branches": [{"id": str(w.id), "name": w.name, "is_active": w.is_active} for w in branches],
        "invoices": [await invoice_out(db, i) for i in invoices],
        "activity": await recent_activity(db, limit=20, tenant_id=t.id),
        **await _licence_block(db, t),
    }


# ─── Licence & installations (single-device and LAN workspaces) ────────────


async def _licence_block(db: AsyncSession, t: Tenant) -> dict:
    from app.platform.updates.releases import latest_for

    lic = await get_licence(db, t.id)
    installs = (await db.execute(
        select(Installation).where(Installation.tenant_id == t.id).order_by(Installation.last_seen_at.desc())
    )).scalars().all()
    return {
        "licence": None if lic is None else {
            "id": str(lic.id), "mode": lic.mode, "status": licence_status(lic),
            "valid_until": iso(lic.valid_until), "revoked_at": iso(lic.revoked_at),
        },
        "installations": [
            {"id": str(i.id), "hostname": i.hostname, "os": i.os, "app_version": i.app_version, "last_ip": i.last_ip,
             "update_to": latest_for(i.os, i.app_version),
             "licensed": lic is not None and lic.bound_installation_id == i.id,
             "first_seen_at": iso(i.first_seen_at), "last_seen_at": iso(i.last_seen_at), "last_backup_at": iso(i.last_backup_at)}
            for i in installs
        ],
    }


async def _on_premise(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant:
    t = await get_tenant(db, tenant_id)
    if not is_on_premise(t):
        raise HTTPException(status_code=409, detail="This workspace runs in the cloud and has no licence")
    return t


class ExtendLicence(BaseModel):
    days: int = Field(ge=1, le=3660)
    reason: str | None = Field(default=None, max_length=500)


@router.post("/tenants/{tenant_id}/licence/extend")
async def extend_licence(
    tenant_id: uuid.UUID, body: ExtendLicence, request: Request,
    db: AsyncSession = Depends(get_db), admin: PlatformStaff = Depends(require_admin),
):
    t = await _on_premise(db, tenant_id)
    lic = await ensure_licence(db, t)
    before = lic.valid_until
    lic.valid_until = max(lic.valid_until, datetime.now(UTC)) + timedelta(days=body.days)
    await db.commit()
    await record(db, admin, "licence_extended", tenant_id=t.id, request=request, days=body.days,
                 old_until=iso(before), new_until=iso(lic.valid_until), reason=body.reason)
    return {"ok": True, "valid_until": iso(lic.valid_until)}


class RevokeLicence(BaseModel):
    revoked: bool
    reason: str | None = Field(default=None, max_length=500)


@router.post("/tenants/{tenant_id}/licence/revoke")
async def revoke_licence(
    tenant_id: uuid.UUID, body: RevokeLicence, request: Request,
    db: AsyncSession = Depends(get_db), admin: PlatformStaff = Depends(require_admin),
):
    t = await _on_premise(db, tenant_id)
    lic = await ensure_licence(db, t)
    lic.revoked_at = datetime.now(UTC) if body.revoked else None
    await db.commit()
    await record(db, admin, "licence_revoked" if body.revoked else "licence_restored", tenant_id=t.id,
                 request=request, reason=body.reason)
    return {"ok": True, "status": licence_status(lic)}


@router.post("/tenants/{tenant_id}/licence/key")
async def licence_key(
    tenant_id: uuid.UUID, request: Request,
    db: AsyncSession = Depends(get_db), admin: PlatformStaff = Depends(require_admin),
):
    """A key to type into an install that's never online."""
    t = await _on_premise(db, tenant_id)
    try:
        key, lic = await issue_key(db, t)
    except LicenceError as e:
        raise HTTPException(status_code=503, detail=f"Can't sign licences here: {e}") from None
    await db.commit()
    await record(db, admin, "licence_key_issued", tenant_id=t.id, request=request, valid_until=iso(lic.valid_until))
    return {"licence_key": key, "valid_until": iso(lic.valid_until)}


# ─── Create ────────────────────────────────────────────────────────────────


MAX_FREE_DAYS = 731


class CreateWorkspace(BaseModel):
    company_name: str = Field(min_length=2, max_length=128)
    sector: str = "retail"
    scale: Literal["small", "medium", "large"] = "small"
    slug: str | None = Field(default=None, max_length=48, pattern=r"^[a-z0-9-]*$")
    plan: str = "trial"
    trial_days: int = Field(default=TRIAL_DAYS, ge=1, le=365)
    until: date | None = Field(default=None, description="With a paid plan: free to the end of this day")
    owner_full_name: str = Field(min_length=2, max_length=128)
    owner_username: str = Field(min_length=3, max_length=64, pattern=r"^[\w.\-]+$")
    owner_password: str = Field(min_length=8, max_length=128)
    demo_data: bool = False
    deployment_mode: Literal["cloud_saas", "desktop", "lan"] = "cloud_saas"


@router.post("/tenants", status_code=201)
async def create_workspace(
    data: CreateWorkspace,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: PlatformStaff = Depends(require_admin),
):
    data.sector = canonical_activity(data.sector)
    if data.sector not in SECTORS:
        raise HTTPException(status_code=422, detail="Unknown business type")
    if data.plan not in PLANS_CONFIG:
        raise HTTPException(status_code=422, detail="Unknown plan")
    until = _free_until(data.plan, data.until)
    if await db.scalar(select(OwnerAccount.id).where(OwnerAccount.login == normalize_login(data.owner_username))):
        raise HTTPException(status_code=409, detail="An owner account already uses this username")
    password_hash = hash_password(data.owner_password)
    account = OwnerAccount(
        id=uuid.uuid4(), login=normalize_login(data.owner_username),
        full_name=data.owner_full_name.strip(), password_hash=password_hash,
    )
    db.add(account)
    await db.flush()
    tenant, _ = await new_workspace(
        db, name=data.company_name, sector=data.sector, scale=data.scale, slug=data.slug or None,
        plan=data.plan, trial_days=data.trial_days, demo_data=data.demo_data, owner=account,
        deployment_mode=data.deployment_mode,
        admin_username=data.owner_username, admin_full_name=data.owner_full_name, admin_password_hash=password_hash,
    )
    if until:
        await payments.give_free_period(db, tenant, plan=data.plan, until=until, reason="Created with a free period")
    await db.commit()

    await record(db, admin, "tenant_created", tenant_id=tenant.id, request=request,
                 name=tenant.name, slug=tenant.slug, plan=data.plan, sector=data.sector, mode=data.deployment_mode,
                 until=until.isoformat() if until else None)
    return {"id": str(tenant.id), "slug": tenant.slug}


# ─── Edit ──────────────────────────────────────────────────────────────────


class UpdateWorkspace(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=128)
    slug: str | None = Field(default=None, min_length=3, max_length=48, pattern=r"^[a-z0-9-]+$")


@router.patch("/tenants/{tenant_id}")
async def update_workspace(
    tenant_id: uuid.UUID,
    data: UpdateWorkspace,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: PlatformStaff = Depends(require_admin),
):
    t = await get_tenant(db, tenant_id)
    changes = {}
    if data.name and data.name.strip() != t.name:
        changes["name"] = [t.name, data.name.strip()]
        t.name = data.name.strip()
    if data.slug and data.slug != t.slug:
        from app.platform.tenancy.service import change_slug, check_new_slug

        await check_new_slug(db, data.slug, exclude=t.id)
        if await db.scalar(select(Tenant.id).where(Tenant.slug == data.slug, Tenant.id != t.id)):
            raise HTTPException(status_code=409, detail="Another workspace already uses this URL name")
        changes["slug"] = [t.slug, data.slug]
        await change_slug(db, t, data.slug)
    await db.commit()
    if changes:
        await record(db, admin, "tenant_updated", tenant_id=t.id, request=request, changes=changes)
    return {"ok": True}


class SetStatus(BaseModel):
    status: Literal["active", "suspended"]
    reason: str | None = Field(default=None, max_length=500)


@router.post("/tenants/{tenant_id}/status")
async def set_status(
    tenant_id: uuid.UUID,
    body: SetStatus,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: PlatformStaff = Depends(require_admin),
):
    t = await get_tenant(db, tenant_id)
    old, t.status = t.status, body.status
    await db.commit()
    await record(db, admin, "tenant_status_change", tenant_id=t.id, request=request,
                 old_status=old, new_status=body.status, reason=body.reason)
    return {"ok": True, "status": body.status}


class SetPlan(BaseModel):
    plan: str
    trial_days: int | None = Field(default=None, ge=1, le=365)
    until: date | None = Field(default=None, description="A paid plan given free runs to the end of this day")
    reason: str | None = Field(default=None, max_length=500)


def _free_until(plan: str, until: date | None) -> date | None:
    """The end a plan given without a payment must have. Paid ones are recorded (payments.py)."""
    if plan == "trial":
        return None
    today = clock.today()
    if until is None:
        raise HTTPException(status_code=422, detail="Choose the day the free period ends, or record a payment instead")
    if not today < until <= today + timedelta(days=MAX_FREE_DAYS):
        raise HTTPException(status_code=422, detail="The end date is after today and within two years")
    return until


@router.post("/tenants/{tenant_id}/plan")
async def set_plan(
    tenant_id: uuid.UUID,
    body: SetPlan,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: PlatformStaff = Depends(require_admin),
):
    """A plan without a payment: free to the end of `until`, or a trial."""
    if body.plan not in PLANS_CONFIG:
        raise HTTPException(status_code=422, detail="Unknown plan")
    until, reason = _free_until(body.plan, body.until), (body.reason or "").strip()
    if until and not reason:
        raise HTTPException(status_code=422, detail="Say why it's free: the activity log keeps it")
    await get_tenant(db, tenant_id)
    t = await payments.lock(db, tenant_id)
    old = t.plan
    if until:
        await payments.give_free_period(db, t, plan=body.plan, until=until, reason=reason)
    else:
        await payments.back_to_trial(db, t, days=body.trial_days or TRIAL_DAYS)
    await db.commit()
    await record(db, admin, "tenant_plan_updated", tenant_id=t.id, request=request,
                 old_plan=old, new_plan=body.plan, until=until.isoformat() if until else None, reason=reason or None)
    return {"ok": True}


class ExtendTrial(BaseModel):
    days: int = Field(ge=1, le=90)


@router.post("/tenants/{tenant_id}/extend-trial")
async def extend_trial(
    tenant_id: uuid.UUID,
    body: ExtendTrial,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: PlatformStaff = Depends(require_admin),
):
    t = await get_tenant(db, tenant_id)
    if t.plan != "trial":
        raise HTTPException(status_code=409, detail="This workspace isn't on a trial")
    start = max(t.trial_ends_at or datetime.now(UTC), datetime.now(UTC))
    t.trial_ends_at = start + timedelta(days=body.days)
    await db.commit()
    await record(db, admin, "trial_extended", tenant_id=t.id, request=request, days=body.days, until=iso(t.trial_ends_at))
    return {"ok": True, "trial_ends_at": iso(t.trial_ends_at)}


# ─── Modules ───────────────────────────────────────────────────────────────


def module_catalog() -> list[dict]:
    """Every module from its manifest.json (no module code is imported)."""
    return [
        {"id": mid, "name": m.get("name", mid), "name_en": m.get("name_en", ""),
         "category": family_of(m.get("activity", "")) or "", "activity": m.get("activity", "")}
        for mid, m in sorted(manifest_index().items())
        if m.get("kind", "business") != "platform"  # always on, never toggled
    ]


@router.get("/modules")
async def list_modules(_: PlatformStaff = Depends(require_admin)):
    return {"items": module_catalog()}


class SetModules(BaseModel):
    active_modules: list[str]


@router.put("/tenants/{tenant_id}/modules")
async def set_modules(
    tenant_id: uuid.UUID,
    body: SetModules,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: PlatformStaff = Depends(require_admin),
):
    body.active_modules = canonical_modules(body.active_modules)
    known = {m["id"] for m in module_catalog()}
    unknown = set(body.active_modules) - known - {"pos", "inventory", "sales", "finance", "hr", "operations", "purchases", "contacts"}
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown modules: {', '.join(sorted(unknown))}")
    t = await get_tenant(db, tenant_id)
    before = set(t.active_modules or [])
    t.active_modules = list(dict.fromkeys(body.active_modules))
    await bind_tenant(db, t.id)
    await set_active_modules(db, t.active_modules)
    await db.commit()
    after = set(t.active_modules)
    await record(db, admin, "tenant_modules_updated", tenant_id=t.id, request=request,
                 added=sorted(after - before), removed=sorted(before - after))
    return {"ok": True, "active_modules": t.active_modules}


async def _owner_account(db: AsyncSession, owner_id) -> dict | None:
    if not owner_id:
        return None
    o = await db.get(OwnerAccount, owner_id)
    if o is None:
        return None
    return {"id": str(o.id), "login": o.login, "full_name": o.full_name, "email": o.email,
            "email_verified": o.email_verified_at is not None, "phone": o.phone,
            "is_active": o.is_active, "last_login_at": iso(o.last_login_at)}


# ─── Open as owner ─────────────────────────────────────────────────────────


@router.post("/tenants/{tenant_id}/impersonate")
async def open_as_owner(
    tenant_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: PlatformStaff = Depends(require_admin),
):
    t = await get_tenant(db, tenant_id)
    owner = (await db.execute(
        select(User).where(User.tenant_id == t.id, User.is_active.is_(True))
        .order_by((User.role == "admin").desc(), User.created_at).limit(1)
    )).scalar_one_or_none()
    if not owner:
        raise HTTPException(status_code=404, detail="This workspace has no active user to sign in as")
    token = auth_service.issue_token(owner)["access_token"]
    await auth_service.note_sign_in(db, owner, via="mizan_team", by="Mizan")
    await record(db, admin, "tenant_impersonated", tenant_id=t.id, request=request, as_user=owner.username)
    # No cookie: the token is handed to the system app explicitly and never
    # replaces the admin's own session in this browser.
    return {"access_token": token, "slug": t.slug, "as_user": owner.username}


# ─── Delete ────────────────────────────────────────────────────────────────


@router.delete("/tenants/{tenant_id}")
async def delete_workspace(
    tenant_id: uuid.UUID,
    request: Request,
    confirm: str = Query(..., description="The workspace's slug, typed to confirm"),
    db: AsyncSession = Depends(get_db),
    admin: PlatformStaff = Depends(require_admin),
):
    t = await get_tenant(db, tenant_id)
    if confirm != (t.slug or str(t.id)):
        raise HTTPException(status_code=400, detail="Type the workspace's URL name exactly to confirm deletion")
    name, slug = t.name, t.slug
    await db.delete(t)
    await db.commit()
    from app.framework.files import purge_workspace

    await purge_workspace(tenant_id)  # its uploaded files (#114); the rows went with the workspace
    await record(db, admin, "tenant_deleted", tenant_id=tenant_id, request=request, name=name, slug=slug, workspace_name=name)
    return {"ok": True}

