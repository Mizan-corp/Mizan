"""One person's work, read and saved whole by the staff page: where they work, as what, and what they may do.
Who may change whom is platform/permissions/rights.py."""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Refusal
from app.framework.questions import ask
from app.platform.auth.schemas.user import WorkIn, WorkOut
from app.platform.auth.services.branches import set_branches
from app.platform.permissions import access, positions, rights
from app.platform.permissions.branches import in_order, one_place

CHANGED = (409, "حد تاني غيّر الموظف ده وانت فاتح الصفحة. دي حالته دلوقتي، بص عليها واحفظ تاني.",
           "Someone else changed this person while you had the page open. This is how they are now: look, and save again.")


async def _role(db: AsyncSession, user, roles: list[dict]) -> tuple[dict | None, dict | None]:
    """The role `user` works as, and the one it was made from: the same one, unless it is their own."""
    mine = await access.roles_of(db, user.id)
    working = next((r for r in mine if r["id"] == user.active_role_id), mine[0] if mine else None)
    base = access.made_from(working["code"]) if working else None
    return working, next((r for r in roles if r["code"] == base), working)


async def work_of(db: AsyncSession, by, user) -> WorkOut:
    working, role = await _role(db, user, await access.available_roles(db))
    others = [r["id"] for r in await access.roles_of(db, user.id) if r["id"] != working["id"]] if working else []
    branches = (await db.execute(text(f"""
        SELECT w.id FROM user_warehouses uw JOIN warehouses w ON w.id = uw.warehouse_id
         WHERE uw.user_id = :u AND w.tenant_id = :t AND w.is_active ORDER BY {in_order()}"""), {"u": user.id, "t": user.tenant_id})).scalars().all()
    position = await db.scalar(text("""
        SELECT position_id FROM user_positions WHERE user_id = :u AND tenant_id = :t
         ORDER BY is_primary DESC, created_at DESC LIMIT 1"""), {"u": user.id, "t": user.tenant_id})
    try:
        await rights.may_change(db, by, user)
        locked = False
    except Refusal:
        locked = True
    out = {
        "role_id": role and role["id"], "role_code": working and working["code"],
        "permissions": sorted(await access.grants_of(db, working)) if working else [], "other_role_ids": others,
        "is_manager": bool(user.is_manager), "position_id": position, "warehouse_ids": branches,
        "all_branches": bool(user.all_branches or user.owner_account_id),
    }
    seen = hashlib.sha256(json.dumps(out, default=str, sort_keys=True).encode()).hexdigest()[:16]
    return WorkOut(**out, seen=seen, locked=locked, one_place=await one_place(db), file=await ask(db, "person.file", user_id=user.id))


async def save_work(db: AsyncSession, by, user, wanted: WorkIn) -> None:
    """All of it or, by an exception, none; the caller commits."""
    from app.platform.audit.service import log
    from app.platform.community.service import workspace_permissions

    # One change to a person at a time: what was seen is what is changed.
    await db.execute(text("SELECT id FROM users WHERE id = :u FOR NO KEY UPDATE"), {"u": user.id})
    await db.refresh(user)
    await rights.may_change(db, by, user)
    now = await work_of(db, by, user)
    if wanted.seen != now.seen:
        raise Refusal(*CHANGED)

    roles = {r["id"]: r for r in await access.available_roles(db)}
    role, others = roles.get(wanted.role_id), [roles.get(r) for r in dict.fromkeys(wanted.other_role_ids) if r != wanted.role_id]
    if role is None or None in others:
        raise Refusal(404, "الدور ده مابقاش موجود", "This role is no longer there")
    permissions = set(wanted.permissions)
    known = {*access.all_permissions(), *(p["id"] for p in await workspace_permissions(db)), *now.permissions, *(role["grants"] or [])}
    if unknown := permissions - known:
        raise Refusal(400, f"صلاحيات مش معروفة: {', '.join(sorted(unknown))}", f"Unknown permissions: {', '.join(sorted(unknown))}")
    if not permissions:
        raise Refusal(422, "سيب له حاجة واحدة على الأقل يعملها، أو وقّف دخوله.", "Leave them at least one thing to do, or stop their access.")

    if (role["id"], permissions, {r["id"] for r in others}) != (now.role_id, set(now.permissions), set(now.other_role_ids)):
        await rights.give_work(db, by, user, role, permissions, others)
    await rights.set_manager(db, by, user, wanted.is_manager)
    if wanted.position_id != now.position_id:
        if wanted.position_id and not await db.scalar(text("SELECT 1 FROM org_positions WHERE id = :p AND (tenant_id = :t OR tenant_id IS NULL) AND is_active"),
                                                          {"p": wanted.position_id, "t": user.tenant_id}):
            raise Refusal(404, "المسمى الوظيفي ده مابقاش موجود", "This job title is no longer there")
        await positions.set_position(db, user, wanted.position_id)
    if wanted.all_branches is not None:
        await rights.set_every_branch(db, by, user, wanted.all_branches)
    if set(wanted.warehouse_ids) != set(now.warehouse_ids):
        rows = {r.id: r for r in await db.execute(text("""
            SELECT w.id, w.is_active, uw.user_id IS NOT NULL AS had FROM warehouses w
              LEFT JOIN user_warehouses uw ON uw.warehouse_id = w.id AND uw.user_id = :u
             WHERE w.tenant_id = :t"""), {"u": user.id, "t": user.tenant_id})}
        if set(wanted.warehouse_ids) - rows.keys():
            raise Refusal(404, "الفرع ده مابقاش موجود", "This branch is no longer there")
        await rights.may_place(db, by, wanted.warehouse_ids)
        # The stopped ones they had stay: they come back with the branch.
        await set_branches(db, user.id, [*wanted.warehouse_ids, *(i for i, r in rows.items() if r.had and not r.is_active)])
    await db.flush()
    await db.refresh(user)

    if changes := await _recorded(db, now, await work_of(db, by, user), roles):
        await log(db, "user", "change_work", by.id, by.full_name, user.id, changes, f"تغيير شغل {user.full_name} وصلاحياته")
    if user.all_branches != now.all_branches:
        await say_every_branch(db, by, user)


async def say_every_branch(db: AsyncSession, by, user) -> None:
    """A line of its own in the audit trail, not one of the things that changed in somebody's work."""
    from app.platform.audit.service import log

    await log(db, "user", "give_every_branch" if user.all_branches else "take_every_branch", by.id, by.full_name, user.id, None,
              f"{user.full_name}: {'كل الفروع' if user.all_branches else 'فروعه بس'}")


async def _recorded(db: AsyncSession, was: WorkOut, now: WorkOut, roles: dict) -> dict:
    """What the audit trail keeps, by name: a branch, a role or a job title may be gone when it is read."""
    from app.platform.audit.service import changed, with_names

    def said(w: WorkOut) -> dict:
        return {"role": roles[w.role_id]["name"] if w.role_id in roles else None, "other_roles": sorted(roles[r]["name"] for r in w.other_role_ids if r in roles),
                "manager": w.is_manager, "position": w.position_id, "branches": sorted(map(str, w.warehouse_ids))}

    had, has = set(was.permissions), set(now.permissions)
    return {**await with_names(db, changed(said(was), said(now)), {"position": "org_positions", "branches": "warehouses"}),
            **({"added": sorted(has - had)} if has - had else {}), **({"removed": sorted(had - has)} if had - has else {})}
