"""«كل الفروع»: a manager manages the branches they work in, and a general manager every one of them (platform/permissions/branches.py).

Each address is tried as a manager of another branch in test_branch_limits.py. Here is the mark itself: who gives it, what it opens,
who keeps it on the day it comes, and what a manager limited to branches may do to people and to money."""
import ast
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.platform.auth.security import create_access_token
from app.platform.permissions.branches import COMPANY, MANAGING
from app.platform.tenancy.clock import today
from tests.test_empty_start import _rows
from tests.test_user_rights import PASSWORD, made, pg, shop  # noqa: F401  (the fixtures)

pytestmark = pg

CORE = Path(__file__).resolve().parents[4] / "system" / "core" / "backend" / "app"
ONLY_GENERAL = "«كل الفروع» بيديها ويشيلها صاحب المحل أو مدير عام بس."


async def _sql(sql: str, **params):
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        rows = await db.execute(text(sql), params)
        out = rows.all() if rows.returns_rows else None
        await db.commit()
        return out


async def _branch(s, name: str) -> str:
    return (await s.ok("boss", "POST", "/stock/warehouses", {"name": name, "warehouse_type": "showroom"}))["id"]


async def _two(s) -> None:
    """A second branch, and a manager of each: `here` of the first, `there` of the second, both with everything an admin's role holds."""
    s.other = await _branch(s, "المعادي")
    for name, branch in (("here", s.wh), ("there", s.other)):
        await s.hire(name, "admin")
        await s.ok("boss", "PUT", f"/users/{s.ids[name]}/warehouses", {"warehouse_ids": [branch]})


async def _work(s, name, by="boss") -> dict:
    return await s.ok(by, "GET", f"/users/{s.ids[name]}/work")


async def _ask_to_save(s, name, by="boss", **changes):
    now = await _work(s, name, by)
    return await s.ask(by, "PUT", f"/users/{s.ids[name]}/work", {k: v for k, v in {**now, **changes}.items() if k not in ("locked", "role_code")})


async def _save(s, name, by="boss", **changes) -> dict:
    r = await _ask_to_save(s, name, by, **changes)
    assert r.status_code == 200, r.text
    return r.json()


async def _said(s) -> list[str]:
    """What «مين عمل إيه» says of «كل الفروع» among what matters, the newest first."""
    lines = (await s.ok("boss", "GET", "/audit/activity?kind=main&page_size=50"))["items"]
    return [w for w in (x["what"].replace("\u2068", "").replace("\u2069", "") for x in lines) if "كل الفروع" in w]


async def _may(s, name) -> set[str]:
    return set((await s.ok(name, "GET", "/auth/me"))["permissions"])


# ── Who gives it ─────────────────────────────────────────────────────────────

async def test_only_who_has_every_branch_gives_it_or_takes_it(shop):  # noqa: F811
    await _two(shop)
    assert (await _work(shop, "here"))["all_branches"] is False
    await shop.hire("cashier", by="boss")
    await shop.ok("boss", "PUT", f"/users/{shop.ids['cashier']}/warehouses", {"warehouse_ids": [shop.wh]})
    supervisor = {"role_id": shop.roles["manager"], "permissions": sorted(await _grants(shop, "manager")), "all_branches": True}
    r = await _ask_to_save(shop, "cashier", "here", **supervisor)
    assert (r.status_code, r.json()["detail"]) == (403, ONLY_GENERAL)
    assert (await _ask_to_save(shop, "here", "here", all_branches=True)).status_code == 403, "nor to themselves"
    new = {"username": f"n_{uuid.uuid4().hex[:8]}", "full_name": "مدير", "password": PASSWORD, "role": "manager", "all_branches": True}
    assert (await shop.ask("here", "POST", "/users", new)).status_code == 403
    assert not await _rows(shop.tid, f"SELECT 1 FROM users WHERE tenant_id = :t AND username = '{new['username']}'"), "and nobody was added"

    assert (await _save(shop, "here", all_branches=True))["all_branches"] is True
    # From their next request on they have it, and may give it too.
    await _save(shop, "there", "here", all_branches=True)
    await _save(shop, "there", "here", all_branches=False)
    assert {n: b["mine"] for n, b in (await _places(shop, "here")).items()} == {shop.wh: True, shop.other: True}


async def _grants(s, code: str) -> list[str]:
    return next(r["grants"] for r in await s.ok("boss", "GET", "/authz/access/roles") if r["code"] == code)


async def _places(s, who) -> dict:
    return {w["id"]: w for w in await s.ok(who, "GET", "/stock/warehouses")}


