"""A clinic in two branches: a visit is in one of them, and its bill, its medicine and its cash go there. All of it
used to go to the workspace's oldest branch, wherever the patient was."""
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import text

from app.activities.general.modules.pos import service as pos
from app.db.base import AsyncSessionLocal
from tests.test_clinic_patient_access import (  # noqa: F401
    _book_as, _client, _encounter, _env, _lab, _medicine, _next_slot, _patient, _rx, _sql, cleanup_db_connections, pytestmark,
)
from tests.test_route_security_sweep import _all_modules_on, _user
from tests.test_sale_lock_order import _cross

DESK = ["clinic:view", "clinic:manage", "clinic:billing", "clinic:dispense", "shifts"]
MIGRATION = Path(__file__).parents[3] / "core/backend/app/activities/healthcare/modules/clinic/migrations/20261229_01_visits_keep_their_branch.sql"


async def _branch(env, name: str, year: int) -> str:
    branch = str(uuid.uuid4())
    await _sql("INSERT INTO warehouses (id, tenant_id, code, name, warehouse_type, is_active, created_at) VALUES (:i, :t, :c, :n, 'showroom', true, :at)",
               i=branch, t=env["tenant_id"], c=branch[:8], n=name, at=datetime(year, 1, 1, tzinfo=UTC))
    return branch


