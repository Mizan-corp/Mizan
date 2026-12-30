"""A person's page saves their whole work in one go: branches, role, permissions, job title, the manager mark and
the roles they can switch to (platform/auth/services/person.py). Who may change whom: test_user_rights.py."""
import json
import uuid

from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.platform.auth.routes import auth
from app.platform.auth.security import create_access_token
from main import app
from tests.test_empty_start import _new
from tests.test_user_rights import CLERK, made, pg, shop  # noqa: F401  (the fixtures)

pytestmark = pg


async def _work(s, name, by="boss") -> dict:
    return await s.ok(by, "GET", f"/users/{s.ids[name]}/work")


def _body(work: dict, **changes) -> dict:
    return {k: v for k, v in {**work, **changes}.items() if k not in ("locked", "role_code")}


async def _save(s, name, by="boss", **changes) -> dict:
    return await s.ok(by, "PUT", f"/users/{s.ids[name]}/work", _body(await _work(s, name, by), **changes))


async def _sql(sql: str, **params):
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        rows = await db.execute(text(sql), params)
        out = rows.all() if rows.returns_rows else None
        await db.commit()
        return out


async def test_it_is_all_saved_at_once_and_holds_at_once(shop):  # noqa: F811
    await shop.hire("mona")
    grants = {r["code"]: r["grants"] for r in await shop.ok("boss", "GET", "/authz/access/roles")}
    before = await _work(shop, "mona")
    assert (before["role_id"], before["role_code"], before["permissions"]) == (shop.roles["cashier"], "cashier", grants["cashier"])
    assert (await shop.ask("mona", "GET", "/archive")).status_code == 403

    wanted = [p for p in grants["manager"] if p != "sales:cancel"]
    after = await _save(shop, "mona", role_id=shop.roles["manager"], permissions=wanted, is_manager=True, position_id=shop.position, warehouse_ids=[])
    assert after == await _work(shop, "mona")
    assert after["permissions"] == wanted and after["role_id"] == shop.roles["manager"]  # a supervisor, less one thing
    assert after["role_code"] == f"manager-{shop.ids['mona'][:8]}" and after["is_manager"] and after["position_id"] == shop.position
    assert after["warehouse_ids"] == [] and before["warehouse_ids"] == [shop.wh]
    # The device she has open does it from its next request on.
    assert (await shop.ask("mona", "GET", "/archive")).status_code == 200

    # Back to the role as it is: the role itself again, not one of her own that happens to hold the same.
    assert (await _save(shop, "mona", permissions=grants["manager"]))["role_code"] == "manager"
    log = await _sql("SELECT details FROM audit_log WHERE entity_id = :u AND action_type = 'change_work' ORDER BY created_at", u=uuid.UUID(shop.ids["mona"]))
    first = log[0][0] if isinstance(log[0][0], dict) else json.loads(log[0][0])
    assert len(log) == 2 and first["manager"] == {"from": False, "to": True}
    # By name, and only what differs: a role or a branch may be gone when the trail is read.
    assert first["role"] == {"from": "كاشير", "to": "مشرف"} and first["branches"]["to"] == [] and first["branches"]["from"][0] != shop.wh
    assert set(first["added"]) == set(wanted) - set(grants["cashier"]) and "sales:cancel" not in first["added"]


async def test_the_other_roles_stay_when_what_one_may_do_changes(shop):  # noqa: F811
    await shop.hire("mona")
    both = await _save(shop, "mona", other_role_ids=[shop.roles["storekeeper"]])
    assert both["other_role_ids"] == [shop.roles["storekeeper"]] and both["role_id"] == shop.roles["cashier"]
    less = await _save(shop, "mona", permissions=[p for p in both["permissions"] if p != "quotations"])
    assert less["other_role_ids"] == [shop.roles["storekeeper"]] and "quotations" not in less["permissions"]
    gone = await _save(shop, "mona", other_role_ids=[])
    assert gone["other_role_ids"] == [] and gone["permissions"] == less["permissions"]


