"""One permission system (ADR-006 phase 3, #94).

- Permissions are declared by modules in their manifest ("permissions": [{"id", "name", ...}]).
- A role is a list of permissions: the platform's standard roles (no workspace), then the
  workspace's own roles. sys_roles.grants holds the list.
- A user is assigned roles (user_role_assignments) and acts as one at a time
  (users.active_role_id). Every check uses the acting role's permissions only: no "*", no
  role-name bypass. Switching role is recorded in the audit log.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import Iterable
from contextvars import ContextVar
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Refusal
from app.platform.tenancy.context import bound_tenant_id

# The user whose request this is, for what is decided as its answer is written (inventory/costs.py). None: nobody signed in.
asking: ContextVar = ContextVar("asking", default=None)

CLINICAL_ROLES = ("doctor", "nurse", "lab_tech", "pharmacist")

# What the staff page lists permissions under, in its order. A permission says its own in its module's
# manifest ("area"); one that doesn't stands under its module's name, after the first.
AREAS = {
    "selling": ("البيع", "Selling"),
    "stock": ("المخزون والمشتريات", "Stock and purchases"),
    "customers": ("العملاء", "Customers"),
    "website": ("الموقع", "Website"),
    "money": ("الفلوس", "Money"),
    "management": ("الإدارة", "Management"),
}

# Someone whose permissions differ from their role's has a role of their own, named after both:
# `<the role's code>-<their id's start>` (own_role).
_OWN = re.compile(r"^(.+)-[0-9a-f]{8}$")


def made_from(code: str) -> str | None:
    """The code of the role that someone's own role was made from; None for a role anyone may have."""
    return m.group(1) if (m := _OWN.match(code)) else None


def declared_permissions() -> list[dict]:
    """Every permission modules declare: [{"id", "name", "name_en", "about"?, "about_en"?, "new_until"?, "area"?, "roles"?, "feature"?, "module"}]."""
    from app.framework.loader import manifest_index

    out, seen = [], set()
    for module_id, manifest in sorted(manifest_index().items()):
        for p in manifest.get("permissions", []):
            entry = p if isinstance(p, dict) else {"id": p}
            if entry["id"] not in seen:
                seen.add(entry["id"])
                out.append({**entry, "module": module_id})
    return out


def of_a_feature_off(active) -> set[str]:
    """The permissions that are part of a feature of their module ("feature") that is off: they open no screen until it is on. `active`:
    from `features.open_to`."""
    from app.framework.screens import installed

    return {p["id"] for p in declared_permissions() if p.get("feature") and not installed(p["module"], active, p["feature"])}


def all_permissions() -> list[str]:
    return sorted(p["id"] for p in declared_permissions())


def area_of(permission: dict) -> dict:
    """What a permission is listed under: its area, or its module."""
    from app.framework.loader import manifest_index

    if (area := permission.get("area")) in AREAS:
        return {"id": area, "name": AREAS[area][0], "name_en": AREAS[area][1]}
    module = manifest_index().get(permission["module"]) or permission["of"]
    return {"id": f"module:{permission['module']}", "name": module["name"], "name_en": module.get("name_en") or module["name"]}


def area_order(area_id: str) -> int:
    """The modules' own areas come after the first."""
    return list(AREAS).index(area_id) * 2 if area_id in AREAS else 1


def roles_with_work(active: list[str]) -> set[str]:
    """The standard roles with something to do in a workspace with these modules on. A role that means
    nothing without a module is named by it ("brings_roles" in its manifest); the others always do."""
    from app.framework.loader import manifest_index
    from app.framework.screens import installed
    from app.platform.permissions.roles import ROLE_LABELS, brought

    somewhere = {code for m in manifest_index().values() for code in brought(m)}
    here = {code for mid, m in manifest_index().items() if installed(mid, active) for code in brought(m)}
    return (set(ROLE_LABELS) - somewhere) | here


