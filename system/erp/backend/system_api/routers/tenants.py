"""Public tenant resolution used by the system app to bootstrap a workspace
from its URL slug, custom domain or storefront slug."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.sectors import SECTOR_PRIMARY_MODULES, SECTOR_PRIMARY_ROUTES
from app.db.base import get_db
from app.platform.settings.branding import SIGN_IN_LOOKS
from app.platform.settings.models import StoreSetting
from app.platform.tenancy.addresses import moved_workspace
from app.platform.tenancy.models import Tenant
from app.platform.themes.service import resolved as workspace_theme

router = APIRouter(prefix="/tenants", tags=["tenants"])


@router.get("/resolve/{slug_or_domain}")
async def resolve_tenant_slug(slug_or_domain: str, db: AsyncSession = Depends(get_db)):
    """Resolves a tenant by slug (e.g. 'monset-gym') or custom domain (e.g. 'erp.monset-gym.com').
    Returns basic company routing profile, active modules, and palette for client app bootstrap.
    """
    clean_identifier = slug_or_domain.strip().lower()
    if not clean_identifier or clean_identifier in ("undefined", "null", "none"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="المعرف المطلوب غير صالح",
        )
    stmt = select(Tenant).where(
        (func.lower(Tenant.slug) == clean_identifier)
        | (func.lower(Tenant.custom_domain) == clean_identifier)
        | (func.lower(Tenant.storefront_slug) == clean_identifier)
    )
    tenant = (await db.execute(stmt)).scalar_one_or_none()
    moved = tenant is None
    if moved:  # an address it had before: `slug` in the answer is the one it has now
        tenant = await moved_workspace(db, clean_identifier)
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"المنشأة ذات المعرف '{slug_or_domain}' غير موجودة في ميزان",
        )


    active_mods = tenant.active_modules
    if not active_mods or active_mods == ["pos", "inventory"]:
        active_mods = SECTOR_PRIMARY_MODULES.get(tenant.sector, ["pos", "inventory", "finance"])

    primary_route = SECTOR_PRIMARY_ROUTES.get(tenant.sector)
    if not primary_route:  # a developer's activity (ADR-012)
        from app.framework.variants import activity

        home = activity(tenant.sector).get("home")
        primary_route = home if isinstance(home, str) and home.startswith("/") else "/pos"

    s_rows = (await db.execute(
        select(StoreSetting).where(
            StoreSetting.tenant_id == tenant.id,
            StoreSetting.key.in_([
                "store_name",
                "company_name_ar",
                "company_name_en",
                "logo_url",
                "login_title",
                "login_subtitle",
                "login_cover_url",
                "login_support_contact",
                "theme_primary",
                "theme_color",
                "login_show_powered_by",
                "login_look",
            ])
        )
    )).scalars().all()
    s_map = {row.key: row.value for row in s_rows}

    login_config = {
        # The business name as the owner wrote it, per language. company_name stays the
        # fallback so a workspace that has only ever set one name reads exactly as before.
        "company_name": s_map.get("store_name") or tenant.name,
        "company_name_ar": s_map.get("company_name_ar") or "",
        "company_name_en": s_map.get("company_name_en") or "",
        "logo_url": s_map.get("logo_url") or (tenant.palette or {}).get("logo_url"),
        "login_title": s_map.get("login_title") or (tenant.palette or {}).get("login_title"),
        "login_subtitle": s_map.get("login_subtitle") or (tenant.palette or {}).get("login_subtitle"),
        "cover_url": s_map.get("login_cover_url") or (tenant.palette or {}).get("login_cover_url"),
        "support_contact": s_map.get("login_support_contact") or (tenant.palette or {}).get("support_contact"),
        "primary_color": s_map.get("theme_primary") or s_map.get("theme_color") or (tenant.palette or {}).get("primary"),
        "show_powered_by": s_map.get("login_show_powered_by", "true") != "false",
        "look": s_map["login_look"] if s_map.get("login_look") in SIGN_IN_LOOKS else SIGN_IN_LOOKS[0],
    }

    return {
        "id": str(tenant.id),
        "name": tenant.name,
        # The workspace's own logo, the same value the settings page uploads and the shell draws.
        # Empty when the owner has not set one: the surfaces then show the workspace's name or
        # initial, never the platform's mark.
        "logo_url": login_config["logo_url"] or None,
        "slug": tenant.slug,
        "moved": moved,
        "custom_domain": tenant.custom_domain,
        "business_type": tenant.business_type,
        "sector": tenant.sector,
        "primary_route": primary_route,
        "status": tenant.status,
        "plan": tenant.plan,
        "palette": tenant.palette,
        "theme": await workspace_theme(db, tenant),
        "deployment_mode": tenant.deployment_mode,
        "active_modules": active_mods,
        "limits": tenant.limits,
        "login_config": login_config,
    }