async def _works_in(env, user_id, branch: str) -> None:
    await _sql("INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=user_id, w=branch)


async def _two_branches(c):
    """«الدقي» is the older. A desk in each, a doctor in «الدقي», and the manager, who reaches both."""
    env = await _env()
    await _all_modules_on(uuid.UUID(env["tenant_id"]))
    env["old"], env["new"] = await _branch(env, "الدقي", 2024), await _branch(env, "المعادي", 2026)
    for desk, branch in (("desk_old", "old"), ("desk_new", "new")):
        env["h"][desk] = await _user(uuid.UUID(env["tenant_id"]), "cashier", DESK)
        me = (await c.get("/auth/me", headers=env["h"][desk])).json()["id"]
        await _works_in(env, me, env[branch])
    await _works_in(env, env["users"]["doc_a"].id, env["old"])
    return env


async def _booked(c, env, actor: str, doctor: str = "doc_a", **named) -> dict:
    pid = await _patient(c, env, "منى حسن")
    r = await c.post("/clinic/appointments", headers=env["h"][actor], json={
        "patient_id": pid, "doctor_user_id": str(env["users"][doctor].id), "department": "باطنة",
        "appointment_date": "2026-11-14", "time_slot": _next_slot(), "consultation_fee": 250, **named})
    assert r.status_code == 200, r.text
    return r.json()


async def _ok(call):
    r = await call
    assert r.status_code < 300, r.text
    return r.json() if r.content else None


async def _ids(c, path: str, headers, **params) -> set[str]:
    out = await _ok(c.get(path, headers=headers, params=params))
    return {x["id"] for x in (out["items"] if isinstance(out, dict) else out)}


async def test_the_bill_and_the_cash_are_the_visits_branchs():
    async with _client() as c:
        env = await _two_branches(c)
        desk = env["h"]["desk_new"]
        shift = await _ok(c.post("/shifts/open", headers=desk, json={"warehouse_id": env["new"], "initial_amount": "100"}))
        visit = await _booked(c, env, "desk_new")
        assert visit["warehouse_id"] == env["new"]  # the only branch they work in: nobody asks
        bill = await _ok(c.post(f"/clinic/appointments/{visit['id']}/bill", headers=desk, json={}))
        assert bill["warehouse_id"] == env["new"]
        paid = await _ok(c.post(f"/clinic/invoices/{bill['id']}/pay", headers=desk, json={"amount": bill["patient_amount"], "payment_method": "cash"}))
        sale, = await _sql("SELECT warehouse_id, shift_id FROM sales WHERE id = :s", s=paid["sale_id"])
        assert (str(sale.warehouse_id), str(sale.shift_id)) == (env["new"], shift["id"])
        cash, = await _sql("SELECT amount FROM drawer_transactions WHERE shift_id = :s AND ref_id = :r", s=shift["id"], r=paid["sale_id"])
        assert float(cash.amount) == bill["patient_amount"]


async def test_reception_never_puts_money_in_another_branchs_account():
    async with _client() as c:
        env = await _two_branches(c)
        desk, tid = env["h"]["desk_new"], env["tenant_id"]
        safes = {b: str(uuid.uuid4()) for b in ("old", "new")}
        for b, i in safes.items():
            await _sql("INSERT INTO safes (id, tenant_id, name, safe_type, balance, is_active, warehouse_id) VALUES (:i, :t, :n, 'permanent', 0, true, :b)",
                       i=i, t=tid, n=f"خزنة {b}", b=env[b])
        visit = await _booked(c, env, "desk_new")
        refused = await c.post(f"/clinic/day/{visit['id']}/collect", headers=desk, json={"amount": 100, "safe_id": safes["old"]})
        assert refused.status_code == 403 and refused.json()["code"] == "account_elsewhere"
        bill = await _ok(c.post(f"/clinic/appointments/{visit['id']}/bill", headers=desk, json={}))
        refused = await c.post(f"/clinic/invoices/{bill['id']}/pay", headers=desk, json={"amount": 100, "safe_id": safes["old"]})
        assert refused.status_code == 403 and refused.json()["code"] == "account_elsewhere"
        await _ok(c.post(f"/clinic/day/{visit['id']}/collect", headers=desk, json={"amount": 100, "safe_id": safes["new"]}))
        held = {str(r.id): float(r.balance) for r in await _sql("SELECT id, balance FROM safes WHERE tenant_id = :t AND warehouse_id IS NOT NULL", t=tid)}
        assert held == {safes["old"]: 0, safes["new"]: 100}


async def test_reception_takes_money_into_the_visits_branch_or_where_it_says():
    async with _client() as c:
        env = await _two_branches(c)
        desk, tid = env["h"]["desk_old"], env["tenant_id"]
        me = (await _ok(c.get("/auth/me", headers=desk)))["id"]
        await _works_in(env, me, env["new"])  # one person, two branches, and a drawer open in the older only
        older = await _ok(c.post("/shifts/open", headers=desk, json={"warehouse_id": env["old"], "initial_amount": "0"}))
        visit = await _booked(c, env, "desk_old", warehouse_id=env["new"])
        take = lambda **body: c.post(f"/clinic/day/{visit['id']}/collect", headers=desk, json=body)  # noqa: E731
        told = lambda: c.get("/clinic/drawer", headers=desk, params={"warehouse_id": env["new"]})  # noqa: E731
        assert await _ok(told()) == {"branch": "المعادي", "open": False}
        refused = await take(amount=100)
        assert refused.status_code == 400 and "المعادي" in refused.json()["detail"]
        for table in ("sales", "clinic_invoices", "drawer_transactions"):
            assert (await _sql(f"SELECT count(*) FROM {table} WHERE tenant_id = :t", t=tid))[0][0] == 0, table

        safe, bank, wallet = (str(uuid.uuid4()) for _ in range(3))
        for i, name, kind in ((safe, "الخزنة", "permanent"), (bank, "بنك مصر", "bank")):
            await _sql("INSERT INTO safes (id, tenant_id, name, safe_type, balance, is_active) VALUES (:i, :t, :n, :k, 0, true)", i=i, t=tid, n=name, k=kind)
        await _sql("INSERT INTO payment_wallets (id, tenant_id, name, type, balance, is_active) VALUES (:i, :t, 'فودافون كاش', 'vodafone', 0, true)", i=wallet, t=tid)
        assert (await take(amount=100, safe_id=safe, wallet_id=wallet)).status_code == 400  # one place, not two
        assert (await _ok(take(amount=100, safe_id=safe)))["left"] == "150.00"
        newer = await _ok(c.post("/shifts/open", headers=desk, json={"warehouse_id": env["new"], "initial_amount": "0"}))
        assert await _ok(told()) == {"branch": "المعادي", "open": True}
        assert (await _ok(take(amount=100)))["left"] == "50.00"
        assert (await _ok(take(amount=30, safe_id=bank)))["left"] == "20.00"  # a card, while the drawer is open
        assert (await _ok(take(amount=20, wallet_id=wallet)))["left"] == "0.00"

        assert [float((await _sql(f"SELECT balance FROM {t} WHERE id = :i", i=i))[0][0]) for t, i in (("safes", safe), ("safes", bank), ("payment_wallets", wallet))] == [100, 30, 20]
        old, new = [await _ok(c.get(f"/shifts/{s['id']}/summary", headers=desk)) for s in (older, newer)]
        assert [float(s["expected_balance"]) for s in (old, new)] == [0, 100]  # only the cash is counted in the drawer
        assert {p["method"]: float(p["total"]) for p in new["payment_breakdown"] if p["method"] != "cash"} == {"bank": 30, "wallet": 20}
        [sale] = await _sql("SELECT id, warehouse_id, paid_amount FROM sales WHERE tenant_id = :t", t=tid)
        assert (str(sale.warehouse_id), float(sale.paid_amount)) == (env["new"], 250)
        lines = await _sql("SELECT method, amount, safe_id, wallet_id FROM sale_payments WHERE sale_id = :s ORDER BY created_at", s=sale.id)
        assert [(m, float(a), s and str(s), w and str(w)) for m, a, s, w in lines] == [("cash", 100, safe, None), ("cash", 100, None, None), ("bank", 30, bank, None), ("wallet", 20, None, wallet)]
        logged = await _sql("SELECT DISTINCT branch_id FROM audit_log WHERE tenant_id = :t AND action_type = 'pay_invoice'", t=tid)
        assert [str(b) for b, in logged] == [env["new"]]


async def test_a_shift_being_closed_is_given_no_money_from_a_visit(monkeypatch):
    async with _client() as c:
        env = await _two_branches(c)
        desk, said = env["h"]["desk_new"], {}
        shift = await _ok(c.post("/shifts/open", headers=desk, json={"warehouse_id": env["new"], "initial_amount": "0"}))
        visit = await _booked(c, env, "desk_new")

        async def ask(name: str, request) -> None:
            said[name] = await request

        await _cross(monkeypatch, pos, "compute_summary",  # the drawer is counted, and its shift not closed yet
                     ask("close", c.post(f"/shifts/{shift['id']}/close", headers=desk, json={"closing_balance": "0"})),
                     ask("pay", c.post(f"/clinic/day/{visit['id']}/collect", headers=desk, json={"amount": 100})))
        assert said["close"].status_code == 200, said["close"].text
        assert said["pay"].status_code == 400 and "مفيش وردية مفتوحة" in said["pay"].json()["detail"], said["pay"].text
        assert (await _sql("SELECT count(*) FROM sales WHERE tenant_id = :t", t=env["tenant_id"]))[0][0] == 0


async def test_a_finished_visits_own_bill_is_in_its_branch_too():
    async with _client() as c:
        env = await _two_branches(c)
        visit = await _booked(c, env, "desk_new")
        await _ok(c.post(f"/clinic/appointments/{visit['id']}/status", headers=env["h"]["desk_new"], json={"status": "completed"}))
        bill, = await _sql("SELECT warehouse_id FROM clinic_invoices WHERE appointment_id = :a", a=visit["id"])
        assert str(bill.warehouse_id) == env["new"]


async def test_a_tests_bill_is_in_the_branch_that_asked_whichever_lab_does_it():
    async with _client() as c:
        env = await _two_branches(c)
        pid = await _patient(c, env, "منى")
        order = await _ok(c.post("/clinic/lab-orders", headers=env["h"]["manager"], json={**_lab(pid), "warehouse_id": env["new"]}))
        await _works_in(env, env["users"]["lab"].id, env["old"])
        assert order["id"] in await _ids(c, "/clinic/lab-orders", env["h"]["lab"])
        await _ok(c.post(f"/clinic/lab-orders/{order['id']}/result", headers=env["h"]["lab"], json={"result_value": "12.75"}))
        bill, = await _sql("SELECT warehouse_id FROM clinic_invoices WHERE encounter_ref = :o", o=order["order_ref"])
        assert str(bill.warehouse_id) == env["new"]
        await _on_record(env, "clinic_lab_order", 2, "12.75", _lab(pid)["test_name"])


async def _on_record(env, entity: str, count: int, *medical: str) -> None:
    """The audit trail names the branch and the record, and nothing of what was found or given: an admin who treats nobody reads it."""
    rows = await _sql("SELECT branch_id, concat(details, reason) AS said FROM audit_log WHERE tenant_id = :t AND entity_type = :e",
                      t=env["tenant_id"], e=entity)
    assert [str(r.branch_id) for r in rows] == [env["new"]] * count
    assert not [r.said for r in rows if any(word in r.said for word in medical)]


async def test_the_medicine_leaves_the_visits_branch():
    async with _client() as c:
        env = await _two_branches(c)
        await _medicine(env)
        product = (await _sql("SELECT id FROM products WHERE tenant_id = :t", t=env["tenant_id"]))[0].id
        for branch in ("old", "new"):
            await _ok(c.post("/stock/movements", headers=env["h"]["manager"], json={
                "product_id": str(product), "warehouse_id": env[branch], "movement_type": "opening_stock", "qty": "10", "unit_cost": "5"}))
        pid = await _patient(c, env, "منى")
        rx = await _ok(c.post("/clinic/prescriptions", headers=env["h"]["manager"], json={**_rx(pid), "warehouse_id": env["new"]}))
        # The other branch's desk neither sees it waiting nor dispenses it.
        assert rx["id"] not in await _ids(c, "/clinic/prescriptions", env["h"]["desk_old"])
        assert (await c.post(f"/clinic/prescriptions/{rx['id']}/dispense", headers=env["h"]["desk_old"], json={})).status_code == 404
        assert rx["id"] in await _ids(c, "/clinic/prescriptions", env["h"]["desk_new"])
        await _ok(c.post(f"/clinic/prescriptions/{rx['id']}/dispense", headers=env["h"]["desk_new"], json={"quantity": 3}))
        left = {str(r.warehouse_id): float(r.qty) for r in await _sql(
            "SELECT warehouse_id, qty FROM stock_balances WHERE product_id = :p", p=product)}
        assert left == {env["old"]: 10, env["new"]: 7}
        bill, = await _sql("SELECT warehouse_id FROM clinic_invoices WHERE tenant_id = :t", t=env["tenant_id"])
        assert str(bill.warehouse_id) == env["new"]
        await _on_record(env, "clinic_prescription", 2, _rx(pid)["medication_name"])


async def test_a_desk_sees_and_changes_its_own_branch_and_the_patients_file_is_shared():
    async with _client() as c:
        env = await _two_branches(c)
        here, there = env["h"]["desk_old"], env["h"]["desk_new"]
        visit = await _booked(c, env, "desk_new", doctor="doc_b")
        bill = await _ok(c.post(f"/clinic/appointments/{visit['id']}/bill", headers=there, json={}))
        for path, record in (("/clinic/appointments", visit), ("/clinic/invoices", bill)):
            assert record["id"] in await _ids(c, path, there)
            assert record["id"] not in await _ids(c, path, here)
            assert record["id"] in await _ids(c, path, env["h"]["manager"])
            assert record["id"] not in await _ids(c, path, env["h"]["manager"], warehouse_id=env["old"])
            assert (await c.get(path, headers=here, params={"warehouse_id": env["new"]})).status_code == 403
        assert (await c.post(f"/clinic/appointments/{visit['id']}/cancel", headers=here, json={"reason": "سافر"})).status_code == 404
        assert (await c.post(f"/clinic/invoices/{bill['id']}/pay", headers=here, json={"amount": 1})).status_code == 404
        assert (await _ok(c.get("/clinic/summary", headers=here)))["total_revenue_billed"] == 0
        assert visit["patient_id"] in await _ids(c, "/clinic/patients", here)
        # The doctor of a visit has it, and finishes it, in a branch they aren't on.
        doctor = env["h"]["doc_b"]
        assert visit["id"] in await _ids(c, "/clinic/appointments", doctor)
        await _ok(c.post(f"/clinic/appointments/{visit['id']}/status", headers=doctor, json={"status": "completed"}))


async def test_someone_in_every_branch_says_which():
    async with _client() as c:
        env = await _two_branches(c)
        manager = env["h"]["manager"]
        pid = await _patient(c, env, "منى")
        r = await _book_as(c, env, pid, "doc_a", "manager")
        assert r.status_code == 400 and "اختار الفرع" in r.json()["detail"]
        visit = await _booked(c, env, "manager", warehouse_id=env["new"])
        assert visit["warehouse_id"] == env["new"]
        # A file is never refused for it: what isn't known is left empty.
        seen = await _ok(c.post("/clinic/encounters", headers=manager, json=_encounter(pid)))
        assert seen["warehouse_id"] is None


async def test_what_is_from_before_branches_is_found_and_takes_the_branch_it_is_finished_in():
    async with _client() as c:
        env = await _two_branches(c)
        manager = env["h"]["manager"]
        visit = await _booked(c, env, "desk_new", doctor="doc_b")
        await _sql("UPDATE clinic_appointments SET warehouse_id = NULL WHERE tenant_id = :t", t=env["tenant_id"])
        assert visit["id"] in await _ids(c, "/clinic/appointments", manager, warehouse_id=env["old"])
        assert visit["id"] not in await _ids(c, "/clinic/appointments", env["h"]["desk_old"])
        bill = await _ok(c.post(f"/clinic/appointments/{visit['id']}/bill", headers=manager, json={}))
        assert bill["warehouse_id"] is None
        pay = f"/clinic/invoices/{bill['id']}/pay"
        refused = await c.post(pay, headers=manager, json={"amount": 50})
        assert refused.status_code == 400 and "اختار الفرع" in refused.json()["detail"]
        await _ok(c.post("/shifts/open", headers=manager, json={"warehouse_id": env["new"], "initial_amount": "0"}))
        paid = await _ok(c.post(pay, headers=manager, json={"amount": 50, "warehouse_id": env["new"]}))
        assert paid["warehouse_id"] == env["new"]
        await _ok(c.post(pay, headers=manager, json={"amount": 50, "warehouse_id": env["old"]}))  # it keeps the first
        assert [str(r.warehouse_id) for r in await _sql("SELECT warehouse_id FROM sales WHERE id = :s", s=paid["sale_id"])] == [env["new"]]


async def test_nobody_has_to_be_added_to_a_clinics_only_branch():
    async with _client() as c:
        env = await _env()
        only = await _branch(env, "الدقي", 2024)
        assert (await _booked(c, env, "reception", warehouse_id=only))["warehouse_id"] == only
        # With a second one, she is told which branch she isn't in.
        await _branch(env, "المعادي", 2026)
        pid = await _patient(c, env, "منى")
        refused = await c.post("/clinic/appointments", headers=env["h"]["reception"], json={
            "patient_id": pid, "doctor_user_id": str(env["users"]["doc_a"].id), "department": "باطنة", "appointment_date": "2026-11-14",
            "time_slot": _next_slot(), "consultation_fee": 250, "warehouse_id": only})
        assert refused.status_code == 403 and "الدقي" in refused.json()["detail"]


@pytest.mark.parametrize("branches", [1, 2])
async def test_the_migration_fills_only_what_is_known(branches):
    async with _client() as c:
        env = await _env()
        only = await _branch(env, "الدقي", 2024)
        visit = await _booked(c, env, "reception")
        if branches == 2:
            await _branch(env, "المعادي", 2026)
        await _sql("UPDATE clinic_appointments SET warehouse_id = NULL WHERE tenant_id = :t", t=env["tenant_id"])
        async with AsyncSessionLocal() as s:
            await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await (await (await s.connection()).get_raw_connection()).driver_connection.execute(MIGRATION.read_text(encoding="utf-8"))
            await s.commit()
        now, = await _sql("SELECT warehouse_id FROM clinic_appointments WHERE id = :i", i=visit["id"])
        assert now.warehouse_id == (uuid.UUID(only) if branches == 1 else None)