async def roles_in_use(db: AsyncSession) -> set[str]:
    """The codes of the roles someone here has, as they are or as the start of a role of their own."""
    codes = (await db.execute(text("SELECT DISTINCT r.code FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id "
                                   "WHERE a.tenant_id = :t AND a.is_active"), {"t": bound_tenant_id()})).scalars()
    return {made_from(c) or c for c in codes}


_standard_roles_synced = False


async def ensure_standard_roles(db: AsyncSession | None = None) -> None:
    """The platform's standard roles exist with their current permissions. Synced once per process
    in a session of its own with no workspace bound: these rows belong to the platform, and a
    request's session runs as the workspace role, which can't write them (#112)."""
    global _standard_roles_synced
    if _standard_roles_synced:
        return
    import json

    from app.db.base import AsyncSessionLocal
    from app.platform.permissions.roles import ROLE_LABELS, ROLE_LABELS_EN, standard_permissions
    from app.platform.tenancy.context import current_tenant_id

    token = current_tenant_id.set(None)
    try:
        async with AsyncSessionLocal() as own:
            await own.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            for code, label in ROLE_LABELS.items():
                await own.execute(text("""
                    INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants)
                    VALUES (gen_random_uuid(), NULL, :code, :name, :name_en, true, :clinical, CAST(:grants AS jsonb))
                    ON CONFLICT (code) WHERE tenant_id IS NULL
                    DO UPDATE SET grants = EXCLUDED.grants, name = EXCLUDED.name, name_en = EXCLUDED.name_en
                """), {"code": code, "name": label, "name_en": ROLE_LABELS_EN[code], "clinical": code in CLINICAL_ROLES,
                       "grants": json.dumps(standard_permissions(code))})
            await own.commit()
    finally:
        current_tenant_id.reset(token)
    _standard_roles_synced = True


async def role_by_code(db: AsyncSession, code: str) -> dict | None:
    await ensure_standard_roles()
    row = (await db.execute(text("SELECT * FROM sys_roles WHERE code = :c AND tenant_id IS NULL"), {"c": code})).mappings().first()
    return dict(row) if row else None


async def roles_of(db: AsyncSession, user_id) -> list[dict]:
    """The roles a user is assigned (active, in their validity window)."""
    rows = (await db.execute(text("""
        SELECT r.id, r.code, r.name, r.name_en, r.tenant_id, r.grants
        FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
        WHERE a.user_id = :u AND a.is_active
          AND (a.valid_from IS NULL OR a.valid_from <= now()) AND (a.valid_until IS NULL OR a.valid_until > now())
        ORDER BY a.created_at
    """), {"u": user_id})).mappings().all()
    return [dict(r) for r in rows]


async def load_acting(db: AsyncSession, user) -> None:
    """Set user.acting_role, user.assigned_roles and user.effective_permissions for this request, and `role_permissions`:
    all the acting role holds, before what is the whole company's is left out for who works in some branches only."""
    # Standard roles hold every permission modules declare (admin) or their defaults; sync them
    # before the first check in this process, so a newly declared permission (e.g. `designer`)
    # reaches them at once rather than after something else happens to sync. Once per process.
    from app.platform.permissions import branches

    await ensure_standard_roles()
    roles = await roles_of(db, user.id)
    acting = next((r for r in roles if r["id"] == getattr(user, "active_role_id", None)), roles[0] if roles else None)
    user.assigned_roles = roles
    user.acting_role = acting
    user.role_permissions = user.effective_permissions = frozenset(await grants_of(db, acting) if acting else ())
    if branches.manages(user.effective_permissions, bool(user.is_manager)) and not branches.every_branch(user):
        user.one_place = await branches.one_place(db)
        if not user.one_place:
            user.effective_permissions -= branches.COMPANY


def seal(user) -> str:
    """A short mark of what the person may do in this request (after load_acting). Every answer carries it (X-Access), so that an
    open app knows when it was changed, and asks again (frontend lib/myAccess.ts)."""
    acting = getattr(user, "acting_role", None)
    said = (sorted(user.effective_permissions), bool(user.is_manager), bool(user.all_branches), str(acting["id"]) if acting else None,
            sorted(str(r["id"]) for r in getattr(user, "assigned_roles", [])))
    return hashlib.sha256(repr(said).encode()).hexdigest()[:12]


