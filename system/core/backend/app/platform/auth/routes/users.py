import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select, text, update as sqlupdate
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.db.base import get_db
from app.dependencies import get_current_user, require_perm
from app.platform.audit.service import changed, log as audit_log, with_names
from app.platform.auth.models.user import User, user_warehouses
from app.platform.auth.schemas.user import PasswordReset, SetUserWarehouses, UserAccess, UserCreate, UserOut, UserUpdate, WorkIn, WorkOut
from app.platform.auth.services import auth as auth_service
from app.platform.auth.services import branches as branches_service
from app.platform.auth.services import person
from app.platform.permissions import rights
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/managers")
async def list_managers(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Any authenticated user can get the list of managers (for shift close)."""
    rows = await db.execute(text("SELECT id, full_name FROM users WHERE tenant_id = :tid AND is_manager = true "
                                 "AND is_active = true ORDER BY full_name"), {"tid": bound_tenant_id()})
    return [{"id": str(r.id), "full_name": r.full_name} for r in rows.fetchall()]


@router.get("/branch-setters")
async def list_branch_setters(db: AsyncSession = Depends(get_db), _=Depends(get_current_user)):
    """Names of who manages users here: a cashier with no branch yet is told whom to ask."""
    return await branches_service.who_sets_branches(db)


@router.get("/me/settings")
async def get_my_settings(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Per-user personal settings (separate from global store settings)."""
    return {"settings": current_user.settings or {}}


@router.get("/staff")
async def list_staff(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """List active users in the current tenant for staff selectors."""
    rows = await db.execute(
        select(User.id, User.full_name, User.role)
        .where(User.tenant_id == current_user.tenant_id, User.is_active.is_(True))
        .order_by(User.full_name)
    )
    return [
        {"id": str(row.id), "full_name": row.full_name, "role": row.role}
        for row in rows
    ]


@router.put("/me/settings")
async def update_my_settings(data: dict[str, Any], db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Update per-user personal settings (merges into existing)."""
    incoming = data.get("settings") if isinstance(data.get("settings"), dict) else data
    merged = {**(current_user.settings or {}), **(incoming or {})}
    await db.execute(sqlupdate(User).where(User.id == current_user.id).values(settings=merged))
    await db.commit()
    current_user.settings = merged
    return {"settings": merged}


@router.get("")
async def list_users(include_stopped: bool = False, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("users"))):
    rows = await db.execute(text("""
        SELECT u.*, w.name as default_warehouse_name,
               (SELECT json_agg(json_build_object('id', r.id, 'code', r.code, 'name', r.name, 'name_en', r.name_en,
                                                  'standard', r.tenant_id IS NULL) ORDER BY a.created_at)
                FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
                WHERE a.user_id = u.id AND a.is_active) AS roles,
               ar.name AS acting_role_name, ar.code AS acting_role_code, ar.name_en AS acting_role_name_en,
               ar.tenant_id IS NULL AS acting_role_standard,
               (SELECT op.id FROM user_positions up JOIN org_positions op ON op.id = up.position_id
                WHERE up.user_id = u.id ORDER BY up.is_primary DESC, up.created_at DESC LIMIT 1) AS position_id,
               (SELECT op.name FROM user_positions up JOIN org_positions op ON op.id = up.position_id
                WHERE up.user_id = u.id ORDER BY up.is_primary DESC, up.created_at DESC LIMIT 1) AS position_name,
               (SELECT op.name_en FROM user_positions up JOIN org_positions op ON op.id = up.position_id
                WHERE up.user_id = u.id ORDER BY up.is_primary DESC, up.created_at DESC LIMIT 1) AS position_name_en
        FROM users u
        LEFT JOIN warehouses w ON w.id = u.default_warehouse_id
        LEFT JOIN sys_roles ar ON ar.id = u.active_role_id
        WHERE (u.is_active OR :stopped) AND u.tenant_id = :t ORDER BY u.is_active DESC, u.full_name
    """), {"t": current_user.tenant_id, "stopped": include_stopped})
    # Explicit workspace filter on top of RLS (#112). The legacy per-user permissions column no
    # longer decides anything (roles do), and password hashes never leave the server.
    branches = await branches_service.branches_of_users(db)
    return [{**_listed(dict(r._mapping)), **branches[r.id]} for r in rows.fetchall()]


def _listed(row: dict) -> dict:
    """A user as the list sends them: roles named in both languages (E1-06b), no secrets."""
    from app.platform.permissions.roles import role_name_en

    out = {k: v for k, v in row.items() if k not in ("permissions", "password_hash", "acting_role_code",
                                                      "acting_role_standard")}
    out["roles"] = [{"id": r["id"], "code": r["code"], "name": r["name"], "name_en": role_name_en(r)}
                    for r in row["roles"]] if row["roles"] else row["roles"]
    out["acting_role_name_en"] = role_name_en({"code": row["acting_role_code"], "name": row["acting_role_name"],
                                               "name_en": row["acting_role_name_en"],
                                               "standard": row["acting_role_standard"]}) if row["acting_role_code"] else None
    return out


@router.post("", response_model=UserOut)
async def create_user(data: UserCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("users"))):
    if current_user.tenant_id:
        from app.platform.billing.services.plan_gating import check_user_creation_limit
        await check_user_creation_limit(db, current_user.tenant_id)
    await _workspace_warehouses(db, data.warehouse_ids or [])
    return await auth_service.create_user(db, data, current_user)


@router.get("/{user_id}", response_model=UserOut)
async def get_user(user_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(require_perm("users"))):
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise NotFoundError("User not found")
    return user


@router.put("/{user_id}", response_model=UserOut)
async def update_user(user_id: uuid.UUID, data: UserUpdate, db: AsyncSession = Depends(get_db),
                      current_user: User = Depends(require_perm("users"))):
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise NotFoundError("User not found")
    from app.platform.permissions.roles import ROLE_LABELS
    await rights.may_change(db, current_user, user)
    fields = data.model_dump(exclude_unset=True)
    before = {k: getattr(user, k) for k in fields}
    for k, v in fields.items():
        if k == "is_manager":
            rights.set_manager(current_user, user, bool(v))
        elif k == "role":
            continue  # below
        elif k == "default_warehouse_id":
            if v is not None:
                await _workspace_warehouses(db, [v])
            user.default_warehouse_id = v
        elif v is not None:
            setattr(user, k, str(v) if isinstance(v, str) and v != "" else v)
    # Validate role
    if "role" in fields and fields["role"] not in ROLE_LABELS:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail=f"Invalid role: {fields['role']}")
    if "role" in fields:
        # A new role name gives the standard role for it (access follows the role).
        await rights.give_access(db, current_user, user, fields["role"])
    if changes := await with_names(db, changed(before, {k: getattr(user, k) for k in fields}), {"default_warehouse_id": "warehouses"}):
        await audit_log(db, "user", "update", current_user.id, current_user.full_name, user_id, changes, f"تعديل {user.full_name}")
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/{user_id}/reset-password", status_code=204)
async def reset_password(user_id: uuid.UUID, data: PasswordReset, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("users"))):
    from app.platform.auth.security import hash_password
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise NotFoundError()
    if user.owner_account_id:
        # The owner's own login: its password is the owner account's, changed in the owner panel (#75).
        from fastapi import HTTPException

        raise HTTPException(409, "هذا حساب المالك: تُغيَّر كلمة مروره من لوحة المالك")
    await rights.may_change(db, current_user, user)  # whoever sets a password can sign in with it
    from app.platform.auth.services.logins import check_password
    from app.platform.auth.sessions import sessions_end_now

    check_password(data.password, user.username)
    user.password_hash = hash_password(data.password)
    user.tokens_valid_after = sessions_end_now()  # their open sessions end (#77)
    # HR's own log keeps its row while it is the only screen that shows one.
    await db.execute(text(
        "INSERT INTO hr_audit_log (id, tenant_id, action_type, entity_type, entity_id, performed_by, reason, details) VALUES (gen_random_uuid(), :tid, 'update', 'user', :eid, :by, 'إعادة تعيين كلمة المرور', CAST(:det AS jsonb))"
    ), {"tid": str(current_user.tenant_id), "eid": str(user_id), "by": current_user.id, "det": '{"action":"password_reset"}'})
    await audit_log(db, "user", "reset_password", current_user.id, current_user.full_name, user_id,
                    note=f"كلمة مرور جديدة لـ {user.full_name}")
    await db.commit()


@router.delete("/{user_id}", status_code=204)
async def delete_user(user_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user=Depends(require_perm("users"))):
    await _set_access(db, current_user, await _workspace_user(db, user_id), active=False)


@router.put("/{user_id}/access", response_model=UserOut)
async def set_user_access(user_id: uuid.UUID, data: UserAccess, db: AsyncSession = Depends(get_db),
                          current_user: User = Depends(require_perm("users"))):
    """Stop someone's access, or let them back in. Stopped, they are signed out everywhere at once;
    their name, their work and an open shift stay as they are."""
    return await _set_access(db, current_user, await _workspace_user(db, user_id), active=data.active)


@router.get("/{user_id}/work", response_model=WorkOut)
async def get_user_work(user_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("users"))):
    """Where someone works, as what, and what they may do."""
    return await person.work_of(db, current_user, await _workspace_user(db, user_id))


@router.put("/{user_id}/work", response_model=WorkOut)
async def put_user_work(user_id: uuid.UUID, data: WorkIn, db: AsyncSession = Depends(get_db),
                        current_user: User = Depends(require_perm("users"))):
    """Save it whole. It holds from their next request on, on every device they have open."""
    user = await _workspace_user(db, user_id)
    await person.save_work(db, current_user, user, data)
    out = await person.work_of(db, current_user, user)
    await db.commit()
    return out


async def _set_access(db: AsyncSession, by: User, user: User, *, active: bool) -> User:
    from app.core.exceptions import BusinessError

    if user.id == by.id:
        raise BusinessError("ده حسابك إنت، ومينفعش توقف دخولك بنفسك")
    if user.is_active == active:
        return user
    if active:
        from app.platform.billing.services.plan_gating import check_user_creation_limit

        await check_user_creation_limit(db, user.tenant_id)
        await rights.let_back_in(db, by, user)
    else:
        await rights.stop(db, by, user)
    await audit_log(db, "user", "let_back_in" if active else "stop", by.id, by.full_name, user.id, {"name": user.full_name},
                    f"{'رجوع' if active else 'إيقاف'} دخول {user.full_name}")
    await db.commit()
    await db.refresh(user)
    return user


async def _workspace_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    """A user of the bound workspace (RLS), else a 404: `user_warehouses` has no workspace column of
    its own, so the user's workspace is what keeps another workspace's rows out of reach."""
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise NotFoundError("المستخدم غير موجود")
    return user


async def _workspace_warehouses(db: AsyncSession, ids: list[uuid.UUID]) -> None:
    wanted = set(ids)
    found = set((await db.execute(text("SELECT id FROM warehouses WHERE id = ANY(:ids)"),
                                  {"ids": list(wanted)})).scalars().all()) if wanted else set()
    if wanted - found:
        raise NotFoundError("الفرع غير موجود")


@router.put("/{user_id}/warehouses", status_code=200)
async def set_user_warehouses(user_id: uuid.UUID, data: SetUserWarehouses, db: AsyncSession = Depends(get_db),
                              current_user: User = Depends(require_perm("users"))):
    """Set which branches a user works in: the user and every branch must be this workspace's (404)."""
    user = await _workspace_user(db, user_id)
    await rights.may_change(db, current_user, user)
    await _workspace_warehouses(db, data.warehouse_ids)
    before = (await db.execute(select(user_warehouses.c.warehouse_id).where(user_warehouses.c.user_id == user_id))).scalars().all()
    await branches_service.set_branches(db, user_id, data.warehouse_ids)
    await audit_log(db, "user", "set_branches", current_user.id, current_user.full_name, user_id,
                    await with_names(db, changed({"warehouse_ids": sorted(map(str, before))},
                                                 {"warehouse_ids": sorted(map(str, data.warehouse_ids))}), {"warehouse_ids": "warehouses"}),
                    f"تحديد فروع {user.full_name}")
    await db.commit()
    return {"ok": True}


@router.get("/{user_id}/warehouses")
async def get_user_warehouses(user_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(require_perm("users"))):
    """Get warehouse IDs assigned to a user."""
    await _workspace_user(db, user_id)
    result = await db.execute(
        select(user_warehouses.c.warehouse_id).where(user_warehouses.c.user_id == user_id)
    )
    return [str(r[0]) for r in result.fetchall()]
