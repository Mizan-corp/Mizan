"""Roles and who holds them (ADR-006 phase 3): /authz/access/…, all with the 'users' permission."""
import json
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Refusal
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.audit.service import changed, log as audit_log
from app.platform.auth.models.user import User
from app.platform.permissions import access, branches, rights
from app.platform.permissions.roles import role_name_en
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/access", tags=["roles and access"])  # under /authz


class RoleIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    grants: list[str] = []


class RoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    grants: list[str] | None = None


class UserPositionIn(BaseModel):
    position_id: uuid.UUID | None = None


class UserRolesIn(BaseModel):
    role_ids: list[uuid.UUID] = Field(min_length=1)
    active_role_id: uuid.UUID | None = None


def _out(r: dict) -> dict:
    return {"id": str(r["id"]), "code": r["code"], "name": r["name"], "name_en": role_name_en(r),
            "grants": sorted(r["grants"] or []), "standard": bool(r.get("standard", r.get("tenant_id") is None))}


class AreaOut(BaseModel):
    id: str
    name: str
    name_en: str


class PermissionOut(BaseModel):
    id: str
    name: str
    name_en: str | None = None
    # What it gives, in a sentence, where its name doesn't say it.
    about: str | None = None
    about_en: str | None = None
    # Came lately: said beside it for a while ("new_until" where it is declared).
    is_new: bool = False
    module: str
    installed: bool
    # What it is listed under.
    area: AreaOut
    # «كل الفروع» widens it, and it is the whole company's: it opens nothing without that (branches.MANAGING, COMPANY).
    manages: bool
    company: bool
    # Whoever asks may give it.
    may_give: bool


class RoleOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    name_en: str | None
    grants: list[str]
    standard: bool
    # What it does, in a sentence; none for a role the workspace made.
    about: str | None
    about_en: str | None
    # Its work is here: a doctor's isn't in a shop with no clinic.
    here: bool
    # Someone's own: the code of the role it was made from (access.own_role).
    made_from: str | None
    may_give: bool


@router.get("/permissions", response_model=list[PermissionOut])
async def list_permissions(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("users"))):
    """Every permission that can be granted, area by area, each saying whether its module, and its feature when it is
    part of one, is on in this workspace (the staff page lists those, and any the person already holds)."""
    from app.framework.features import open_to
    from app.framework.screens import installed
    from app.platform.community.service import workspace_permissions

    modules, features = await open_to(db)
    active = {*modules, *features}
    found = ([{**p, "installed": installed(p["module"], active, p.get("feature"))} for p in access.declared_permissions()]
             + [{**p, "installed": True} for p in await workspace_permissions(db)])
    return sorted(({**p, "area": access.area_of(p), "manages": p["id"] in branches.MANAGING, "company": p["id"] in branches.COMPANY,
                    "is_new": clock.today().isoformat() < p.get("new_until", ""),
                    "may_give": p["id"] in access.role_holds(user)} for p in found), key=lambda p: access.area_order(p["area"]["id"]))


@router.get("/roles", response_model=list[RoleOut])
async def list_roles(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("users"))):
    from app.framework.activation import get_active_modules
    from app.platform.permissions.roles import ROLE_ABOUT

    # One that someone has stays, whatever is on now.
    here = access.roles_with_work(await get_active_modules(db)) | await access.roles_in_use(db)
    out = []
    for r in await access.available_roles(db):
        about = ROLE_ABOUT.get(r["code"]) if r["standard"] else None
        grants = await access.grants_of(db, r)
        out.append({**_out({**r, "grants": grants}), "may_give": set(grants) <= access.role_holds(user), "about": about and about[0], "about_en": about and about[1],
                    "here": not r["standard"] or r["code"] in here, "made_from": access.made_from(r["code"])})
    return out