async def names_holding(db: AsyncSession, permission: str) -> list[str]:
    """Who works in this workspace now and holds `permission` in any of their roles, by name."""
    return list((await db.execute(text("""
        SELECT u.full_name FROM users u
        WHERE u.tenant_id = :t AND u.is_active AND EXISTS (
          SELECT 1 FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
          WHERE a.user_id = u.id AND a.is_active
            AND (a.valid_from IS NULL OR a.valid_from <= now()) AND (a.valid_until IS NULL OR a.valid_until > now())
            AND ((r.code = 'admin' AND r.tenant_id IS NULL) OR jsonb_exists(CAST(r.grants AS jsonb), :p)))
        ORDER BY u.full_name, u.id
    """), {"t": bound_tenant_id(), "p": permission})).scalars())


async def grants_of(db: AsyncSession, role: dict) -> set[str]:
    """What acting as `role` gives in this workspace."""
    granted = set(role["grants"] or [])
    if role["code"] == "admin" and role.get("standard", role.get("tenant_id") is None):
        # The standard admin holds every permission declared in the workspace: the community
        # modules installed in it declare their own (ADR-007).
        from app.platform.community.service import workspace_permissions

        granted |= {p["id"] for p in await workspace_permissions(db)}
    return granted


def role_holds(user) -> frozenset[str]:
    """All the acting role holds: what somebody may give, who works in some branches only too."""
    return getattr(user, "role_permissions", None) or getattr(user, "effective_permissions", None) or frozenset()


def can(user, *perms: str) -> bool:
    granted = getattr(user, "effective_permissions", frozenset())
    return any(p in granted for p in perms)


async def assign_roles(db: AsyncSession, user, role_ids: list[uuid.UUID], active_role_id: uuid.UUID | None = None) -> None:
    """Replace a user's role assignments; the acting role is kept if still assigned."""
    if not role_ids:
        raise HTTPException(400, "يجب تعيين دور واحد على الأقل")
    found = (await db.execute(text("SELECT id FROM sys_roles WHERE id = ANY(:ids)"), {"ids": list(role_ids)})).scalars().all()
    if set(found) != set(role_ids):
        raise HTTPException(404, "دور غير موجود")
    await db.execute(text("DELETE FROM user_role_assignments WHERE tenant_id = :tid AND user_id = :u"),
                     {"tid": user.tenant_id, "u": user.id})
    for rid in role_ids:
        await db.execute(text(
            "INSERT INTO user_role_assignments (id, user_id, role_id, is_active, tenant_id) VALUES (gen_random_uuid(), :u, :r, true, :t)"
        ), {"u": user.id, "r": rid, "t": user.tenant_id})
    keep = active_role_id or getattr(user, "active_role_id", None)
    await db.execute(text("UPDATE users SET active_role_id = :r WHERE id = :u"),
                     {"r": keep if keep in role_ids else role_ids[0], "u": user.id})


async def set_access(db: AsyncSession, user, role_code: str, permissions: list[str] | None = None) -> None:
    """Give a user one role: the standard role for role_code, or, when their permissions differ
    from it, a workspace role of their own (so their access is exactly `permissions`)."""
    standard = await role_by_code(db, role_code)
    if permissions is None or (standard and sorted(set(permissions)) == sorted(standard["grants"] or [])):
        if not standard:
            raise HTTPException(400, f"Invalid role: {role_code}")
        await assign_roles(db, user, [standard["id"]])
        return
    unknown = set(permissions) - set(all_permissions())
    if unknown:
        raise HTTPException(400, f"صلاحيات غير معروفة: {', '.join(sorted(unknown))}")
    await assign_roles(db, user, [await own_role(db, user, standard or {"code": role_code, "name": role_code}, permissions)])