async def test_a_page_opened_before_it_was_asked_changes_nothing(shop):  # noqa: F811
    await _two(shop)
    await _save(shop, "here", all_branches=True)
    now = await _work(shop, "here")
    old = {k: v for k, v in now.items() if k not in ("locked", "role_code", "all_branches")}
    assert (await shop.ok("boss", "PUT", f"/users/{shop.ids['here']}/work", old))["all_branches"] is True


async def test_it_widens_what_somebody_manages_and_nothing_else(shop):  # noqa: F811
    await _two(shop)
    await shop.hire("cashier")
    r = await _ask_to_save(shop, "cashier", all_branches=True)
    assert (r.status_code, r.json()["field"]) == (422, "branches")

    # A manager made a cashier isn't a cashier of every branch, by whichever way, nor a general manager the day they manage again.
    cashier = {"role_id": shop.roles["cashier"], "permissions": sorted(await _grants(shop, "cashier"))}
    for ways in ("page", "role", "roles", "permissions"):
        await _save(shop, "there", all_branches=True, role_id=shop.roles["admin"], permissions=sorted(await _grants(shop, "admin")), is_manager=True)
        uid = shop.ids["there"]
        if ways == "page":
            await _save(shop, "there", **cashier, is_manager=False, all_branches=False)
        elif ways == "role":
            await shop.ok("boss", "PUT", f"/users/{uid}", {"role": "cashier", "is_manager": False})
        elif ways == "roles":
            await shop.ok("boss", "PUT", f"/authz/access/users/{uid}/roles", {"role_ids": [shop.roles["cashier"]]})
            await shop.ok("boss", "PUT", f"/users/{uid}", {"is_manager": False})
        else:
            await shop.ok("boss", "PUT", f"/permissions/{uid}", {"permissions": cashier["permissions"], "is_manager": False})
        assert (await _work(shop, "there"))["all_branches"] is False, ways
        assert (await shop.ask("there", "GET", f"/stock/movements?warehouse_id={shop.wh}")).status_code == 403, ways

    # Nor is it left when the role itself stops managing, unless another of their roles does.
    made = await shop.ok("boss", "POST", "/authz/access/roles", {"name": "مشرف وردية", "grants": ["pos", "shifts", "supervise"]})
    for name, beside in (("here", []), ("there", [shop.roles["accountant"]])):
        await _save(shop, name, role_id=made["id"], permissions=["pos", "shifts", "supervise"], other_role_ids=beside, all_branches=True)
    await shop.ok("boss", "PUT", f"/authz/access/roles/{made['id']}", {"grants": ["pos", "shifts"]})
    assert [(await _work(shop, name))["all_branches"] for name in ("here", "there")] == [False, True]
    assert (await shop.ask("there", "GET", f"/stock/movements?warehouse_id={shop.wh}")).status_code == 403, "it holds in the role that manages"


async def test_giving_and_taking_it_is_a_line_of_its_own(shop):  # noqa: F811
    await _two(shop)
    await _save(shop, "here", all_branches=True)
    await _save(shop, "here", all_branches=False)
    assert await _said(shop) == ["سحب كل الفروع من here", "إضافة كل الفروع لـ here"]


# ── What it opens ────────────────────────────────────────────────────────────

async def test_what_is_the_whole_companys_is_for_who_has_every_branch(shop):  # noqa: F811
    await _two(shop)
    held = await _may(shop, "here")
    assert not held & COMPANY and {"users", "finance", "reports:finance", "audit", "supervise"} <= held
    for method, path, body in (("GET", "/hr/payroll", None), ("GET", "/hr/advances", None), ("PUT", "/settings", {"values": {}}),
                               ("POST", "/stock/warehouses", {"name": "فرع", "warehouse_type": "showroom"}),
                               ("PUT", f"/stock/warehouses/{shop.other}", {"name": "اسم"}), ("GET", "/inventory/branches", None)):
        assert (await shop.ask("here", method, path, body)).status_code == 403, path
    # A role is every branch's: they change what one person may do, not what a role means.
    await shop.hire("someone", grants=["pos", "sales"])
    for method, path in (("POST", "/authz/access/roles"), ("PUT", f"/authz/access/roles/{shop.ids['role:someone']}"), ("DELETE", f"/authz/access/roles/{shop.ids['role:someone']}")):
        r = await shop.ask("here", method, path, {"name": "دور", "grants": ["pos"]})
        assert (r.status_code, "الأدوار بتمشي على كل الفروع" in r.json()["detail"]) == (403, True), path
    await _save(shop, "here", all_branches=True)
    assert COMPANY <= await _may(shop, "here")
    await shop.ok("here", "GET", "/hr/payroll")