async def _check_grants(db: AsyncSession, grants: list[str], user) -> list[str]:
    from app.platform.community.service import workspace_permissions

    known = set(access.all_permissions()) | {p["id"] for p in await workspace_permissions(db)}
    unknown = set(grants) - known
    if unknown:
        raise HTTPException(400, f"صلاحيات غير معروفة: {', '.join(sorted(unknown))}")
    rights.may_give(user, grants)
    return sorted(set(grants))


@router.post("/roles", status_code=201)
async def create_role(data: RoleIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("users"))):
    await _runs_roles(db, user)
    grants = await _check_grants(db, data.grants, user)
    code = "ws-" + (re.sub(r"[^a-z0-9]+", "-", data.name.lower()).strip("-")[:40] or "role") + "-" + uuid.uuid4().hex[:6]
    row = (await db.execute(text("""
        INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants)
        VALUES (gen_random_uuid(), :t, :code, :name, :name, false, false, CAST(:g AS jsonb))
        RETURNING id, code, name, name_en, grants, tenant_id
    """), {"t": user.tenant_id, "code": code, "name": data.name.strip(), "g": json.dumps(grants)})).mappings().one()
    await audit_log(db, "role", "create", user.id, user.full_name, row["id"], {"name": row["name"], "added": grants}, f"إضافة دور {row['name']}")
    await db.commit()
    return _out(dict(row))


async def _runs_roles(db: AsyncSession, user) -> None:
    """A role is the whole company's: whoever holds it, in whichever branch, does what it says."""
    if not await branches.runs_company(db, user):
        raise Refusal(403, "الأدوار بتمشي على كل الفروع، واللي يعدّلها المدير العام. صلاحيات حد من فرعك بتغيّرها من صفحته.",
                      "Roles apply in every branch, and the general manager changes them. Change what someone in your branch may do on their own page.")


async def _workspace_role(db: AsyncSession, role_id: uuid.UUID) -> dict:
    row = (await db.execute(text("SELECT id, code, name, name_en, grants, tenant_id FROM sys_roles WHERE id = :id"),
                            {"id": role_id})).mappings().first()
    if not row:
        raise HTTPException(404, "الدور غير موجود")
    if row["tenant_id"] is None:
        raise HTTPException(403, "الأدوار القياسية لا تُعدَّل؛ أنشئ دورًا خاصًا بالمنشأة")
    return dict(row)


@router.put("/roles/{role_id}")
async def update_role(role_id: uuid.UUID, data: RoleUpdate, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm("users"))):
    await _runs_roles(db, user)
    role = await _workspace_role(db, role_id)
    before = dict(role)
    rights.may_give(user, before["grants"] or [])  # can't take over a role above your own
    if data.grants is not None:
        role["grants"] = await _check_grants(db, data.grants, user)
    if data.name is not None:
        if role["name_en"] == role["name"]:  # the one name the owner wrote, kept in both columns
            role["name_en"] = data.name.strip()
        role["name"] = data.name.strip()
    await db.execute(text("UPDATE sys_roles SET name = :n, name_en = :en, grants = CAST(:g AS jsonb), updated_at = now()"
                          " WHERE id = :id"), {"n": role["name"], "en": role["name_en"], "g": json.dumps(role["grants"]),
                                               "id": role_id})
    await rights.role_changed(db, role, before["grants"] or [])
    had, has = set(before["grants"] or []), set(role["grants"] or [])
    if changes := {**changed({"name": before["name"]}, {"name": role["name"]}),
                   **({"added": sorted(has - had)} if has - had else {}), **({"removed": sorted(had - has)} if had - has else {})}:
        await audit_log(db, "role", "update", user.id, user.full_name, role_id, changes, f"تعديل دور {role['name']}")
    await db.commit()
    return _out(role)