async def test_what_is_held_and_not_on_the_page_is_never_dropped(shop):  # noqa: F811
    # From a module that is off, and from one that no longer exists: an unrelated change keeps both.
    await shop.hire("mona", grants=["pos", "restaurant:serve"])
    modules = {p["id"]: p["installed"] for p in await shop.ok("boss", "GET", "/authz/access/permissions")}
    assert modules["restaurant:serve"] is False
    await _sql("UPDATE sys_roles SET grants = grants || '[\"gone:thing\"]' WHERE id = :r", r=uuid.UUID(shop.ids["role:mona"]))
    held = ["gone:thing", "pos", "restaurant:serve"]
    assert (await _work(shop, "mona"))["permissions"] == held
    assert (await _save(shop, "mona", position_id=shop.position))["permissions"] == held
    assert (await _save(shop, "mona", permissions=[*held, "shifts"]))["permissions"] == sorted([*held, "shifts"])
    # What nobody declares and they don't hold can't be given.
    await shop.refused("boss", "PUT", f"/users/{shop.ids['mona']}/work", _body(await _work(shop, "mona"), permissions=["pos", "god:mode"]), (400,))

    # A branch that is stopped for now is theirs again when it comes back.
    second = (await shop.ok("boss", "POST", "/stock/warehouses", {"name": "المعادي", "warehouse_type": "showroom"}))["id"]
    await _save(shop, "mona", warehouse_ids=[shop.wh, second])
    await shop.ok("boss", "PUT", f"/stock/warehouses/{second}", {"is_active": False})
    assert (await _save(shop, "mona", warehouse_ids=[]))["warehouse_ids"] == []
    await shop.ok("boss", "PUT", f"/stock/warehouses/{second}", {"is_active": True})
    assert (await _work(shop, "mona"))["warehouse_ids"] == [second]


async def test_nothing_is_saved_over_what_wasnt_seen(shop):  # noqa: F811
    await shop.hire("mona")
    seen = await _work(shop, "mona")
    await _save(shop, "mona", role_id=shop.roles["storekeeper"], permissions=(await _work(shop, "mona"))["permissions"])
    path = f"/users/{shop.ids['mona']}/work"
    r = await shop.ask("boss", "PUT", path, _body(seen, is_manager=True))
    assert r.status_code == 409 and "Someone else changed" in r.json()["detail_en"], r.text
    await shop.refused("boss", "PUT", path, _body(await _work(shop, "mona"), permissions=[]), (422,))
    await shop.refused("boss", "PUT", path, _body(await _work(shop, "mona"), role_id=str(uuid.uuid4())), (404,))
    await shop.refused("boss", "PUT", path, _body(await _work(shop, "mona"), position_id=str(uuid.uuid4())), (404,))
    await shop.refused("boss", "PUT", path, _body(await _work(shop, "mona"), warehouse_ids=[str(uuid.uuid4())]), (404,))


async def test_another_shops_branch_or_job_title_is_refused(shop, made):  # noqa: F811
    await shop.hire("mona")
    other, title = (await _new(made))[0], uuid.uuid4()
    branch = (await _sql("SELECT id FROM warehouses WHERE tenant_id = :t", t=other))[0][0]
    await _sql("INSERT INTO org_positions (id, tenant_id, code, name, name_en, category, is_active) VALUES (:i, :t, 'theirs', 'مسمى عندهم', 'Their title', 'x', true)", i=title, t=other)
    path, now = f"/users/{shop.ids['mona']}/work", await _work(shop, "mona")
    await shop.refused("boss", "PUT", path, _body(now, warehouse_ids=[str(branch)]), (404,))
    await shop.refused("boss", "PUT", path, _body(now, position_id=str(title)), (404,))
    await shop.refused("boss", "PUT", f"/authz/access/users/{shop.ids['mona']}/position", {"position_id": str(title)}, (404,))


async def test_who_may_change_whom_holds_here_too(shop):  # noqa: F811
    await shop.hire("clerk", grants=CLERK)
    await shop.hire("mona", grants=["pos", "sales"])
    await shop.hire("books", "accountant")
    me, mona, books = (f"/users/{shop.ids[n]}/work" for n in ("clerk", "mona", "books"))
    assert [(await _work(shop, n, "clerk"))["locked"] for n in ("mona", "books", "clerk")] == [False, True, False]
    await shop.refused("clerk", "PUT", books, _body(await _work(shop, "books", "clerk")))
    for path, name in ((me, "clerk"), (mona, "mona")):
        now = await _work(shop, name, "clerk")
        for wrong in ({"permissions": [*now["permissions"], "finance"]}, {"is_manager": True}, {"other_role_ids": [shop.roles["admin"]]},
                      {"role_id": shop.roles["admin"], "permissions": ["pos"]}, {"role_id": shop.roles["accountant"], "permissions": ["finance"]}):
            await shop.refused("clerk", "PUT", path, _body(now, **wrong))
    said = (await shop.ask("clerk", "PUT", mona, _body(await _work(shop, "mona", "clerk"), permissions=["pos", "finance"]))).json()
    assert "الخزن والمصروفات" in said["detail"] and "Safes and expenses" in said["detail_en"]  # by name, not by its code
    assert (await _save(shop, "mona", "clerk", permissions=["pos", "sales", "sales:discount"]))["permissions"] == ["pos", "sales", "sales:discount"]
    # The last admin stays one.
    boss = await _work(shop, "boss")
    for wrong in ({"role_id": shop.roles["cashier"], "permissions": ["pos"]}, {"permissions": [p for p in boss["permissions"] if p != "users"]}):
        assert "آخر مدير عام" in await shop.refused("boss", "PUT", f"/users/{shop.ids['boss']}/work", _body(boss, **wrong), (409,))


