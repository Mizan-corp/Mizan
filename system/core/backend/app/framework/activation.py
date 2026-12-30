"""Universal Modular App Engine for Mizan ERP.

Provides a pluggable module registry, business presets (Retail, Restaurant,
Pharmacy, Clinic), dependency resolution, and tenant-scoped module
activation.
"""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.platform.settings.models import StoreSetting
from app.catalog import canonical_module, canonical_modules
from app.framework.loader import manifest_index


@dataclass
class BusinessPreset:
    id: str
    name: str
    name_en: str
    icon: str
    badge: str
    description: str
    modules: list[str]


# Pre-packaged Business Vertical Bundles
BUSINESS_PRESETS: dict[str, BusinessPreset] = {
    "retail": BusinessPreset(
        id="retail",
        name="تجارة وتجزئة ومستودعات",
        name_en="Retail & Supermarket",
        icon="Store",
        badge="الأكثر شيوعاً",
        description="الحزمة الكاملة للمحلات التجارية، السوبرماركت، والمتاجر الاستهلاكية ومستودعات التجزئة.",
        modules=["core", "inventory", "pos", "finance", "hr"],
    ),
    "restaurant": BusinessPreset(
        id="restaurant",
        name="مطاعم، كافيهات، وضيافة",
        name_en="Restaurant & Hospitality",
        icon="UtensilsCrossed",
        badge="مخصص للمطاعم",
        description="إدارة متكاملة لصالة الطعام، تقسيم الطاولات، شاشات المطبخ، حسم مخزون المكونات الخام، والتوصيل.",
        modules=["core", "pos", "restaurant", "inventory", "finance"],
    ),
    "pharmacy": BusinessPreset(
        id="pharmacy",
        name="صيدليات، مستودعات أدوية، ومراكز صرف",
        name_en="Pharmacy & Pharmaceuticals",
        icon="Pill",
        badge="مخصص للصيدليات",
        description="إدارة صرف الروشتات، تتبع تواريخ الصلاحية والتشغيلات (FEFO)، وبدائل الأدوية العلمية، ودفتر السموم والمخدرات.",
        modules=["core", "inventory", "pos", "finance", "pharmacy"],
    ),
    "healthcare": BusinessPreset(
        id="healthcare",
        name="عيادات ومراكز طبية ومستشفيات",
        name_en="Clinics & Healthcare Hospital",
        icon="Stethoscope",
        badge="مراكز طبية",
        description="الملفات الطبية الإلكترونية EMR، حجز المواعيد والكشوفات، الروشتات الرقمية e-Rx، الفحوصات، وإدارة غرف وأسِرّة التنويم والمطالبات.",
        modules=["core", "clinic", "pharmacy", "finance"],
    ),
}

DEFAULT_MODULES = ["core", "inventory", "pos", "finance", "hr"]
DEFAULT_PRESET = "retail"

SECTOR_TO_PRESET: dict[str, str] = {
    "general": "general",  # no preset of its own: the app then shows no activity badge
    "retail": "retail", "restaurant": "restaurant", "pharmacy": "pharmacy", "healthcare": "healthcare",
    "plumbing": "retail", "electrical": "retail", "tiles": "retail", "paint": "retail",
}


async def get_active_modules(db: AsyncSession) -> list[str]:
    """The current workspace's active modules: tenants.active_modules, the only source
    (ADR-006 phase 1; the installed_modules setting was folded into it by migration v50)."""
    from app.platform.tenancy.context import current_tenant_id
    from app.platform.tenancy.models import Tenant

    tid = current_tenant_id.get()
    if tid is not None:
        mods = await db.scalar(select(Tenant.active_modules).where(Tenant.id == tid))
        if mods:
            from app.framework.composition import system_modules

            return canonical_modules(["core", *system_modules(), *mods])
    return with_dependencies(DEFAULT_MODULES)


