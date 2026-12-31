"""The modules a workspace has on: reading them, what each needs, and the guard of a module's routes."""
from __future__ import annotations

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.catalog import canonical_module, canonical_modules
from app.core.exceptions import Refusal
from app.framework.loader import manifest_index


DEFAULT_MODULES = ["core", "inventory", "pos", "finance", "hr"]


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


async def set_active_modules(db: AsyncSession, modules: list[str]) -> None:
    """Save the current workspace's active modules, with their dependencies."""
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

    await db.commit()


def off(module_id: str) -> Refusal:
    """What the routes of a module that is off answer."""
    from app.framework.shape import part_of

    name, name_en = part_of(module_id)
    return Refusal(403, f"«{name}» مقفول. شغّله من «شكل الشغل» في الإعدادات.", f"“{name_en}” is off. Turn it on under Settings › How you work.")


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
        raise off(module_id)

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
            raise off(module_id)
        return True

    return _checker