async def test_a_shop_of_one_branch_is_never_asked(shop):  # noqa: F811
    """Whoever manages it manages the whole shop, marked or not."""
    await shop.hire("second", "admin")
    await shop.hire("keeper", "accountant")
    assert (await _work(shop, "second"))["all_branches"] is False
    assert COMPANY <= await _may(shop, "second") and "payroll" in await _may(shop, "keeper")
    await shop.ok("second", "GET", "/hr/employees")
    safes = await shop.ok("keeper", "GET", "/safes")
    assert safes and all(x["theirs"] and x["balance"] is not None for x in safes)
    # Put on no branch, a manager works in the one there is all the same.
    await _sql("DELETE FROM user_warehouses WHERE user_id = :u", u=uuid.UUID(shop.ids["second"]))
    assert [w["mine"] for w in (await _places(shop, "second")).values()] == [True]
    await shop.ok("second", "POST", "/expenses", {"amount": "5", "description": "نور", "warehouse_id": shop.wh})
    # One admin may leave while the other, never marked, stays: they aren't "the last general manager".
    await shop.ok("second", "DELETE", f"/users/{shop.ids['boss']}")


async def test_the_day_of_the_second_branch_whoever_managed_the_shop_still_does(shop):  # noqa: F811
    await shop.hire("second", "admin")
    await shop.hire("keeper", "accountant")
    await shop.hire("cashier")
    other = await _branch(shop, "المعادي")
    assert {n: (await _work(shop, n))["all_branches"] for n in ("second", "keeper", "cashier")} == {"second": True, "keeper": True, "cashier": False}
    assert sorted(await _said(shop)) == ["إضافة كل الفروع لـ keeper", "إضافة كل الفروع لـ second"]
    # Who comes after starts on their own, and a third branch gives nobody anything.
    await shop.hire("third", "manager")
    await shop.ok("boss", "PUT", f"/users/{shop.ids['third']}/warehouses", {"warehouse_ids": [other]})
    later = await _branch(shop, "العجوزة")
    assert (await _work(shop, "third"))["all_branches"] is False
    assert (await _places(shop, "third"))[later]["mine"] is False and (await _places(shop, "second"))[later]["mine"] is True


async def test_a_branch_manager_reads_whose_file_it_is_and_opens_none(shop):  # noqa: F811
    """The person's page says who they are in the payroll (HR's answer), and the salaries are the general manager's."""
    await _two(shop)
    await shop.hire("mona")
    await shop.ok("boss", "PUT", f"/users/{shop.ids['mona']}/warehouses", {"warehouse_ids": [shop.wh]})
    await shop.ok("boss", "POST", "/hr/employees", {"name": "منى علي", "monthly_salary": "5000", "user_id": shop.ids["mona"]})
    work = await _work(shop, "mona", by="here")
    assert (work["file"]["name"], work["one_place"], work["locked"]) == ("منى علي", False, False)
    assert "5000" not in str(work["file"]) and work["file"]["permission"] == "payroll"
    assert "payroll" not in await _may(shop, "here"), "so its link isn't there for them"
    [listed] = (await shop.ok("here", "GET", "/hr/employees"))["items"]  # a journal line names an employee
    assert listed["name"] == "منى علي" and "monthly_salary" not in listed
    assert (await shop.ask("here", "PUT", f"/hr/employees/{listed['id']}", {"monthly_salary": "9000"})).status_code == 403
    await _save(shop, "mona", by="here", permissions=["pos"])  # and their work is still theirs to change


async def test_a_month_is_closed_for_the_company_by_who_reaches_all_of_it(shop):  # noqa: F811
    """`finance` opens the page to a branch's manager, and closing a month stops every branch's work in it."""
    await _two(shop)
    month = f"{today().replace(day=1) - timedelta(days=1):%Y-%m}"
    ask = lambda verb, by: shop.ask(by, "POST", f"/periods/{month}/{verb}", {"reason": "مراجعة"})  # noqa: E731
    assert "finance" in await _may(shop, "here") and (await shop.ask("here", "GET", "/periods")).status_code == 200
    for who in ("here", "boss"):
        assert (await ask("close", who)).status_code == (200 if who == "boss" else 403)
    r = await ask("reopen", "here")
    assert r.status_code == 403 and "الشركة كلها" in r.json()["detail"]
    await _save(shop, "here", all_branches=True)
    assert (await ask("reopen", "here")).status_code == 200


# Changed with a company's right or another beside it, and why the other is enough.
EITHER = {
    "/accounting/entries/{entry_id}/reverse": "each kind of entry asks for its own right, and its branches (journal.entry_to_change)",
    "/sales/receipt/paper": "the counter says which roll is in its printer",
}


