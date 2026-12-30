"""Who may give, change or take away access (platform/permissions/rights.py), tried through every route
that can, and a sweep of the code for one that writes it without asking."""
import ast
import json
import os
import re
import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.models.registry import load_all_models
from app.platform.auth.security import create_access_token
from main import app
from tests.test_empty_start import _new, _rows, made  # noqa: F401  (the fixture)

load_all_models()
pg = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

PASSWORD, OTHER = "Pass12345!", "Another4567!"
CLERK = ["pos", "sales", "sales:discount", "users"]  # who looks after the cashiers


class Shop:
    def __init__(self, tid, client, admin):
        self.tid, self.c, self.tokens, self.ids = tid, client, {"boss": admin}, {}

    async def ask(self, who, method, path, body=None):
        return await self.c.request(method, path, headers=self.tokens[who], json=body)

    async def ok(self, who, method, path, body=None):
        r = await self.ask(who, method, path, body)
        assert r.status_code < 300, (path, r.status_code, r.text)
        return r.json() if r.content else None

    async def hire(self, name, role="cashier", grants=None, by="boss"):
        """A user, signed in: of a standard role, or of a role of the shop's own with these permissions."""
        login = f"{name}_{uuid.uuid4().hex[:8]}"
        user = await self.ok(by, "POST", "/users", {"username": login, "full_name": name, "password": PASSWORD, "role": role})
        self.ids[name] = user["id"]
        if grants is not None:
            made_role = await self.ok(by, "POST", "/authz/access/roles", {"name": f"دور {name}", "grants": grants})
            self.ids[f"role:{name}"] = made_role["id"]
            await self.ok(by, "PUT", f"/authz/access/users/{user['id']}/roles", {"role_ids": [made_role["id"]]})
        self.tokens[name] = {"Authorization": "Bearer " + create_access_token(
            {"sub": user["id"], "role": role, "username": login, "tid": str(self.tid)})}

    async def state(self):
        """Everything a refused request must leave as it was."""
        return [[tuple(r) for r in await _rows(self.tid, sql)] for sql in (
            "SELECT id, username, full_name, role, is_active, is_manager, password_hash, active_role_id, default_warehouse_id, "
            "tokens_valid_after FROM users WHERE tenant_id = :t ORDER BY id",
            "SELECT user_id, role_id, is_active FROM user_role_assignments WHERE tenant_id = :t ORDER BY user_id, role_id",
            "SELECT id, name, grants::text FROM sys_roles WHERE tenant_id = :t ORDER BY id",
            "SELECT uw.user_id, uw.warehouse_id FROM user_warehouses uw JOIN users u ON u.id = uw.user_id WHERE u.tenant_id = :t ORDER BY 1, 2",
            "SELECT user_id, position_id FROM user_positions WHERE tenant_id = :t ORDER BY 1, 2")]

    async def refused(self, who, method, path, body, status=(403,)):
        before = await self.state()
        r = await self.ask(who, method, path, body)
        assert r.status_code in status, (who, method, path, body, r.status_code, r.text)
        assert await self.state() == before, (who, method, path)
        return r.json()["detail"]


@pytest.fixture
async def shop(made):  # noqa: F811
    tid, admin = await _new(made, plan="enterprise", scale="medium")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        s = Shop(tid, c, admin)
        s.ids["boss"] = str((await _rows(tid, "SELECT id FROM users WHERE tenant_id = :t"))[0][0])
        s.wh = (await s.ok("boss", "GET", "/stock/warehouses"))[0]["id"]
        s.roles = {r["code"]: r["id"] for r in await s.ok("boss", "GET", "/authz/access/roles")}
        s.position = (await s.ok("boss", "GET", "/authz/access/positions"))[0]["id"]
        yield s


