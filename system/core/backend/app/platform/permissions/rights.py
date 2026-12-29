"""Who may give, change or take away access: one rule for every way in.

- Nobody gives, or gives themselves, a role or a permission they don't hold.
- Only an admin makes or changes an admin, and nobody changes someone with more rights than they have:
  not their access, their password, their branches, nor whether they can sign in.
- Nobody but the owner changes the owner's login, and it stays an admin's.
- A workspace always keeps an admin who can manage users.

A route that writes any of these calls this module, and never access.py's `set_access` or `assign_roles`
itself: those are for making a workspace, where nobody is signed in yet (tests/test_user_rights.py)."""
from __future__ import annotations

import uuid
from collections.abc import Iterable

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.auth.sessions import sessions_end_now
from app.platform.permissions import access
from app.platform.permissions.roles import FULL_ACCESS_ROLES, standard_permissions

ADMIN = "admin"
_ADMIN = {ADMIN, "users"}  # what an admin needs to let anyone else in
_OWNER_IS_ADMIN = "حساب صاحب المحل بيفضل مدير عام"


def _is_standard_admin(user) -> bool:
    """Holds everything, a permission that is no longer declared too."""
    role = getattr(user, "acting_role", None) or {}
    return role.get("code") == ADMIN and role.get("tenant_id") is None


def may_give(by, permissions: Iterable[str], *, role_name: str | None = None, manager: bool = False) -> None:
    """`by` may give these permissions, this role name and the manager mark."""
    access.ensure_within(by, permissions)
    if role_name in FULL_ACCESS_ROLES and not access.can(by, ADMIN):
        raise HTTPException(403, "المدير العام بس هو اللي يقدر يضيف مدير عام")
    if manager and not (by.is_manager or access.can(by, ADMIN)):
        raise HTTPException(403, "تعيين المدير يحتاج إلى مدير أو مسؤول النظام")


async def _held(db: AsyncSession, user_id: uuid.UUID) -> set[str]:
    """Everything a user's roles hold, whichever of them they act as now."""
    rows = (await db.execute(text(
        "SELECT r.grants FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id WHERE a.user_id = :u AND a.is_active"),
        {"u": user_id})).scalars().all()
    return {p for grants in rows for p in grants or []}


def _outranks(target, held: set[str], by) -> bool:
    """`target`, whose roles hold `held`, has more rights than `by`."""
    above = held - set(getattr(by, "effective_permissions", ()))
    return bool((above and not _is_standard_admin(by)) or (
        not access.can(by, ADMIN) and (target.role in FULL_ACCESS_ROLES or (target.is_manager and not by.is_manager))))


async def out_of_reach(db: AsyncSession, by) -> list[uuid.UUID]:
    """The accounts `by` may not change (may_change): the owner's, and those with more rights."""
    rows = (await db.execute(text("""
        SELECT u.id, u.role, u.is_manager, u.owner_account_id, COALESCE(array_agg(g.p) FILTER (WHERE g.p IS NOT NULL), '{}') AS held
          FROM users u
          LEFT JOIN user_role_assignments a ON a.user_id = u.id AND a.is_active
          LEFT JOIN sys_roles r ON r.id = a.role_id
          LEFT JOIN LATERAL jsonb_array_elements_text(CASE WHEN jsonb_typeof(r.grants) = 'array' THEN r.grants END) AS g(p) ON true
         WHERE u.tenant_id = :t GROUP BY u.id"""), {"t": by.tenant_id})).all()
    return [r.id for r in rows if r.id != by.id and (r.owner_account_id is not None or _outranks(r, set(r.held), by))]


async def may_change(db: AsyncSession, by, target) -> set[str]:
    """`by` may change `target`'s access or login. Returns what `target` holds now."""
    held = await _held(db, target.id)
    if target.id == by.id:
        return held
    if target.owner_account_id is not None:
        raise HTTPException(403, "ده حساب صاحب المحل، ومحدش غيره يقدر يغيّره")
    if _outranks(target, held, by):
        raise HTTPException(403, f"صلاحيات «{target.full_name}» أكتر من صلاحياتك. اطلب التغيير من المدير العام")
    return held


