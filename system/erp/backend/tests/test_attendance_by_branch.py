"""«الحضور والإجازات»: who works in some branches only records and reads their people's days, by the branch each was in on the day, and
sees nobody's pay (hr/services/employee_branches.py, ADR-025)."""
import json
import re
import uuid
from datetime import date

from app.activities.general.modules.hr.services import employee_branches
from app.platform.tenancy import clock
from main import app
from tests.test_empty_start import _rows
from tests.test_general_managers import CORE, _branch, _sql, _two, _work
from tests.test_route_security_sweep import SKIP, _key, classify, operations
from tests.test_user_rights import made, pg, shop  # noqa: F401  (the fixtures)

pytestmark = pg

MONTH, SALARY, DEDUCTED = "2025-02", "7351.25", "97.53"
OWN = "ده يومك إنت، فحد تاني اللي يعدّله."


def _on(day: int) -> str:
    return f"{MONTH}-{day:02}"


async def _team(s) -> None:
    """Two branches with a manager each (`here`, `there`), and in the payroll: karim and `here` themself in the first, nour in the
    second, and sami in none. Everybody attended on the 10th."""
    await _sql("UPDATE tenants SET active_modules = (active_modules - 'hr') || '[\"hr\"]'::jsonb WHERE id = :t", t=s.tid)
    await _two(s)
    s.who = {}
    for name, branch, user in (("كريم سيد", s.wh, None), ("منى السيد", s.wh, s.ids["here"]), ("نورهان", s.other, None), ("سامي", None, None)):
        made_one = await s.ok("boss", "POST", "/hr/employees", {"name": name, "emp_code": str(101 + len(s.who)), "position": "بائع", "monthly_salary": SALARY,
                                                               "branch_id": branch, "user_id": user})
        s.who[name] = made_one["id"]
        await _record(s, "boss", name, 10)


def _day(s, name: str, day: int, **more) -> dict:
    return {"employee_id": s.who[name], "work_date": _on(day), "check_in": "09:00", "check_out": "17:00", **more}


async def _record(s, by: str, name: str, day: int, **more):
    return await s.ask(by, "POST", "/hr/attendance", _day(s, name, day, **more))


async def _seen(s, by: str, query: str = "") -> set[tuple[str, int]]:
    items = (await s.ok(by, "GET", f"/hr/attendance?month={MONTH}{query}"))["items"]
    return {(i["emp_name"], int(i["work_date"][-2:])) for i in items}