def _to_a_user(s, uid) -> dict:
    """Every route that changes a user: what it is, and a request that only changes something harmless."""
    return {
        "PUT /users/{user_id}": ("PUT", f"/users/{uid}", {"full_name": "اسم تاني"}),
        "PUT /users/{user_id} role": ("PUT", f"/users/{uid}", {"role": "cashier"}),
        "PUT /users/{user_id} manager": ("PUT", f"/users/{uid}", {"is_manager": False}),
        "POST /users/{user_id}/reset-password": ("POST", f"/users/{uid}/reset-password", {"new_password": OTHER}),
        "DELETE /users/{user_id}": ("DELETE", f"/users/{uid}", None),
        "PUT /users/{user_id}/warehouses": ("PUT", f"/users/{uid}/warehouses", {"warehouse_ids": []}),
        "PUT /users/{user_id}/work": ("PUT", f"/users/{uid}/work", {
            "seen": "", "role_id": s.roles["cashier"] or None, "permissions": ["pos"], "other_role_ids": [], "is_manager": False, "position_id": None, "warehouse_ids": []}),
        "PUT /permissions/{user_id}": ("PUT", f"/permissions/{uid}", {"permissions": ["pos"], "is_manager": False}),
        "PUT /authz/access/users/{user_id}/roles": ("PUT", f"/authz/access/users/{uid}/roles", {"role_ids": [s.roles["cashier"]]}),
        "PUT /authz/access/users/{user_id}/position": ("PUT", f"/authz/access/users/{uid}/position", {"position_id": s.position}),
        "PUT /users/{user_id}/access": ("PUT", f"/users/{uid}/access", {"active": False}),
    }


# ── The routes ───────────────────────────────────────────────────────────────────────────────

@pg
async def test_nobody_gives_what_they_dont_hold(shop):
    await shop.hire("clerk", grants=CLERK)
    await shop.hire("cashier")
    new = {"username": f"x_{uuid.uuid4().hex[:8]}", "full_name": "جديد", "password": PASSWORD}
    for role in ("admin", "manager", "accountant"):
        await shop.refused("clerk", "POST", "/users", {**new, "role": role})
    await shop.refused("clerk", "POST", "/authz/access/roles", {"name": "دور", "grants": ["pos", "admin"]})
    await shop.refused("clerk", "PUT", f"/authz/access/roles/{shop.ids['role:clerk']}", {"grants": [*CLERK, "finance"]})
    for who in ("clerk", "cashier"):  # themselves, and somebody else
        uid = shop.ids[who]
        for role in ("admin", "manager"):
            await shop.refused("clerk", "PUT", f"/users/{uid}", {"role": role})
            await shop.refused("clerk", "PUT", f"/authz/access/users/{uid}/roles", {"role_ids": [shop.roles[role]]})
            await shop.refused("clerk", "PUT", f"/authz/access/users/{uid}/roles",
                               {"role_ids": [shop.ids["role:clerk"], shop.roles[role]], "active_role_id": shop.ids["role:clerk"]})
        await shop.refused("clerk", "PUT", f"/users/{uid}", {"is_manager": True})
        await shop.refused("clerk", "PUT", f"/users/{uid}", {"full_name": "اسم", "is_manager": True, "role": "admin"})
        await shop.refused("clerk", "PUT", f"/permissions/{uid}", {"permissions": ["pos", "finance"], "is_manager": False})
        await shop.refused("clerk", "PUT", f"/permissions/{uid}", {"permissions": ["pos"], "is_manager": True})


@pg
@pytest.mark.parametrize("above", ["admin", "accountant", "two roles", "marked as manager"])
async def test_nobody_changes_someone_with_more_rights(shop, above):
    await shop.hire("clerk", grants=CLERK)
    await shop.hire("target", "cashier" if above in ("two roles", "marked as manager") else above)
    uid = shop.ids["target"]
    if above == "two roles":  # an admin who works as a cashier now is still an admin
        await shop.ok("boss", "PUT", f"/authz/access/users/{uid}/roles",
                      {"role_ids": [shop.roles["cashier"], shop.roles["admin"]], "active_role_id": shop.roles["cashier"]})
    if above == "marked as manager":
        await shop.ok("boss", "PUT", f"/users/{uid}", {"is_manager": True})
    for method, path, body in _to_a_user(shop, uid).values():
        assert "أكتر من صلاحياتك" in await shop.refused("clerk", method, path, body)
    if above == "accountant":
        await shop.hire("books", grants=["finance", "users"])
        for method, path, body in (("PUT", f"/authz/access/roles/{shop.ids['role:books']}", {"grants": ["users"]}),
                                   ("DELETE", f"/authz/access/roles/{shop.ids['role:books']}", None)):
            await shop.refused("clerk", method, path, body)