def test_no_other_right_stands_in_for_one_of_the_companys():
    """An address that takes either right would let a branch's manager past what was left out of his (access.load_acting)."""
    from main import app

    def asked(dep):
        for cell in getattr(dep.call, "__closure__", None) or ():
            if isinstance(cell.cell_contents, tuple):
                yield {p for p in cell.cell_contents if isinstance(p, str)}
        for inner in dep.dependencies:
            yield from asked(inner)

    def names(dep):
        return {getattr(dep.call, "__name__", "")}.union(*(names(d) for d in dep.dependencies))

    open_to_either = {r.path for r in app.routes if hasattr(r, "dependant") and r.methods - {"GET", "HEAD"}
                      and any(p & COMPANY and p - COMPANY for p in asked(r.dependant)) and "_closer" not in names(r.dependant)}
    assert open_to_either == set(EITHER)


async def test_a_manager_moved_to_another_branch_leaves_the_first(shop):  # noqa: F811
    await _two(shop)
    for branch in (shop.wh, shop.other):
        await shop.ok("boss", "POST", "/expenses", {"amount": "10", "description": f"نور {branch}", "warehouse_id": branch})

    async def sees(who) -> set[str]:
        return {x["warehouse_id"] for x in (await shop.ok(who, "GET", "/expenses"))["data"]}

    assert await sees("here") == {shop.wh}
    await _save(shop, "here", warehouse_ids=[shop.other])
    assert await sees("here") == {shop.other}
    assert (await shop.ask("here", "GET", f"/expenses?warehouse_id={shop.wh}")).status_code == 403
    people = {u["full_name"] for u in await shop.ok("here", "GET", "/users")}
    assert people == {"here", "there"}


async def test_the_last_general_manager_stays(shop):  # noqa: F811
    """A shop whose every manager is a branch's would have nobody to give the mark back."""
    await _two(shop)
    r = await _ask_to_save(shop, "boss", all_branches=False)
    assert (r.status_code, "آخر مدير عام" in r.json()["detail"]) == (409, True)
    assert (await shop.ask("boss", "PUT", f"/permissions/{shop.ids['boss']}", {"permissions": ["pos"], "is_manager": False})).status_code == 409
    await _save(shop, "here", all_branches=True)
    await _save(shop, "boss", all_branches=False)


# ── People ───────────────────────────────────────────────────────────────────

async def test_a_branch_manager_knows_the_people_of_their_branches_only(shop):  # noqa: F811
    await _two(shop)
    for name, places in (("mine", [shop.wh]), ("both", [shop.wh, shop.other]), ("theirs", [shop.other]), ("nowhere", [])):
        await shop.hire(name)
        await shop.ok("boss", "PUT", f"/users/{shop.ids[name]}/warehouses", {"warehouse_ids": places})
    assert {u["full_name"] for u in await shop.ok("here", "GET", "/users")} == {"here", "mine", "both"}

    from tests.test_user_rights import _to_a_user

    nobody = str(uuid.uuid4())
    for name in ("theirs", "nowhere", "there", "boss"):
        reads = [("GET", f"/users/{{}}{x}", None) for x in ("", "/work", "/warehouses")] + [("GET", "/permissions/{}", None), ("GET", "/authz/access/users/{}/roles", None)]
        writes = [(m, p.replace(nobody, "{}"), b) for m, p, b in _to_a_user(shop, nobody).values()]
        for method, path, body in (*reads, *writes):
            was, missing = [await shop.ask("here", method, path.format(i), body) for i in (shop.ids[name], nobody)]
            assert (was.status_code, was.text) == (404, missing.text), (name, method, path, was.text)
    # Someone who also works elsewhere is seen and not changed.
    assert (await _work(shop, "both", "here"))["locked"] is True
    for request in _to_a_user(shop, shop.ids["both"]).values():
        await shop.refused("here", *request)
    await shop.ok("here", "POST", f"/users/{shop.ids['mine']}/reset-password", {"new_password": "Another4567!"})