async def get_active_preset(db: AsyncSession) -> str:
    """Retrieve active preset identifier."""
    result = await db.execute(select(StoreSetting).where(StoreSetting.key == "active_business_preset"))
    row = result.scalar_one_or_none()
    if row and row.value:
        return row.value
    # Fallback for tenants created before preset was persisted: derive from sector.
    try:
        from app.platform.tenancy.context import current_tenant_id
        from app.platform.tenancy.models import Tenant

        tid = current_tenant_id.get()
        if tid is not None:
            t = (await db.execute(select(Tenant).where(Tenant.id == tid))).scalar_one_or_none()
            if t and getattr(t, "sector", None):
                return SECTOR_TO_PRESET.get(t.sector, "retail")
    except Exception:
        pass
    return DEFAULT_PRESET


def with_dependencies(modules: list[str]) -> list[str]:
    """The modules and everything they need, directly or through others (sales needs pos, which
    needs finance…), in order: each module first, then what it adds. Unknown ids are kept."""
    index = manifest_index()
    out = list(dict.fromkeys(modules))
    i = 0
    while i < len(out):
        for dep in index.get(out[i], {}).get("dependencies", []):
            if dep not in out:
                out.append(dep)
        i += 1
    return out


async def set_active_modules(db: AsyncSession, modules: list[str], preset_id: str | None = None) -> None:
    """Save the current workspace's active modules (with their dependencies) and preset."""
    from app.platform.tenancy.context import current_tenant_id
    from app.platform.tenancy.models import Tenant

    tid = current_tenant_id.get()
    if tid is None:
        raise HTTPException(status_code=400, detail="لا توجد منشأة محددة")

    from app.framework.composition import system_modules

    clean_mods = with_dependencies(canonical_modules(["core", *system_modules(), *modules]))

    tenant = await db.get(Tenant, tid)
    if tenant is None:
        raise HTTPException(status_code=404, detail="المنشأة غير موجودة")
    tenant.active_modules = clean_mods

    if preset_id:
        res_p = await db.execute(select(StoreSetting).where(StoreSetting.key == "active_business_preset"))
        row_p = res_p.scalar_one_or_none()
        if row_p:
            row_p.value = preset_id
        else:
            db.add(StoreSetting(key="active_business_preset", value=preset_id))

    await db.commit()


def require_activity(module_id: str):
    """FastAPI dependency for an activity's module (restaurant, kitchen_display…): the module, or
    another module of the same activity, is on in the workspace. The activities' modules used to answer
    every signed-in user of every workspace; an activity's sub-modules (kitchen_display) are reached
    from its main screen, so any module of the activity opens them."""
    module_id = canonical_module(module_id)

    from app.dependencies import get_current_user

    async def _activity_checker(db: AsyncSession = Depends(get_db), _user=Depends(get_current_user)):
        index = manifest_index()
        activity = index.get(module_id, {}).get("activity")
        active = await get_active_modules(db)
        if module_id in active or any(index.get(m, {}).get("activity") == activity for m in active):
            return True
        name = index.get(module_id, {}).get("name", module_id)
        raise HTTPException(
            status_code=403,
            detail=f"وحدة «{name}» غير مفعلة في اشتراك المنشأة الحالي. يمكنك تفعيلها من متجر الإضافات.",
        )

    return _activity_checker


def require_module(module_id: str, *or_ids: str):
    """FastAPI dependency to guard endpoints requiring a specific active module, or one of `or_ids` in its place."""
    module_id, *others = map(canonical_module, (module_id, *or_ids))

    from app.dependencies import get_current_user

    # Depends on the user so the workspace is bound before its modules are read; without it the
    # guard read the modules with no workspace bound (another workspace's, or several).
    async def _checker(db: AsyncSession = Depends(get_db), _user=Depends(get_current_user)):
        active = await get_active_modules(db)
        if module_id not in active and not any(m in active for m in others):
            index = manifest_index()
            name = index.get(module_id, {}).get("name", module_id)
            raise HTTPException(
                status_code=403,
                detail=f"وحدة «{name}» غير مفعلة في اشتراك المنشأة الحالي. يمكنك تفعيلها من متجر الإضافات.",
            )
        return True

    return _checker
