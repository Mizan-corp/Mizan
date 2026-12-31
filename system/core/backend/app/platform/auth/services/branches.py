"""Which branches a user works in (`user_warehouses`). A shop with one branch never has to choose:
its people work there. With more, whoever manages users chooses. Callers commit."""
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import bound_tenant_id

# Work done in a branch: whoever holds one of these, without «كل الفروع», can do nothing until a branch
# is set (verify_warehouse_access).
BRANCH_PERMISSIONS = ("pos", "shifts", "shifts:own", "sales", "inventory", "operations")

_WITHOUT_BRANCH = """NOT EXISTS (SELECT 1 FROM user_warehouses uw JOIN warehouses w ON w.id = uw.warehouse_id
                                 WHERE uw.user_id = u.id AND w.tenant_id = u.tenant_id AND w.is_active)"""


async def assign_only_branch(db: AsyncSession, user_id: uuid.UUID | None = None) -> None:
    """While the workspace has exactly one active branch, give it to its active users who have none
    (or to `user_id` alone)."""
    await db.execute(text(f"""
        INSERT INTO user_warehouses (user_id, warehouse_id)
        SELECT u.id, b.id FROM users u
          JOIN (SELECT (array_agg(id))[1] AS id FROM warehouses WHERE tenant_id = :t AND is_active
                HAVING count(*) = 1) b ON TRUE
         WHERE u.tenant_id = :t AND u.is_active AND (CAST(:u AS uuid) IS NULL OR u.id = :u)
           AND {_WITHOUT_BRANCH}
        ON CONFLICT DO NOTHING"""), {"t": bound_tenant_id(), "u": user_id})


async def set_branches(db: AsyncSession, user_id: uuid.UUID, warehouse_ids: list[uuid.UUID]) -> None:
    """Replace a user's branches. The caller checked that the user and the branches are the workspace's."""
    await db.execute(text("DELETE FROM user_warehouses WHERE user_id = :u"), {"u": user_id})
    for wid in dict.fromkeys(warehouse_ids):
        await db.execute(text("INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)"),
                         {"u": user_id, "w": wid})


async def opened_a_second(db: AsyncSession, by) -> None:
    """The shop has just gone from one branch to two. Whoever managed the whole shop until now still does, as when the mark came
    (migrations/20261231_01_every_branch.sql); each is said in the audit trail. Who is added from here on starts on their own branches."""
    from app.platform.audit.service import log
    from app.platform.permissions.branches import MANAGING

    if await db.scalar(text("SELECT count(*) FROM warehouses WHERE tenant_id = :t"), {"t": bound_tenant_id()}) != 2:
        return
    for user in (await db.execute(text("""
        UPDATE users u SET all_branches = true
         WHERE u.tenant_id = :t AND NOT u.all_branches AND (u.is_manager OR EXISTS (
            SELECT 1 FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
             WHERE a.user_id = u.id AND a.is_active AND jsonb_exists_any(r.grants, :managing)))
        RETURNING u.id, u.full_name"""), {"t": bound_tenant_id(), "managing": list(MANAGING)})).all():
        await log(db, "user", "give_every_branch", by.id, by.full_name, user.id, None, f"{user.full_name}: كل الفروع")


async def branches_of_users(db: AsyncSession) -> dict[uuid.UUID, dict]:
    """For the users list, by user id: `branches` (active ones), `all_branches` (the owner, and whose «كل الفروع» has something to
    widen: platform/permissions/branches.py), and `needs_branch`: one of their roles works in a branch and none is set."""
    from app.platform.permissions.branches import MANAGING, in_order

    rows = (await db.execute(text(f"""
        SELECT u.id, m.every AS all_branches,
               (u.is_active AND NOT m.every AND {_WITHOUT_BRANCH}
                AND EXISTS (SELECT 1 FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
                             WHERE a.user_id = u.id AND a.is_active AND jsonb_exists_any(r.grants, :work))) AS needs_branch,
               COALESCE((SELECT json_agg(json_build_object('id', w.id, 'name', w.name) ORDER BY {in_order()})
                           FROM user_warehouses uw JOIN warehouses w ON w.id = uw.warehouse_id
                          WHERE uw.user_id = u.id AND w.tenant_id = u.tenant_id AND w.is_active), '[]'::json) AS branches
          FROM users u CROSS JOIN LATERAL (SELECT u.owner_account_id IS NOT NULL OR (u.all_branches AND (u.is_manager OR EXISTS (
                 SELECT 1 FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
                  WHERE a.user_id = u.id AND a.is_active AND jsonb_exists_any(r.grants, :managing)))) AS every) m
         WHERE u.tenant_id = :t"""),
        {"t": bound_tenant_id(), "work": list(BRANCH_PERMISSIONS), "managing": list(MANAGING)})).mappings().all()
    return {r["id"]: {"branches": r["branches"], "all_branches": bool(r["all_branches"]),
                      "needs_branch": bool(r["needs_branch"])} for r in rows}


async def who_sets_branches(db: AsyncSession) -> list[str]:
    """Names of the people here who manage users, for a screen to say whom to ask."""
    return list((await db.execute(text("""
        SELECT u.full_name FROM users u
         WHERE u.tenant_id = :t AND u.is_active
           AND EXISTS (SELECT 1 FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
                        WHERE a.user_id = u.id AND a.is_active AND jsonb_exists(r.grants, 'users'))
         ORDER BY (u.owner_account_id IS NULL), u.full_name LIMIT 5"""), {"t": bound_tenant_id()})).scalars().all())