async def test_a_branch_manager_gives_their_own_branches_only(shop):  # noqa: F811
    await _two(shop)
    new = {"full_name": "سارة", "password": PASSWORD, "role": "cashier"}

    async def add(**more):
        return await shop.ask("here", "POST", "/users", {"username": f"n_{uuid.uuid4().hex[:8]}", **new, **more})

    for more, status in (({}, 422), ({"warehouse_ids": []}, 422), ({"warehouse_ids": [shop.other]}, 403), ({"warehouse_ids": [shop.wh, shop.other]}, 403)):
        r = await add(**more)
        assert (r.status_code, r.json()["field"]) == (status, "branches"), more
    sara = (await add(warehouse_ids=[shop.wh])).json()["id"]
    shop.ids["sara"] = sara
    for places, status in (([shop.other], 403), ([shop.wh, shop.other], 403), ([], 422)):
        await shop.refused("here", "PUT", f"/users/{sara}/warehouses", {"warehouse_ids": places}, (status,))
        assert (await _ask_to_save(shop, "sara", "here", warehouse_ids=places)).status_code == status
    await shop.refused("here", "PUT", f"/users/{sara}", {"default_warehouse_id": shop.other})
    # Nor to themselves: the account they may always change is the one they are signed in with.
    await shop.refused("here", "PUT", f"/users/{shop.ids['here']}/warehouses", {"warehouse_ids": [shop.wh, shop.other]})
    # Another manager of their branch they may make. What is the company's in that role opens nothing for either of them.
    deputy = (await add(role="admin", warehouse_ids=[shop.wh])).json()["id"]
    shop.ids["deputy"] = deputy
    await _save(shop, "deputy", "here", warehouse_ids=[shop.wh])


# ── The till ─────────────────────────────────────────────────────────────────

async def test_who_approves_at_a_till_works_in_its_branch(shop):  # noqa: F811
    await _two(shop)
    await shop.hire("cashier")
    await shop.ok("boss", "PUT", f"/users/{shop.ids['cashier']}/warehouses", {"warehouse_ids": [shop.wh]})
    shift = (await shop.ok("cashier", "POST", "/shifts/open", {"warehouse_id": shop.wh, "initial_amount": "100"}))["id"]
    people = await shop.ok("cashier", "GET", f"/shifts/{shift}/people")
    assert {p["full_name"] for p in people["approvers"]} == {"here", "صاحب المحل"} == {p["full_name"] for p in people["receivers"]}
    close = {"closing_balance": "100", "next_day_drawer": "100", "manager_password": PASSWORD}
    r = await shop.ask("cashier", "POST", f"/shifts/{shift}/close-with-manager", {**close, "manager_id": shop.ids["there"]})
    assert (r.status_code, "مش مضاف على فرع الوردية" in r.json()["detail"]) == (400, True), r.text
    r = await shop.ask("cashier", "POST", f"/shifts/{shift}/transfer", {"to_user_id": shop.ids["there"], "amount": "100"})
    assert r.status_code == 400, r.text
    await shop.ok("cashier", "POST", f"/shifts/{shift}/close-with-manager", {**close, "manager_id": shop.ids["here"]})


# ── Money ────────────────────────────────────────────────────────────────────

async def test_the_companys_accounts_take_a_branchs_money_and_give_none(shop):  # noqa: F811
    await _two(shop)
    await _save(shop, "here", is_manager=True)  # who takes money out of a safe by hand
    main = (await shop.ok("boss", "GET", "/safes"))[0]["id"]
    own, away = [(await shop.ok("boss", "POST", "/safes", {"name": f"خزنة {b}", "warehouse_id": b}))["id"] for b in (shop.wh, shop.other)]
    for safe in (main, own):
        await shop.ok("boss", "POST", f"/safes/{safe}/deposit", {"amount": "500"})
    rows = {r["id"]: (r["theirs"], r["balance"]) for r in await shop.ok("here", "GET", "/safes")}
    assert rows == {main: (False, None), own: (True, 500)}

    await shop.ok("here", "POST", f"/safes/{main}/deposit", {"amount": "1"})
    await shop.ok("here", "POST", f"/safes/{own}/move", {"to_safe_id": main, "amount": "100"})
    for method, path, body in (("GET", f"/safes/{main}/history", None), ("POST", f"/safes/{main}/withdraw", {"amount": "1", "note": "x"}),
                               ("POST", f"/safes/{main}/move", {"to_safe_id": own, "amount": "1"}), ("PUT", f"/safes/{main}", {"name": "x"}),
                               ("DELETE", f"/safes/{main}", None), ("POST", f"/safes/{main}/activate", None),
                               ("POST", "/expenses", {"amount": "5", "description": "نور", "warehouse_id": shop.wh, "safe_id": main, "payment_method": "cash"})):
        r = await shop.ask("here", method, path, body)
        assert (r.status_code, r.json().get("code")) == (403, "account_company"), (path, r.text)
        there = await shop.ask("here", method, path.replace(main, away), {**body, "safe_id": away} if body and "safe_id" in body else body)
        assert (there.status_code, there.json().get("code")) == (403, "account_elsewhere"), (path, there.text)
    for body, code in (({"name": "للشركة"}, "company_only"), ({"name": "لغيره", "warehouse_id": shop.other}, None)):
        r = await shop.ask("here", "POST", "/safes", body)
        assert (r.status_code, r.json().get("code")) == (403, code), r.text
        assert (await shop.ask("here", "POST", "/wallets", {**body, "type": "vodafone"})).status_code == 403
    assert (await shop.ask("here", "PUT", f"/safes/{own}", {"warehouse_id": None})).status_code == 403, "nor give it to the company"
    await shop.ok("here", "PUT", f"/safes/{own}", {"name": "خزنة الفرع"})