@pg
async def test_nobody_but_the_owner_changes_the_owner(shop):
    account = uuid.uuid4()
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await db.execute(text("INSERT INTO owner_accounts (id, login, full_name, password_hash) VALUES (:i, :l, 'المالك', 'x')"),
                         {"i": account, "l": f"o_{account.hex[:8]}"})
        await db.execute(text("UPDATE users SET owner_account_id = :o WHERE id = :u"), {"o": account, "u": uuid.UUID(shop.ids["boss"])})
        await db.commit()
    try:
        await shop.hire("second", "admin")
        for name, (method, path, body) in _to_a_user(shop, shop.ids["boss"]).items():
            await shop.refused("second", method, path, body, (409,) if "password" in name else (403,))
        # His own name and branches are his to change; what makes him an admin isn't, though there is another one.
        me = shop.ids["boss"]
        await shop.ok("boss", "PUT", f"/users/{me}", {"full_name": "صاحب المحل"})
        await shop.ok("boss", "PUT", f"/users/{me}/warehouses", {"warehouse_ids": [shop.wh]})
        await shop.ok("boss", "PUT", f"/authz/access/users/{me}/roles", {"role_ids": [shop.roles["admin"], shop.roles["cashier"]]})
        for name in ("PUT /users/{user_id} role", "PUT /permissions/{user_id}", "PUT /authz/access/users/{user_id}/roles"):
            assert "بيفضل مدير عام" in await shop.refused("boss", *_to_a_user(shop, me)[name], (409,))
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("UPDATE users SET owner_account_id = NULL WHERE owner_account_id = :o"), {"o": account})
            await db.execute(text("DELETE FROM owner_accounts WHERE id = :o"), {"o": account})
            await db.commit()


@pg
async def test_the_last_admin_stays(shop):
    me = _to_a_user(shop, shop.ids["boss"])
    losing = [me[n] for n in ("PUT /users/{user_id} role", "PUT /permissions/{user_id}", "PUT /authz/access/users/{user_id}/roles")]
    for request in losing:
        assert "آخر مدير عام" in await shop.refused("boss", *request, (409,))
    # An admin through a role of the shop's own: neither that role nor its holder can stop being one.
    everything = sorted((await shop.ok("boss", "GET", f"/permissions/{shop.ids['boss']}"))["permissions"])
    await shop.hire("deputy", grants=everything)
    await shop.ok("boss", "PUT", f"/authz/access/users/{shop.ids['boss']}/roles", {"role_ids": [shop.roles["cashier"]]})  # there is another now
    role = f"/authz/access/roles/{shop.ids['role:deputy']}"
    assert "آخر مدير عام" in await shop.refused("deputy", "PUT", role, {"grants": [p for p in everything if p != "admin"]}, (409,))
    await shop.ok("deputy", "PUT", role, {"name": "نائب"})
    # One who can't sign in any more isn't an admin to count on.
    await shop.hire("spare", "admin", by="deputy")
    await shop.ok("deputy", "DELETE", f"/users/{shop.ids['spare']}")
    assert "آخر مدير عام" in await shop.refused("deputy", *_to_a_user(shop, shop.ids["deputy"])["PUT /authz/access/users/{user_id}/roles"], (409,))