async def _import(s, by: str, *lines: str, check: bool = False, lang: str = "ar") -> dict:
    r = await s.c.post(f"/hr/attendance/import-csv?lang={lang}{'&check=true' if check else ''}", headers=s.tokens[by],
                       files={"file": ("days.csv", ("code,date,check in,check out\n" + "\n".join(lines)).encode(), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


async def _report(s, by: str, query: str = "") -> str:
    token = (await s.ok(by, "POST", "/auth/print-token"))["token"]
    r = await s.c.get(f"/hr/attendance/report?month={MONTH}&token={token}{query}")
    assert r.status_code == 200, r.text
    return re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", r.text[r.text.index("<body"):]))


async def test_a_branch_manager_records_their_own_branches_people_only(shop):  # noqa: F811
    await _team(shop)
    assert await _seen(shop, "boss") == {(n, 10) for n in shop.who}
    assert await _seen(shop, "here") == {("كريم سيد", 10), ("منى السيد", 10)} and await _seen(shop, "there") == {("نورهان", 10)}
    assert (await _record(shop, "here", "كريم سيد", 11)).status_code == 200
    for by, name in (("here", "نورهان"), ("here", "سامي"), ("there", "كريم سيد")):
        r = await _record(shop, by, name, 11)
        assert (r.status_code, r.json()["detail"]) == (404, employee_branches.NOT_FOUND), "as one who doesn't exist"
    assert await _seen(shop, "boss") == {(n, 10) for n in shop.who} | {("كريم سيد", 11)}

    # Naming the other branch, or somebody of it.
    for path in (f"/hr/attendance?month={MONTH}&branch={shop.other}", f"/hr/attendance/choices?month={MONTH}&branch={shop.other}"):
        assert (await shop.ask("here", "GET", path)).status_code == 403, path
    assert await _seen(shop, "here", f"&employee_id={shop.who['نورهان']}") == set()
    assert await _seen(shop, "boss", f"&branch={shop.other}") == {("نورهان", 10)}

    chosen = await shop.ok("here", "GET", f"/hr/attendance/choices?month={MONTH}")
    assert [(p["name"], p["emp_code"], p["position"], p["own"]) for p in chosen["people"]] == [("كريم سيد", "101", "بائع", False), ("منى السيد", "102", "بائع", True)]
    assert {p["name"] for p in (await shop.ok("boss", "GET", f"/hr/attendance/choices?month={MONTH}"))["people"]} == set(shop.who)
    assert (await shop.ask("here", "GET", "/hr/attendance/sample-file")).status_code == 200


async def test_nobody_in_some_branches_only_writes_their_own_days(shop):  # noqa: F811
    await _team(shop)
    r = await _record(shop, "here", "منى السيد", 10, check_out="21:00")
    assert (r.status_code, r.json()["detail"], r.json()["detail_en"]) == (403, OWN, "This day is yours, so someone else changes it.")
    days = (await shop.ok("here", "GET", f"/hr/attendance?month={MONTH}"))["items"]
    assert {d["emp_name"]: (d["own"], d["branch"] is not None) for d in days} == {"كريم سيد": (False, True), "منى السيد": (True, True)}

    lines = ["101,2025-02-12,09:00,17:00", "102,2025-02-12,09:00,23:00", "102,2025-02-13,09:00,23:00", *(f"103,2025-02-{d},09:00,17:00" for d in (12, 13)), "104,2025-02-12,09:00,17:00"]
    done = await _import(shop, "here", *lines)
    assert (done["added"], done["skipped"], done["errors"], done["kept"]) == (1, 5, [], [])
    assert done["not_yours"] == ["3 أيام لموظفين اتنين مش في فرعك.", "يومين ليك إنت: خلّي حد تاني يستورد الملف عشان يدخلوا."]
    assert not any(name in json.dumps(done, ensure_ascii=False) for name in shop.who), "nobody is named"
    assert (await _import(shop, "here", *lines, check=True, lang="en"))["not_yours"] == [
        "3 days of 2 employees who aren't in your branch.", "2 days of your own: have someone else import the file to bring them in."]
    # Another manager of the branch, and who reaches every one.
    await shop.hire("deputy", grants=["attendance"])
    await shop.ok("boss", "PUT", f"/users/{shop.ids['deputy']}/warehouses", {"warehouse_ids": [shop.wh]})
    assert (await _record(shop, "deputy", "منى السيد", 10, check_out="18:00")).status_code == 200
    done = await _import(shop, "boss", *lines)
    assert (done["added"], done["not_yours"]) == (5, [])
    await _sql("UPDATE users SET all_branches = true WHERE id = :u", u=uuid.UUID(shop.ids["here"]))
    assert (await _record(shop, "here", "منى السيد", 14)).status_code == 200


async def test_an_employee_moved_on_the_15th_keeps_his_earlier_days_with_the_old_branch_in_the_report_and_the_import(shop):  # noqa: F811
    await _team(shop)
    karim = shop.who["كريم سيد"]
    assert (await _record(shop, "boss", "كريم سيد", 20, check_out="19:00")).status_code == 200
    before = await _pay(shop, karim)
    await shop.ok("boss", "PUT", f"/hr/employees/{karim}", {"branch_id": shop.other, "branch_from": _on(15)})
    assert await _pay(shop, karim) == before, "the salary counts the whole month, wherever they were"

    assert await _seen(shop, "here") == {("كريم سيد", 10), ("منى السيد", 10)} and await _seen(shop, "there") == {("نورهان", 10), ("كريم سيد", 20)}
    assert await _seen(shop, "boss", f"&branch={shop.wh}") == await _seen(shop, "here")
    # The old branch's manager still corrects them, and the new one can't change days they never saw.
    for by, day, status in (("here", 14, 200), ("here", 15, 403), ("there", 14, 403), ("there", 15, 200)):
        r = await _record(shop, by, "كريم سيد", day)
        assert r.status_code == status, (by, day, r.text)
    assert r.status_code == 200 and "ماكانش في فروعك يوم 15 فبراير 2025" in (await _record(shop, "here", "كريم سيد", 15)).json()["detail"]
    for by in ("here", "there"):
        assert "كريم سيد" in {p["name"] for p in (await shop.ok(by, "GET", f"/hr/attendance/choices?month={MONTH}"))["people"]}
        assert ("كريم سيد" in {p["name"] for p in (await shop.ok(by, "GET", "/hr/attendance/choices?month=2025-03"))["people"]}) is (by == "there")

    # The report of each: its own days, and what they came to without the others.
    old, new = await _report(shop, "here"), await _report(shop, "there")
    assert "10 فبراير" in old and "14 فبراير" in old and "15 فبراير" not in old and "20 فبراير" not in old and "نورهان" not in old
    assert "15 فبراير" in new and "20 فبراير" in new and "14 فبراير" not in new and "منى" not in new
    # karim: eight hours on two days, and eight and ten. منى and نورهان have eight each.
    assert "24 " in old and "26 " in new, (old, new)
    assert "المعادي" in new and await _report(shop, "boss", f"&branch={shop.other}") == new
    whole = await _report(shop, "boss")
    assert all(f"{d} فبراير" in whole for d in (10, 14, 15, 20))

    # The device's file has the whole month: each brings in their part.
    lines = [f"101,2025-02-{d},09:00,17:00" for d in (13, 16, 17)]
    one, two = await _import(shop, "here", *lines), await _import(shop, "there", *lines)
    assert (one["added"], one["not_yours"], two["added"], two["not_yours"]) == (1, ["يومين لموظف واحد مش في فرعك."], 2, ["يوم واحد لموظف واحد مش في فرعك."])
    assert {d for n, d in await _seen(shop, "here") if n == "كريم سيد"} == {10, 13, 14} and {d for n, d in await _seen(shop, "there") if n == "كريم سيد"} == {15, 16, 17, 20}


async def _pay(s, employee: str) -> dict:
    await s.ok("boss", "PUT", "/hr/settings", {"settings": {"records_attendance": True, "days_in_month": 30, "paid_leave_days": 0}})
    await s.ok("boss", "POST", "/hr/payroll/calculate", {"month": MONTH})
    return next({k: r[k] for k in ("net_salary", "actual_working_days", "total_hours")} for r in await s.ok("boss", "GET", f"/hr/payroll?month={MONTH}") if r["employee_id"] == employee)


async def test_somebody_with_the_new_right_and_no_payroll_right_gets_no_salary_advance_or_amount_from_any_route(shop):  # noqa: F811
    await _team(shop)
    karim = shop.who["كريم سيد"]
    await shop.ok("boss", "POST", "/hr/advances", {"employee_id": karim, "amount": DEDUCTED, "record_type": "خصم", "date": _on(12), "note": "كسر كوباية"})
    net = (await _pay(shop, karim))["net_salary"]
    await shop.hire("clerk", grants=["attendance"])
    await shop.ok("boss", "PUT", f"/users/{shop.ids['clerk']}/warehouses", {"warehouse_ids": [shop.wh]})
    amounts = [SALARY, "7,351.25", "7351", "7,351", DEDUCTED, str(net), f"{float(net):,.2f}", "كسر كوباية"]
    token = (await shop.ok("clerk", "POST", "/auth/print-token"))["token"]

    answered, swept = {}, 0
    for method, route in operations(app):
        if method != "GET" or classify(route) == "public" or _key(method, route) in SKIP:
            continue
        path = re.sub(r"\{[^}]+\}", karim, route.path)
        r = await shop.c.get(path, headers=shop.tokens["clerk"], params={"month": MONTH, "token": token, "employee_id": karim})
        swept += 1
        if r.status_code == 200:
            answered[route.path] = r.text
        assert not [a for a in amounts if a in r.text], (route.path, r.text[:300])
    assert swept > 300
    assert {p for p in answered if p.startswith("/hr")} == {"/hr/attendance", "/hr/attendance/choices", "/hr/attendance/sample-file", "/hr/attendance/report"}
    assert set(json.loads(answered["/hr/attendance/choices"])["people"][0]) == {"id", "name", "emp_code", "position", "shift_name", "shift_start", "shift_end", "shift_schedule", "own"}
    assert not re.search(r"مرتب|راتب|ج\.م|جنيه|خصم", await _report(shop, "clerk"))

    # Nor changes any: of what writes, only the day and the file are theirs.
    for method, route in operations(app):
        if method != "GET" and route.path.startswith("/hr") and route.path not in ("/hr/attendance", "/hr/attendance/import-csv"):
            r = await shop.c.request(method, re.sub(r"\{[^}]+\}", karim, route.path), headers=shop.tokens["clerk"], params={"month": MONTH}, json={})
            assert r.status_code == 403, (method, route.path, r.status_code)
    # A branch's general manager, whose role holds the salaries, reads the same.
    assert (await shop.ask("here", "GET", f"/hr/payroll?month={MONTH}")).status_code == 403
    assert (await shop.ask("here", "GET", f"/hr/attendance/choices?month={MONTH}")).status_code == 200


async def test_an_approved_months_days_are_only_read_and_say_so(shop):  # noqa: F811
    await _team(shop)
    assert (await shop.ok("here", "GET", f"/hr/attendance?month={MONTH}"))["closed"] is False
    await _pay(shop, shop.who["كريم سيد"])
    for step in ("submit", "approve"):
        await shop.ok("boss", "POST", f"/hr/payroll/period/{step}?month={MONTH}")
    for by in ("here", "boss"):
        assert (await shop.ok(by, "GET", f"/hr/attendance?month={MONTH}"))["closed"] is True
        assert (await _record(shop, by, "كريم سيد", 10)).status_code == 409
    assert "10 فبراير" in await _report(shop, "here")
    assert (await shop.ok("here", "GET", "/hr/attendance?month=2025-03"))["closed"] is False


async def test_a_shop_of_one_branch_sees_none_of_it(shop):  # noqa: F811
    await _sql("UPDATE tenants SET active_modules = (active_modules - 'hr') || '[\"hr\"]'::jsonb WHERE id = :t", t=shop.tid)
    await shop.hire("clerk", grants=["attendance"])
    shop.who = {"منى": (await shop.ok("boss", "POST", "/hr/employees", {"name": "منى", "user_id": shop.ids["clerk"]}))["id"]}
    assert (await _record(shop, "clerk", "منى", 10)).status_code == 200
    [day] = (await shop.ok("clerk", "GET", f"/hr/attendance?month={MONTH}"))["items"]
    assert (day["branch"], day["own"]) == (None, False)
    assert (await shop.ok("boss", "GET", "/hr/employees/accounts"))["branches"] == []
    assert (await shop.ok("boss", "GET", "/hr/employees"))["without_branch"] == 0


async def test_the_page_is_in_the_menu_of_whoever_records_attendance_while_the_shop_does(shop):  # noqa: F811
    await _team(shop)
    await shop.hire("supervisor", "manager")
    await shop.hire("clerk", grants=["attendance"])

    async def menu(who):
        shown = await shop.ok(who, "GET", "/settings/screens")
        return {i["path"] for g in shown["menu"] for i in g["items"]} & {"/hr", "/hr/payroll"}

    assert {who: await menu(who) for who in ("boss", "here", "supervisor", "clerk")} == {
        "boss": {"/hr", "/hr/payroll"}, "here": {"/hr"}, "supervisor": {"/hr"}, "clerk": {"/hr"}}
    await shop.ok("boss", "PUT", "/settings/values", {"values": {"hr.records_attendance": "no"}})
    assert {who: await menu(who) for who in ("boss", "here", "clerk")} == {"boss": {"/hr", "/hr/payroll"}, "here": set(), "clerk": set()}
    rights = {p["id"]: p for p in await shop.ok("boss", "GET", "/authz/access/permissions")}
    assert rights["attendance"]["installed"] is False and rights["attendance"]["about"] and not rights["attendance"]["company"]


async def test_a_move_starts_on_its_day_and_can_be_put_right(shop):  # noqa: F811
    await _team(shop)
    karim, third = shop.who["كريم سيد"], await _branch(shop, "المهندسين")

    async def put(**changes):
        await shop.ok("boss", "PUT", f"/hr/employees/{karim}", changes)
        kept = await _rows(shop.tid, f"SELECT from_day, warehouse_id FROM hr_employee_branches WHERE tenant_id = :t AND employee_id = '{karim}' ORDER BY from_day NULLS FIRST")
        return [(d.day if d else None, {shop.wh: 1, shop.other: 2, third: 3}.get(str(w))) for d, w in kept]

    assert await put(name="كريم سيد") == [(None, 1)], "saving something else moves nobody"
    assert await put(branch_id=shop.wh, branch_from=_on(3)) == [(None, 1)], "their first branch holds from the start"
    assert await put(branch_id=shop.other, branch_from=_on(15)) == [(None, 1), (15, 2)]
    assert await put(branch_id=shop.other, branch_from=_on(18)) == [(None, 1), (18, 2)] and await put(branch_id=shop.other, branch_from=_on(12)) == [(None, 1), (12, 2)]
    assert await put(branch_id=third, branch_from=_on(20)) == [(None, 1), (12, 2), (20, 3)]
    assert await put(branch_id=None, branch_from=_on(14)) == [(None, 1), (12, 2), (14, None)]
    assert await put(branch_id=shop.wh, branch_from=_on(12)) == [(None, 1)], "back where they were: they never left"
    [now] = (await shop.ok("boss", "GET", "/hr/employees?q=101"))["items"]
    assert (now["branch_id"], now["branch_from"], now["branch_before"]) == (shop.wh, None, None)
    assert await put(branch_id=shop.other) == [(None, 1), (clock.today().day, 2)]
    [now] = (await shop.ok("boss", "GET", "/hr/employees?q=101"))["items"]
    assert (now["branch_name"], now["branch_from"], now["branch_before"] is not None) == ("المعادي", clock.today().isoformat(), True)
    r = await shop.ask("boss", "PUT", f"/hr/employees/{karim}", {"branch_id": str(uuid.uuid4())})
    assert (r.status_code, r.json()["field"]) == (404, "branch_id")

    listed = await shop.ok("boss", "GET", "/hr/employees?no_branch=true")
    assert ([e["name"] for e in listed["items"]], listed["without_branch"]) == (["سامي"], 1)
    log = (await shop.ok("boss", "GET", "/hr/audit-log?entity_type=employee"))["items"]
    assert any((d["details"] or {}).get("branch") == {"from": now["branch_before"], "to": "المعادي"} for d in log)


async def test_the_migration_gives_the_right_and_the_branch_to_whom_it_should(shop):  # noqa: F811
    await _team(shop)
    await shop.hire("everywhere")
    await shop.hire("two")
    await shop.ok("boss", "PUT", f"/users/{shop.ids['two']}/warehouses", {"warehouse_ids": [shop.wh, shop.other]})
    await shop.hire("one")
    await shop.ok("boss", "PUT", f"/users/{shop.ids['one']}/warehouses", {"warehouse_ids": [shop.other]})
    await _sql("UPDATE users SET all_branches = true WHERE id = :u", u=uuid.UUID(shop.ids["everywhere"]))
    linked = {n: (await shop.ok("boss", "POST", "/hr/employees", {"name": n, "user_id": shop.ids[n]}))["id"] for n in ("everywhere", "two", "one")}
    await shop.hire("payroll", grants=["payroll"])
    await shop.hire("seller", grants=["pos"])
    await _sql("DELETE FROM hr_employee_branches WHERE tenant_id = :t", t=shop.tid)

    statement = (CORE / "activities/general/modules/hr/migrations/20270101_01_branch_of_an_employee.sql").read_text(encoding="utf-8")
    fill = statement[statement.index("INSERT INTO"):]
    for part in (p.strip() for p in re.sub("--.*", "", fill).split(";")):
        if part:
            await _sql(part.replace(":", r"\:"))
    placed = {str(e): (str(w), d) for e, w, d in await _rows(shop.tid, "SELECT employee_id, warehouse_id, from_day FROM hr_employee_branches WHERE tenant_id = :t")}
    assert placed == {linked["one"]: (shop.other, None), shop.who["منى السيد"]: (shop.wh, None)}
    grants = {n: g for n, g in await _rows(shop.tid, "SELECT name, grants FROM sys_roles WHERE tenant_id = :t")}
    assert "attendance" in grants["دور payroll"] and "attendance" not in grants["دور seller"]
    await shop.ok("boss", "GET", f"/hr/attendance?month={MONTH}")
    assert (await _work(shop, "payroll"))["all_branches"] in (True, False)


def test_the_branch_on_a_day():
    a, b = uuid.uuid4(), uuid.uuid4()
    of = [employee_branches.Move(date(2025, 2, 15), b), employee_branches.Move(None, a)]
    assert [employee_branches.branch_on(of, date(2025, 2, d)) for d in (1, 14, 15, 28)] == [a, a, b, b] and employee_branches.branch_on([], date(2025, 2, 1)) is None
