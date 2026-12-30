"""Who may give, change or take away access: one rule for every way in.

- Nobody gives, or gives themselves, a role or a permission they don't hold.
- Only an admin makes or changes an admin, and nobody changes someone with more rights than they have:
  not their access, their password, their branches, nor whether they can sign in.
- Nobody but the owner changes the owner's login, and it stays an admin's.
- Only who reaches every branch gives «كل الفروع» or takes it away. The others give the branches they work in, and don't
  change somebody who works in a branch they don't (platform/permissions/branches.py).
- A workspace always keeps an admin who can manage users, in every branch.

A route that writes any of these calls this module, and never access.py's `set_access` or `assign_roles`
itself: those are for making a workspace, where nobody is signed in yet (tests/test_user_rights.py)."""
from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, Refusal
from app.platform.auth.sessions import sessions_end_now
from app.platform.permissions import access, branches
from app.platform.permissions.roles import FULL_ACCESS_ROLES, standard_permissions

ADMIN = "admin"
_ADMIN = {ADMIN, "users"}  # what an admin needs to let anyone else in
_OWNER_IS_ADMIN = "حساب صاحب المحل بيفضل مدير عام", "The owner's own login stays a general manager"


def _is_standard_admin(user) -> bool:
    """Holds everything, a permission that is no longer declared too."""
    role = getattr(user, "acting_role", None) or {}
    return role.get("code") == ADMIN and role.get("tenant_id") is None


def may_give(by, permissions: Iterable[str], *, role_name: str | None = None, manager: bool = False) -> None:
    """`by` may give these permissions, this role name and the manager mark."""
    access.ensure_within(by, permissions)
    if role_name in FULL_ACCESS_ROLES and ADMIN not in access.role_holds(by):
        raise Refusal(403, "المدير العام بس هو اللي يقدر يضيف مدير عام", "Only a general manager can add another one")
    if manager and not (by.is_manager or ADMIN in access.role_holds(by)):
        raise Refusal(403, "علامة المدير بيديها مدير أو المدير العام", "Only a manager or a general manager gives the manager mark")


async def _held(db: AsyncSession, user_id: uuid.UUID) -> set[str]:
    """Everything a user's roles hold, whichever of them they act as now."""
    rows = (await db.execute(text(
        "SELECT r.grants FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id WHERE a.user_id = :u AND a.is_active"),
        {"u": user_id})).scalars().all()
    return {p for grants in rows for p in grants or []}


async def _limits(db: AsyncSession, by) -> set[uuid.UUID] | None:
    """The branches `by` may put people in: None is all of them."""
    if await branches.runs_company(db, by):
        return None
    return set((await db.execute(text("SELECT warehouse_id FROM user_warehouses WHERE user_id = :u"), {"u": by.id})).scalars())


async def _works_in(db: AsyncSession, user_id: uuid.UUID) -> set[uuid.UUID]:
    return set((await db.execute(text("SELECT warehouse_id FROM user_warehouses WHERE user_id = :u"), {"u": user_id})).scalars())


def _outranks(target, held: set[str], by, there: set[uuid.UUID], limits: set[uuid.UUID] | None) -> bool:
    """`target`, whose roles hold `held` and who works in `there`, has more rights or more branches than `by`."""
    if limits is not None and (target.all_branches or not there <= limits):
        return True
    above = held - access.role_holds(by)
    return bool((above and not _is_standard_admin(by)) or (
        ADMIN not in access.role_holds(by) and (target.role in FULL_ACCESS_ROLES or (target.is_manager and not by.is_manager))))


async def person(db: AsyncSession, by, user_id: uuid.UUID):
    """The one an address names, who works where `by` does. Anybody else is like somebody who isn't there: of another shop, of
    another branch, or in every branch or none yet, who are for who reaches every branch."""
    from app.platform.auth.models.user import User

    target = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if target is None or target.id not in (await here(db, by, [target.id])):
        raise NotFoundError("المستخدم غير موجود")
    return target