async def own_role(db: AsyncSession, user, role: dict, permissions, besides: Iterable[uuid.UUID] = ()) -> uuid.UUID:
    """`user`'s own role, made from `role`, with exactly `permissions`. The roles `besides` stay as they are."""
    import json

    from app.platform.permissions.roles import ROLE_LABELS_EN

    held = {r.code: r for r in await db.execute(text("""
        SELECT r.code, bool_or(a.user_id = :u) AS mine, bool_or(a.user_id <> :u OR r.id = ANY(:besides)) AS taken
          FROM sys_roles r JOIN user_role_assignments a ON a.role_id = r.id AND a.tenant_id = :t
         WHERE r.tenant_id = :t GROUP BY r.code"""), {"t": user.tenant_id, "u": user.id, "besides": list(besides)})}
    code = next((c for c, r in held.items() if r.mine and not r.taken and made_from(c) == role["code"]), f"{role['code']}-{str(user.id)[:8]}")
    if code in held and held[code].taken:  # given to someone else too, as any role can be: theirs stays as it is
        code = f"{role['code']}-{uuid.uuid4().hex[:8]}"
    who = f" — {user.full_name or user.username}"
    return (await db.execute(text("""
        INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants)
        VALUES (gen_random_uuid(), :t, :code, :name, :name_en, false, :clinical, CAST(:g AS jsonb))
        ON CONFLICT (code, tenant_id) DO UPDATE SET grants = EXCLUDED.grants, name = EXCLUDED.name, name_en = EXCLUDED.name_en
        RETURNING id
    """), {"t": user.tenant_id, "code": code, "name": role["name"] + who,
           "name_en": ROLE_LABELS_EN.get(role["code"], role.get("name_en") or role["name"]) + who,
           "clinical": role["code"] in CLINICAL_ROLES, "g": json.dumps(sorted(set(permissions)))})).scalar_one()


async def switch_role(db: AsyncSession, user, role_id: uuid.UUID) -> dict:
    """Act as another of one's assigned roles (recorded in the audit log)."""
    from app.platform.audit.service import log as audit_log

    roles = await roles_of(db, user.id)
    target = next((r for r in roles if r["id"] == role_id), None)
    if not target:
        raise HTTPException(403, "هذا الدور غير مُسند إليك")
    previous = getattr(user, "acting_role", None)
    await db.execute(text("UPDATE users SET active_role_id = :r WHERE id = :u"), {"r": role_id, "u": user.id})
    await audit_log(db, "user", "switch_role", user.id, user.full_name, user.id,
                    {"from": previous["code"] if previous else None, "to": target["code"],
                     "at": datetime.now(UTC).isoformat()}, f"العمل بدور {target['name']}")
    user.active_role_id = role_id
    await load_acting(db, user)
    return target


def ensure_within(user, permissions) -> None:
    """No privilege escalation: you can only grant what your acting role holds."""
    beyond = set(permissions) - role_holds(user)
    if beyond:
        named = [p for p in declared_permissions() if p["id"] in beyond] or [{"name": p, "name_en": p} for p in sorted(beyond)]
        raise Refusal(403, f"ماينفعش تدّي حاجة دورك نفسه مش معاه: {'، '.join(p['name'] for p in named)}",
                      f"You can't give what your own role doesn't have: {', '.join(p['name_en'] for p in named)}")


async def available_roles(db: AsyncSession) -> list[dict]:
    """The platform's standard roles, then this workspace's own. (Catalogue roles seeded by
    /authz/seed that hold no permissions are left out.)"""
    from app.platform.permissions.roles import ROLE_LABELS

    await ensure_standard_roles()
    rows = (await db.execute(text(
        "SELECT id, code, name, name_en, grants, tenant_id IS NULL AS standard FROM sys_roles"
        " WHERE tenant_id IS NOT NULL OR code = ANY(:std) ORDER BY tenant_id NULLS FIRST, name"
    ), {"std": list(ROLE_LABELS)})).mappings().all()
    order = list(ROLE_LABELS)
    return sorted((dict(r) for r in rows), key=lambda r: order.index(r["code"]) if r["standard"] else len(order))