async def test_a_branchs_accountant_has_none_until_the_branch_has_one(shop):  # noqa: F811
    """While every account is the company's, whoever keeps a branch's money sees their names and no balance."""
    await _two(shop)
    assert [(r["theirs"], r["balance"]) for r in await shop.ok("here", "GET", "/safes")] == [(False, None)]
    assert all(r["theirs"] and r["balance"] is not None for r in await shop.ok("boss", "GET", "/safes"))


async def test_the_companys_expenses_are_the_general_managers(shop):  # noqa: F811
    await _two(shop)
    ids = {b: (await shop.ok("boss", "POST", "/expenses", {"amount": "10", "description": "إيجار", "warehouse_id": b}))["id"] for b in (shop.wh, shop.other, None)}
    assert {x["id"] for x in (await shop.ok("here", "GET", "/expenses"))["data"]} == {ids[shop.wh]}
    for branch in (shop.other, None):
        for method, path, body in (("PUT", "", {"notes": "x"}), ("POST", "/approve", {"approved": False}), ("POST", "/cancel", {"reason": "x"}), ("DELETE", "", None)):
            assert (await shop.ask("here", method, f"/expenses/{ids[branch]}{path}", body)).status_code == 404, (branch, method, path)
    new = {"amount": "5", "description": "نور"}
    r = await shop.ask("here", "POST", "/expenses", new)
    assert (r.status_code, r.json()["code"]) == (403, "company_only")
    assert (await shop.ask("here", "PUT", f"/expenses/{ids[shop.wh]}", {"warehouse_id": None})).status_code == 403
    await shop.ok("here", "POST", "/expenses", {**new, "warehouse_id": shop.wh})


async def _only_adds(s, who, *others) -> None:
    """`who` lists the categories and adds one of each type, and changes none: not what they added, nor `others`."""
    mine = [(await s.ok(who, "POST", "/financial-categories", {"name": f"{t} {who}", "type": t}))["id"] for t in ("expense", "income")]
    before = await s.ok(who, "GET", "/financial-categories")
    for one in (*mine, *others):
        for method, body in (("PUT", {"name": "غيره"}), ("PUT", {"color": "#112233"}), ("PUT", {"is_active": False}), ("DELETE", None)):
            r = await s.ask(who, method, f"/financial-categories/{one}", body)
            assert (r.status_code, r.json()["code"]) == (403, "general_manager"), (who, method, body, r.text)
    assert await s.ok(who, "GET", "/financial-categories") == before


async def _trail(s) -> list[str]:
    """What «مين عمل إيه» says of the categories, newest first."""
    said = [r["what"].replace("\u2068", "").replace("\u2069", "") for r in (await s.ok("boss", "GET", "/audit/activity?kind=money"))["items"]]
    return [x for x in said if "تصنيف" in x]


async def test_only_a_general_manager_changes_a_category_and_the_trail_names_each(shop):  # noqa: F811
    await _two(shop)
    rent, tips = [(await shop.ok("boss", "POST", "/financial-categories", {"name": n, "type": t}))["id"] for n, t in (("إيجار", "expense"), ("إكراميات", "income"))]
    await shop.hire("keeper", "accountant")
    await shop.ok("boss", "PUT", f"/users/{shop.ids['keeper']}/warehouses", {"warehouse_ids": [shop.wh]})
    await _only_adds(shop, "keeper", rent, tips)
    await shop.ok("keeper", "POST", "/expenses", {"amount": "5", "description": "نور", "warehouse_id": shop.wh, "category_id": rent})
    await _save(shop, "keeper", all_branches=True)
    await _only_adds(shop, "keeper", rent, tips)  # an accountant of every branch is no general manager
    await _only_adds(shop, "here", rent, tips)  # nor is a branch's manager

    await _save(shop, "here", all_branches=True)
    await shop.ok("here", "PUT", f"/financial-categories/{rent}", {"name": "إيجارات", "color": "#112233"})
    await shop.ok("here", "PUT", f"/financial-categories/{rent}", {"is_active": False})
    await shop.ok("here", "PUT", f"/financial-categories/{rent}", {"is_active": True})
    for one in (rent, tips):  # the first has an expense, so it is stopped
        assert (await shop.ask("here", "DELETE", f"/financial-categories/{one}")).status_code == 204
    assert (await _trail(shop))[:6] == ["حذف تصنيف مالي «إكراميات»", "إيقاف تصنيف مالي «إيجارات»", "تشغيل تصنيف مالي «إيجارات»", "إيقاف تصنيف مالي «إيجارات»",
                                        "تعديل تصنيف مالي «إيجار»", "إضافة تصنيف مالي «income here»"]