async def here(db: AsyncSession, by, users: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """Of these people, the ones `by` may see on the staff page."""
    users, limits = set(users), await _limits(db, by)
    if limits is None:
        return users
    return set((await db.execute(text("""
        SELECT u.id FROM users u WHERE u.id = ANY(:ids) AND (u.id = :me OR (NOT u.all_branches AND u.owner_account_id IS NULL
           AND EXISTS (SELECT 1 FROM user_warehouses uw WHERE uw.user_id = u.id AND uw.warehouse_id = ANY(:mine))))"""),
        {"ids": list(users), "me": by.id, "mine": list(limits)})).scalars())


async def may_place(db: AsyncSession, by, places: Iterable[uuid.UUID]) -> None:
    """`by` may leave somebody working in exactly these branches."""
    limits, places = await _limits(db, by), set(places)
    if limits is None:
        return
    if places - limits:
        raise Refusal(403, "تقدر تضيفه على فروعك إنت بس. لو محتاج فرع تاني، اطلبه من المدير العام.",
                      "You can only add them to your own branches. For another one, ask the general manager.", field="branches", code="branch_not_yours")
    if not places:
        raise Refusal(422, "اختار له فرع واحد على الأقل من فروعك.", "Choose at least one of your branches for them.", field="branches", code="branch_missing")


async def set_every_branch(db: AsyncSession, by, target, every: bool) -> None:
    """Give «كل الفروع» or take it away. The caller checked `by` may change `target`, and says it in the audit log."""
    if target.owner_account_id is not None or every == bool(target.all_branches):
        return  # the owner has every branch, marked or not
    if not branches.every_branch(by):
        raise Refusal(403, "«كل الفروع» بيديها ويشيلها صاحب المحل أو مدير عام بس.", "Only the owner or a general manager gives “All branches” or takes it away.")
    held = await _held(db, target.id)
    if every and not branches.manages(held, target.is_manager):
        raise Refusal(422, "«كل الفروع» للمدير والمحاسب. اختار الفروع اللي بيشتغل فيها.",
                      "“All branches” is for managers and accountants. Choose the branches they work in.", field="branches")
    target.all_branches = every
    await db.flush()
    if not every and _ADMIN <= held:
        await keep_an_admin(db, target.tenant_id)


async def out_of_reach(db: AsyncSession, by) -> list[uuid.UUID]:
    """The accounts `by` may not change (may_change): the owner's, and those with more rights or more branches."""
    limits = await _limits(db, by)
    rows = (await db.execute(text("""
        SELECT u.id, u.role, u.is_manager, u.owner_account_id, u.all_branches, COALESCE(array_agg(g.p) FILTER (WHERE g.p IS NOT NULL), '{}') AS held,
               ARRAY(SELECT uw.warehouse_id FROM user_warehouses uw WHERE uw.user_id = u.id) AS there
          FROM users u
          LEFT JOIN user_role_assignments a ON a.user_id = u.id AND a.is_active
          LEFT JOIN sys_roles r ON r.id = a.role_id
          LEFT JOIN LATERAL jsonb_array_elements_text(CASE WHEN jsonb_typeof(r.grants) = 'array' THEN r.grants END) AS g(p) ON true
         WHERE u.tenant_id = :t GROUP BY u.id"""), {"t": by.tenant_id})).all()
    return [r.id for r in rows if r.id != by.id and (r.owner_account_id is not None or _outranks(r, set(r.held), by, set(r.there), limits))]


async def may_change(db: AsyncSession, by, target) -> set[str]:
    """`by` may change `target`'s access or login. Returns what `target` holds now."""
    held = await _held(db, target.id)
    if target.id == by.id:
        return held
    if target.owner_account_id is not None:
        raise Refusal(403, "ده حساب صاحب المحل، ومحدش غيره يقدر يغيّره", "This is the owner's own login, and only the owner changes it")
    limits = await _limits(db, by)
    if _outranks(target, held, by, set() if limits is None else await _works_in(db, target.id), limits):
        raise Refusal(403, f"صلاحيات «{target.full_name}» أكتر من صلاحياتك. اطلب التغيير من المدير العام",
                      f"{target.full_name} can do more than you can. Ask the general manager to change it")
    return held


async def keep_an_admin(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """After a change that may have taken the last one, before its commit."""
    # One such change at a time: two admins removing each other must not both succeed.
    await db.execute(text("SELECT id FROM tenants WHERE id = :t FOR NO KEY UPDATE"), {"t": tenant_id})
    if not await db.scalar(text(f"""
        SELECT 1 FROM users u JOIN user_role_assignments a ON a.user_id = u.id AND a.is_active JOIN sys_roles r ON r.id = a.role_id
         WHERE u.tenant_id = :t AND u.is_active AND jsonb_exists_all(r.grants, :needed)
           AND {branches.EVERY_BRANCH_SQL} LIMIT 1"""),
                           {"t": tenant_id, "needed": sorted(_ADMIN)}):
        raise Refusal(409, "ده آخر مدير عام في المحل. عيّن مدير عام تاني الأول", "This is the shop's last general manager. Make someone else one first")


async def _changed_access(db: AsyncSession, target, held: set[str]) -> None:
    now = await _held(db, target.id)
    if target.owner_account_id is not None and not _ADMIN <= now:
        raise Refusal(409, *_OWNER_IS_ADMIN)
    if not branches.manages(now, target.is_manager):
        target.all_branches = False  # left on a cashier, it would come alive the day they manage something again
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
        await set_manager(db, by, target, manager)
    target.role = role_name
    await access.set_access(db, target, role_name, permissions)
    await _changed_access(db, target, held)


async def give_work(db: AsyncSession, by, target, role: dict, permissions: set[str], others: list[dict]) -> None:
    """`target` works as `role` (a row of access.available_roles) with exactly `permissions`, and may switch to
    the `others`. What they hold already stays theirs without `by` holding it: a permission of a module that
    is off, or of one that is gone."""
    held = await may_change(db, by, target)
    had = {r["id"]: r for r in await access.roles_of(db, target.id)}
    working = had.get(target.active_role_id) or next(iter(had.values()), {"grants": []})
    may_give(by, permissions - set(working["grants"] or []), role_name=None if role["id"] in had else role["code"])
    for other in others:
        if other["id"] not in had:
            may_give(by, other["grants"] or [], role_name=other["code"])
    beside = [r["id"] for r in others]
    as_is = permissions == await access.grants_of(db, role)
    now = role["id"] if as_is else await access.own_role(db, target, role, permissions, besides=beside)
    await access.assign_roles(db, target, [now, *(r for r in beside if r != now)], now)
    if role["standard"]:
        target.role = role["code"]
    await _changed_access(db, target, held)


async def set_manager(db: AsyncSession, by, target, manager: bool) -> None:
    if manager != bool(target.is_manager):
        may_give(by, (), manager=True)  # taking it away needs it too
        target.is_manager = manager
        if not branches.manages(await _held(db, target.id), manager):
            target.all_branches = False


async def role_changed(db: AsyncSession, role: dict, before: list[str]) -> None:
    """After writing the workspace's `role`, whose permissions were `before`, and before the commit."""
    if branches.manages(before) and not branches.manages(role["grants"] or []):  # as in _changed_access, for each who holds it
        await db.execute(text("""
            UPDATE users u SET all_branches = false
             WHERE u.tenant_id = :t AND u.all_branches AND NOT u.is_manager AND u.owner_account_id IS NULL
               AND EXISTS (SELECT 1 FROM user_role_assignments a WHERE a.user_id = u.id AND a.is_active AND a.role_id = :r)
               AND NOT EXISTS (SELECT 1 FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
                                WHERE a.user_id = u.id AND a.is_active AND jsonb_exists_any(r.grants, :managing))"""),
                         {"t": role["tenant_id"], "r": role["id"], "managing": list(branches.MANAGING)})
    if not _ADMIN <= set(before) or _ADMIN <= set(role["grants"] or []):
        return
    await keep_an_admin(db, role["tenant_id"])
    owner = await db.scalar(text("SELECT u.id FROM users u JOIN user_role_assignments a ON a.user_id = u.id AND a.is_active "
                                 "WHERE a.role_id = :r AND u.tenant_id = :t AND a.tenant_id = :t AND u.owner_account_id IS NOT NULL"),
                            {"r": role["id"], "t": role["tenant_id"]})
    if owner and not _ADMIN <= await _held(db, owner):
        raise Refusal(409, *_OWNER_IS_ADMIN)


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