@pg
async def test_everyday_work_goes_on(shop):
    """An admin does all of it, to an admin too; who looks after the cashiers does it to them."""
    await shop.hire("clerk", grants=CLERK)
    await shop.hire("second", "admin")
    await shop.hire("cashier")
    await shop.ok("boss", "PUT", f"/permissions/{shop.ids['cashier']}", {"permissions": ["pos", "sales"], "is_manager": False})
    for who, target in (("clerk", "cashier"), ("boss", "second"), ("boss", "clerk")):
        for name, request in _to_a_user(shop, shop.ids[target]).items():
            if name.endswith(" role") and who == "clerk":
                continue  # the standard cashier holds more than this clerk does
            if name.endswith("/roles") and who == "clerk":
                request = (*request[:2], {"role_ids": [shop.ids["role:clerk"]]})
            if name.endswith("/work"):  # over what they have now, which goes back whole
                now = await shop.ok(who, "GET", request[1])
                request = (*request[:2], {k: v for k, v in now.items() if k not in ("locked", "role_code")})
            if not name.startswith("DELETE"):
                assert "password_hash" not in (await shop.ok(who, *request) or {})
        await shop.ok(who, "DELETE", f"/users/{shop.ids[target]}")


def test_an_on_site_licence_is_an_admins_by_permission_not_by_name():
    from types import SimpleNamespace as User

    from fastapi import HTTPException

    from app.onprem.server import _require_admin

    assert _require_admin(User(role="cashier", effective_permissions=frozenset({"admin"})))
    with pytest.raises(HTTPException):
        _require_admin(User(role="admin", effective_permissions=frozenset({"pos"})))


# ── The sweep ────────────────────────────────────────────────────────────────────────────────