async def test_in_a_shop_of_one_branch_too(shop):  # noqa: F811
    """There it is the owner, or whoever has the general manager's role. The shop is never without one: its last can't be taken away."""
    await shop.hire("keeper", "accountant")
    await shop.hire("head", "admin")
    one = (await shop.ok("boss", "POST", "/financial-categories", {"name": "نور", "type": "expense"}))["id"]
    await _only_adds(shop, "keeper", one)
    await shop.ok("head", "PUT", f"/financial-categories/{one}", {"name": "كهربا"})
    assert (await shop.ask("boss", "DELETE", f"/financial-categories/{one}")).status_code == 204


# ── What the shop is told ────────────────────────────────────────────────────

async def test_a_notice_of_a_branch_reaches_who_works_there(shop):  # noqa: F811
    from app.platform.notifications.write import people

    await _two(shop)
    who = {v: k for k, v in shop.ids.items()}

    async def told(*permissions, branch=None) -> set[str]:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            return {who[str(u)] for u in await people(db, shop.tid, *permissions, branch=branch)}

    assert await told("supervise") == {"boss", "here", "there"}
    assert await told("supervise", branch=uuid.UUID(shop.other)) == {"boss", "there"}
    assert await told("settings") == {"boss"}, "the company's: the plan, the subscription"
    assert await told("settings", "supervise") == {"boss", "here", "there"}


async def test_the_evening_summary_is_of_their_own_branches(shop):  # noqa: F811
    from app.platform.automation_worker.runner import _sales_in_words, _their_branches

    await _two(shop)
    await shop.hire("nowhere", "manager")
    ids = [uuid.UUID(shop.ids[n]) for n in ("boss", "here", "there", "nowhere")]
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        assert await _their_branches(db, shop.tid, ids) == {ids[0]: None, ids[1]: (uuid.UUID(shop.wh),), ids[2]: (uuid.UUID(shop.other),)}
    nothing = {"total_sales": "0", "returns_total": "0", "invoice_count": 0, "returns_count": 0}
    assert _sales_in_words(nothing, True) == ("مفيش مبيعات في فروعك", "no sales in your branches")
    assert _sales_in_words(nothing, False) == ("مفيش مبيعات", "no sales")


# ── The day it comes ─────────────────────────────────────────────────────────

async def test_a_manager_the_older_release_made_waits_for_the_owner(shop):  # noqa: F811
    """After going back a release and forward again: it gives no tick, and never asked a manager for a branch. The migration isn't run
    a second time, as it would give every branch back to whoever was taken off on purpose."""
    await _two(shop)
    await _sql("DELETE FROM user_warehouses WHERE user_id = :u", u=shop.ids["there"])

    async def reads(who):
        return [(await shop.ask(who, "GET", f"/stock/movements?warehouse_id={w}")).status_code for w in (shop.wh, shop.other)]

    assert await reads("here") == [200, 403], "one with a branch works in it meanwhile"
    assert await reads("there") == [403, 403]
    listed = (await shop.ok("boss", "GET", "/users"))
    needs = {p["id"]: p["needs_branch"] for p in (listed["items"] if isinstance(listed, dict) else listed)}
    assert (needs[shop.ids["there"]], needs[shop.ids["here"]]) == (True, False), "the people's page says who has none"
    for who in ("here", "there"):
        await _save(shop, who, all_branches=True)
        assert await reads(who) == [200, 200]


async def test_the_migration_takes_nothing_from_anybody(shop):  # noqa: F811
    await _two(shop)
    await shop.hire("cashier")
    await shop.hire("payroll", grants=["payroll"])
    await shop.hire("seller", grants=["pos", "sales", "inventory", "reports"])
    names = ("boss", "here", "there", "cashier", "payroll", "seller")
    await _sql("UPDATE users SET all_branches = false WHERE tenant_id = :t", t=shop.tid)
    statement = (CORE / "platform/auth/migrations/20261231_01_every_branch.sql").read_text(encoding="utf-8")
    update = statement[statement.index("UPDATE users"):].rstrip().rstrip(";")
    await _sql(update)
    assert {n for n in names if (await _rows(shop.tid, f"SELECT all_branches FROM users WHERE tenant_id = :t AND id = '{shop.ids[n]}'"))[0][0]} == {"boss", "here", "there", "payroll"}
    # `attendance` came later, to whoever held `payroll` (hr's migrations/20270101_01_branch_of_an_employee.sql).
    assert all(f"'{p}'" in update for p in MANAGING if p != "attendance"), "the rights the migration knew are the rule's"