async def test_changing_one_never_changes_another(shop):  # noqa: F811
    # Someone's own role could be given to others, as any role could: they keep what they had.
    await shop.hire("mona")
    await shop.hire("karim")
    hers = await _save(shop, "mona", permissions=["pos", "shifts"])
    role = next(r for r in await shop.ok("boss", "GET", "/authz/access/roles") if r["code"] == hers["role_code"])
    assert role["made_from"] == "cashier" and not role["standard"]
    await shop.ok("boss", "PUT", f"/authz/access/users/{shop.ids['karim']}/roles", {"role_ids": [role["id"]]})
    more = await _save(shop, "mona", permissions=["pos", "shifts", "customers"])
    assert more["permissions"] == ["customers", "pos", "shifts"] and more["role_id"] == shop.roles["cashier"]
    assert (await _work(shop, "karim"))["permissions"] == ["pos", "shifts"]
    # Hers from now on: the next change goes to the same one.
    assert (await _save(shop, "mona", permissions=["pos"]))["role_code"] == more["role_code"]


async def test_a_shop_is_offered_the_roles_that_have_work_in_it(shop):  # noqa: F811
    roles = {r["code"]: r for r in await shop.ok("boss", "GET", "/authz/access/roles")}
    here = {code for code, r in roles.items() if r["here"]}
    assert {"admin", "manager", "cashier", "storekeeper", "accountant"} <= here and not {"doctor", "nurse", "lab_tech", "pharmacist"} & here
    assert all(r["about"] and r["about_en"] for r in roles.values() if r["standard"])
    listed = await shop.ok("boss", "GET", "/authz/access/permissions")
    areas = list(dict.fromkeys(p["area"]["id"] for p in listed))
    assert areas[0] == "selling" and areas[-1] == "management"
    assert next(p["area"] for p in listed if p["id"] == "repairs:view") == {"id": "module:repairs", "name": "الصيانة", "name_en": "Repairs"}


async def test_a_role_someone_has_is_still_offered(shop):  # noqa: F811
    await shop.hire("doctor", "doctor")
    here = {r["code"] for r in await shop.ok("boss", "GET", "/authz/access/roles") if r["here"]}
    assert "doctor" in here and "nurse" not in here


async def test_a_login_is_not_the_first_thing_anyone_tries(shop, monkeypatch):  # noqa: F811
    # The limiter counts the whole run's password changes as one address.
    monkeypatch.setitem(app.dependency_overrides, auth.password_limiter, lambda: None)

    async def add(username, password):
        return await shop.ask("boss", "POST", "/users", {"username": username, "full_name": "منى", "password": password, "role": "cashier"})

    name = f"mona{uuid.uuid4().hex[:6]}"
    for username, password, field, why in (
        ("ab", "Pass-9182", "username", "3 حروف"), ("  ab ", "Pass-9182", "username", "3 حروف"), (name, "1234567", "password", "8 حروف"),
        (name, "12345678", "password", "سهل حد يخمّنها"), (name, "١٢٣٤٥٦٧٨", "password", "سهل حد يخمّنها"), (name, "Password123", "password", "سهل حد يخمّنها"),
        (name, "88888888", "password", "سهل حد يخمّنها"), (name, "87654321", "password", "سهل حد يخمّنها"), (name, name.upper(), "password", "نفس اسم الدخول"),
    ):
        r = await add(username, password)
        assert r.status_code == 400 and r.json()["field"] == field and why in r.json()["detail"] and r.json()["detail_en"], (username, password, r.text)
    made = await add(f" {name} ", "Nour-shop-9")
    assert made.status_code == 200 and made.json()["username"] == name, made.text

    # Neither whoever resets it nor the person themselves can go back to one.
    path = f"/users/{made.json()['id']}/reset-password"
    assert (await shop.ask("boss", "POST", path, {"new_password": "12345678"})).json()["field"] == "password"
    await shop.ok("boss", "POST", path, {"new_password": "Nour-shop-10"})
    shop.tokens["mona"] = {"Authorization": "Bearer " + create_access_token({"sub": made.json()["id"], "tid": str(shop.tid)})}
    for new, status in ((name, 400), ("qwertyuiop", 400), ("Nour-shop-11", 200)):
        r = await shop.ask("mona", "PUT", "/auth/me/password", {"current_password": "Nour-shop-10", "new_password": new})
        assert r.status_code == status, r.text