async def keep_an_admin(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """After a change that may have taken the last one, before its commit."""
    # One such change at a time: two admins removing each other must not both succeed.
    await db.execute(text("SELECT id FROM tenants WHERE id = :t FOR NO KEY UPDATE"), {"t": tenant_id})
    if not await db.scalar(text("""
        SELECT 1 FROM users u JOIN user_role_assignments a ON a.user_id = u.id AND a.is_active JOIN sys_roles r ON r.id = a.role_id
         WHERE u.tenant_id = :t AND u.is_active AND jsonb_exists_all(r.grants, :needed) LIMIT 1"""),
                           {"t": tenant_id, "needed": sorted(_ADMIN)}):
        raise HTTPException(409, "ده آخر مدير عام في المحل. عيّن مدير عام تاني الأول")


async def _changed_access(db: AsyncSession, target, held: set[str]) -> None:
    now = await _held(db, target.id)
    if target.owner_account_id is not None and not _ADMIN <= now:
        raise HTTPException(409, _OWNER_IS_ADMIN)
    if _ADMIN <= held and not _ADMIN <= now:
        await keep_an_admin(db, target.tenant_id)


async def give_roles(db: AsyncSession, by, target, roles: list[dict], active_role_id: uuid.UUID | None = None) -> None:
    """Replace `target`'s roles with these (rows of access.available_roles)."""
    held = await may_change(db, by, target)
    for role in roles:
        may_give(by, role["grants"] or [], role_name=role["code"])
    await access.assign_roles(db, target, [r["id"] for r in roles], active_role_id)
    await _changed_access(db, target, held)


async def give_access(db: AsyncSession, by, target, role_name: str, permissions: list[str] | None = None,
                      manager: bool | None = None) -> None:
    """One role for `target`: the standard one of that name, or one of exactly `permissions`; and the
    manager mark, when given."""
    held = await may_change(db, by, target)
    may_give(by, standard_permissions(role_name) if permissions is None else permissions, role_name=role_name)
    if manager is not None:
        set_manager(by, target, manager)
    target.role = role_name
    await access.set_access(db, target, role_name, permissions)
    await _changed_access(db, target, held)


def set_manager(by, target, manager: bool) -> None:
    if manager != bool(target.is_manager):
        may_give(by, (), manager=True)  # taking it away needs it too
        target.is_manager = manager


async def role_changed(db: AsyncSession, role: dict, before: list[str]) -> None:
    """After writing the workspace's `role`, whose permissions were `before`, and before the commit."""
    if not _ADMIN <= set(before) or _ADMIN <= set(role["grants"] or []):
        return
    await keep_an_admin(db, role["tenant_id"])
    owner = await db.scalar(text("SELECT u.id FROM users u JOIN user_role_assignments a ON a.user_id = u.id AND a.is_active "
                                 "WHERE a.role_id = :r AND u.tenant_id = :t AND a.tenant_id = :t AND u.owner_account_id IS NOT NULL"),
                            {"r": role["id"], "t": role["tenant_id"]})
    if owner and not _ADMIN <= await _held(db, owner):
        raise HTTPException(409, _OWNER_IS_ADMIN)


async def stop(db: AsyncSession, by, target) -> None:
    """`target` can't sign in any more, and is signed out everywhere: a session from before stays ended
    when they are let back in."""
    held = await may_change(db, by, target)
    target.is_active, target.tokens_valid_after = False, sessions_end_now()
    await db.flush()
    if _ADMIN <= held:
        await keep_an_admin(db, target.tenant_id)


async def let_back_in(db: AsyncSession, by, target) -> None:
    """`target` can sign in again, with the access they had."""
    await may_change(db, by, target)
    target.is_active = True