def test_whoever_makes_an_account_says_whether_it_has_every_branch():
    """Left out, it is a branch's: a first admin made without it would find the shop's settings closed on them."""
    makers = {"platform/auth/services/auth.py", "platform/tenancy/service.py", "onprem/setup.py", "db/bootstrap.py"}
    found = set()
    for path in CORE.rglob("*.py"):
        if "/tests/" in path.as_posix():
            continue
        source = path.read_text(encoding="utf-8")
        if "User(" not in source:
            continue
        for call in (n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "User"):
            found.add(path.relative_to(CORE).as_posix())
            assert "all_branches" in {k.arg for k in call.keywords}, f"{path}:{call.lineno}"
    assert found == makers


# ── The «مدير» switch ───────────────────────────────────────────────────

async def test_a_new_branch_manager_takes_money_out_of_their_branchs_safe_unless_whoever_adds_them_says_no(shop):  # noqa: F811
    s = shop
    s.other = await _branch(s, "المعادي")
    safe = (await s.ok("boss", "POST", "/safes", {"name": "خزنة المعادي", "warehouse_id": s.other}))["id"]
    await _sql("UPDATE safes SET balance = 500 WHERE id = :i", i=uuid.UUID(safe))
    for name, more, answer in (("on", {"is_manager": True}, 200), ("off", {"is_manager": False}, 403), ("older_app", {}, 403)):
        login = f"{name}_{uuid.uuid4().hex[:8]}"
        s.ids[name] = (await s.ok("boss", "POST", "/users", {"username": login, "full_name": name, "password": PASSWORD, "role": "admin", "warehouse_ids": [s.other], **more}))["id"]
        s.tokens[name] = {"Authorization": "Bearer " + create_access_token({"sub": s.ids[name], "role": "admin", "username": login, "tid": str(s.tid)})}
        assert (await s.ask(name, "POST", f"/safes/{safe}/withdraw", {"amount": "50", "note": "نثرية"})).status_code == answer, name
        assert (await _work(s, name))["is_manager"] is (answer == 200)
    said = await _sql("SELECT CAST(details AS jsonb)->>'is_manager' FROM audit_log WHERE entity_id = :i AND action_type = 'create'", i=uuid.UUID(s.ids["on"]))
    assert said[0][0] == "true"
    await s.hire("clerk", grants=["users", "pos"])
    r = await s.ask("clerk", "POST", "/users", {"username": f"x_{uuid.uuid4().hex[:8]}", "full_name": "x", "password": PASSWORD, "role": "cashier", "warehouse_ids": [s.wh], "is_manager": True})
    assert r.status_code == 403, "who isn't a manager makes none"


async def test_the_switch_works_at_once_in_a_session_already_open_and_every_answer_says_so(shop):  # noqa: F811
    s = shop
    await _two(s)
    safe = (await s.ok("boss", "POST", "/safes", {"name": "خزنة المعادي", "warehouse_id": s.other}))["id"]
    await _sql("UPDATE safes SET balance = 500 WHERE id = :i", i=uuid.UUID(safe))

    async def withdraw() -> tuple[int, str]:
        r = await s.ask("there", "POST", f"/safes/{safe}/withdraw", {"amount": "50", "note": "نثرية"})
        me = await s.ok("there", "GET", "/auth/me")
        assert r.headers["X-Access"] == me["access"], "a refusal says it too"
        return r.status_code, me["access"]

    without = await withdraw()
    await _save(s, "there", is_manager=True)
    given = await withdraw()
    await _save(s, "there", is_manager=False)
    assert [without[0], given[0]] == [403, 200] and given[1] != without[1]
    assert await withdraw() == without, "taken away: the very next request is refused"

    for change in ({"permissions": sorted(await _may(s, "there") - {"finance"})}, {"all_branches": True}):
        before = (await s.ok("there", "GET", "/auth/me"))["access"]
        await _save(s, "there", **change)
        assert (await s.ok("there", "GET", "/auth/me"))["access"] != before, change
    assert "X-Access" not in (await s.c.get("/auth/me")).headers, "nobody is signed in"