@router.delete("/roles/{role_id}", status_code=204)
async def delete_role(role_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("users"))):
    await _runs_roles(db, user)
    role = await _workspace_role(db, role_id)
    rights.may_give(user, role["grants"] or [])
    holders = await db.scalar(text("SELECT count(*) FROM user_role_assignments WHERE tenant_id = :tid AND role_id = :id"),
                              {"tid": bound_tenant_id(), "id": role_id})
    if holders:
        raise HTTPException(409, f"الدور مُسند إلى {holders} مستخدم؛ أزله منهم أولًا")
    await db.execute(text("DELETE FROM sys_roles WHERE id = :id"), {"id": role_id})
    await audit_log(db, "role", "delete", user.id, user.full_name, role_id, {"name": role["name"]}, f"حذف دور {role['name']}")
    await db.commit()


@router.get("/users/{user_id}/roles")
async def user_roles(user_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("users"))):
    target = await rights.person(db, user, user_id)
    roles = await access.roles_of(db, user_id)
    return {"roles": [_out(r) for r in roles],
            "active_role_id": str(target.active_role_id) if target.active_role_id else None}


@router.put("/users/{user_id}/roles")
async def set_user_roles(user_id: uuid.UUID, data: UserRolesIn, db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_perm("users"))):
    """The owner (or anyone with 'users') assigns roles; the user then acts as one at a time."""
    target = await rights.person(db, user, user_id)
    roles = {r["id"]: r for r in await access.available_roles(db)}
    if any(rid not in roles for rid in data.role_ids):
        raise HTTPException(404, "دور غير موجود")
    had = sorted(r["name"] for r in await access.roles_of(db, user_id))
    await rights.give_roles(db, user, target, [roles[rid] for rid in data.role_ids], data.active_role_id)
    if changes := changed({"roles": had}, {"roles": sorted(roles[rid]["name"] for rid in data.role_ids)}):
        await audit_log(db, "user", "assign_roles", user.id, user.full_name, user_id, changes, f"أدوار {target.full_name}")
    await db.commit()
    return {"roles": [_out(roles[rid]) for rid in data.role_ids]}


@router.get("/positions")
async def list_positions(db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("users"))):
    """Job titles (standard, then the workspace's own), each with the roles it suggests."""
    from app.platform.permissions.positions import list_positions as _list

    sector = await db.scalar(text("SELECT sector FROM tenants WHERE id = :t"), {"t": _.tenant_id}) if _.tenant_id else None
    roles = {r["code"]: str(r["id"]) for r in await access.available_roles(db) if r.get("standard")}
    return [{"id": str(p["id"]), "code": p["code"], "name": p["name"], "name_en": p["name_en"],
             "activity": p["activity"], "standard": p["standard"], "here": p["here"],
             "suggested_role_ids": [roles[c] for c in p["suggested_roles"] if c in roles]}
            for p in await _list(db, sector)]


@router.put("/users/{user_id}/position")
async def set_user_position(user_id: uuid.UUID, data: UserPositionIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_perm("users"))):
    """A user's job title. It suggests roles but grants nothing by itself."""
    from app.platform.permissions.positions import set_position

    target = await rights.person(db, user, user_id)
    await rights.may_change(db, user, target)
    if data.position_id is not None:
        found = await db.scalar(text("SELECT 1 FROM org_positions WHERE id = :p AND (tenant_id = :t OR tenant_id IS NULL) AND is_active"),
                                {"p": data.position_id, "t": target.tenant_id})
        if not found:
            raise HTTPException(404, "المسمى الوظيفي غير موجود")
    titles = text("SELECT p.name FROM user_positions u JOIN org_positions p ON p.id = u.position_id WHERE u.user_id = :u LIMIT 1")
    had = await db.scalar(titles, {"u": user_id})
    await set_position(db, target, data.position_id)
    if changes := changed({"position": had}, {"position": await db.scalar(titles, {"u": user_id})}):
        await audit_log(db, "user", "position", user.id, user.full_name, user_id, changes, f"مسمى {target.full_name}")
    await db.commit()
    return {"position_id": str(data.position_id) if data.position_id else None}