REPO = Path(__file__).resolve().parents[4]
CODE = ("system/core/backend/app", "system/erp/backend", "owner/backend", "admin/backend", "website/backend")
SQL = re.compile(r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+(?:sys_roles|user_role_assignments|user_permission_overrides|user_positions"
                 r"|user_warehouses|users)\b", re.I)
WRITERS = {"set_access", "assign_roles", "set_branches", "set_position", "User"}
USERS = {"user", "target", "member", "employee", "admin", "account", "u"}  # what a user's row is called here
NO_ONE_SIGNED_IN = "makes a workspace, or brings its users to a new version"
THEIR_OWN = "someone's own login: their password, or which of their roles they act as"
MIZAN = "Mizan's team, on an owner's account and the logins it opens; not reachable from a workspace"
# Writes that need no asking, each with why. A new one is almost certainly a call to rights.py instead.
EXEMPT = {
    "app/db/bootstrap.py bootstrap": NO_ONE_SIGNED_IN,
    "app/onprem/setup.py create_workspace": NO_ONE_SIGNED_IN,
    "app/platform/tenancy/service.py create_workspace": NO_ONE_SIGNED_IN,
    "app/platform/permissions/migrate.py migrate_users": NO_ONE_SIGNED_IN,
    "app/platform/site/bench/__init__.py _workspace": NO_ONE_SIGNED_IN,
    "app/platform/permissions/access.py ensure_standard_roles": "the platform's own roles, from the code",
    "app/platform/permissions/access.py assign_roles": "the write itself: rights.give_roles asks first",
    "app/platform/permissions/access.py set_access": "the write itself: rights.give_access asks first",
    "app/platform/permissions/access.py own_role": "the write itself: rights.give_access and give_work ask first",
    "app/platform/permissions/positions.py set_position": "the write itself; a title grants nothing",
    "app/platform/auth/services/branches.py set_branches": "the write itself: its callers ask first",
    "app/platform/auth/services/branches.py assign_only_branch": "a shop's only branch, to those with none",
    "app/platform/auth/services/branches.py opened_a_second": "who managed the whole shop still does, the day it has a second branch",
    "app/platform/permissions/access.py switch_role": THEIR_OWN,
    "app/platform/auth/routes/users.py update_my_settings": THEIR_OWN,
    "app/platform/auth/services/auth.py change_password": THEIR_OWN,
    "app/platform/developers/service.py change_password": THEIR_OWN,
    "app/platform/auth/services/owner_mail.py set_owner_password": THEIR_OWN,
    "app/platform/auth/services/platform_staff.py temporary_password": MIZAN,
    "app/platform/auth/services/platform_staff.py own_password": MIZAN,
    "admin/backend/admin_api/routers/owners.py set_active": MIZAN,
    "admin/backend/admin_api/routers/owners.py move_workspace": MIZAN,
    "admin/backend/admin_api/routers/owners.py merge": MIZAN,
    "admin/backend/admin_api/routers/owners.py delete_owner": MIZAN,
}


def _name(node) -> str:
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def _writes(function) -> set[str]:
    """What of anyone's access or login a function writes."""
    out = set()
    for n in ast.walk(function):
        if isinstance(n, ast.Call):
            called, first = _name(n.func), _name(n.args[0]) if n.args else ""
            if called in WRITERS or (called.endswith(("update", "delete", "insert")) and first == "User") or (called == "setattr" and first in USERS):
                out.add(f"{called}({first})")
        if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            for a in (a for t in getattr(n, "targets", None) or [n.target] for a in ast.walk(t)):
                if isinstance(a, ast.Attribute) and isinstance(a.ctx, ast.Store) and (
                        a.attr in ("is_manager", "password_hash", "active_role_id")
                        or (a.attr in ("role", "is_active", "permissions", "username") and _name(a.value) in USERS)):
                    out.add(f".{a.attr}")
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and (found := SQL.search(n.value)):
            out.add(found.group(0))
    return out


def _unasked(source: str) -> dict[str, set[str]]:
    """The functions that write someone's access without rights.py, itself or through a helper beside it."""
    functions = [n for n in ast.walk(ast.parse(source)) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    asks = {f.name for f in functions if any(isinstance(n, ast.Attribute) and _name(n.value) == "rights" for n in ast.walk(f))}
    return {f.name: w for f in functions if f.name not in asks and (w := _writes(f))
            and not any(isinstance(n, ast.Call) and _name(n.func) in asks for n in ast.walk(f))}


def test_nothing_writes_access_without_asking():
    found = {}
    for root in CODE:
        for path in sorted((REPO / root).rglob("*.py")):
            where = path.relative_to(REPO).as_posix().removeprefix("system/core/backend/")
            if "/tests/" in where or where in ("app/db/migrations.py", "app/platform/permissions/rights.py"):
                continue
            found.update({f"{where} {name}": sorted(w) for name, w in _unasked(path.read_text(encoding="utf8")).items()})
    assert "app/platform/permissions/access.py set_access" in found  # the sweep still sees
    new = {k: v for k, v in found.items() if k not in EXEMPT}
    assert not new, f"ask platform/permissions/rights.py before writing a user's access or login: {json.dumps(new, ensure_ascii=False, indent=1)}"
    assert not EXEMPT.keys() - found.keys(), f"no longer there: {EXEMPT.keys() - found.keys()}"


@pytest.mark.parametrize("body", [
    "await set_access(db, target, 'admin')", "await access.assign_roles(db, target, ids)", "user.is_manager = True",
    "target.role, x = 'admin', 1", "user.password_hash = hash_password(p)", "setattr(user, k, v)", "db.add(User(role='admin'))",
    "await db.execute(update(User).values(role='admin'))", "await db.execute(text(f\"UPDATE users SET {k} = 1\"))",
    "await db.execute(text('INSERT INTO user_role_assignments (role_id) VALUES (:r)'))",
])
def test_the_sweep_sees_each_way_of_writing_it(body):
    assert _unasked(f"async def route(db, user, target):\n    {body}\n")
    assert not _unasked(f"async def route(db, user, target):\n    await rights.may_change(db, user, target)\n    {body}\n")


def test_every_route_that_changes_a_user_is_tried():
    """A new one is added to `_to_a_user`, so the refusals above are tried on it too."""
    tried = {" ".join(k.split()[:2]) for k in _to_a_user(type("S", (), {"roles": {"cashier": ""}, "position": ""}), "x")}
    there = {f"{m} {r.path}" for r in app.routes for m in getattr(r, "methods", None) or () if m not in ("GET", "HEAD", "OPTIONS")
             and re.search(r"/(users|permissions)/\{user_id\}", r.path)}
    assert there == tried
