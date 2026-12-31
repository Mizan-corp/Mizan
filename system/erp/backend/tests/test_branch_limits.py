"""A user limited to some branches neither reads nor changes another branch's records, through any
address. The shop has two branches with the same records in each; the users hold their role's standard
permissions and work in the first only, the manager with everything a role can hold."""
import os
import uuid
from datetime import timedelta

import pytest

from app.platform.tenancy import clock
from app.platform.tenancy.context import current_tenant_id
from tests.test_ready_sales_pos import _env, _sql
from tests.test_route_security_sweep import _all_modules_on, _client, _user

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def _connections():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _ok(call):
    r = await call
    assert r.status_code < 300, r.text
    return r.json() if r.content else None


async def _records(c, env, boss, wh: str) -> dict:
    """One of each record in a branch, and what an answer that shows them would hold."""
    branch, product, tid = str(env[wh]), str(env["product"]), env["tid"]
    clerk = await _user(tid, "cashier")
    clerk_id = (await _ok(c.get("/auth/me", headers=clerk)))["id"]
    await _ok(c.put(f"/users/{clerk_id}/warehouses", headers=boss, json={"warehouse_ids": [branch]}))
    if wh != "wh":
        await _ok(c.post("/stock/movements", headers=boss, json={"product_id": product, "warehouse_id": branch, "movement_type": "opening_stock", "qty": "20", "unit_cost": "60"}))
    shift = await _ok(c.post("/shifts/open", headers=clerk, json={"warehouse_id": branch, "initial_amount": "100"}))
    sale = await _ok(c.post("/sales", headers=clerk, json={"warehouse_id": branch, "shift_id": shift["id"], "payment_method": "cash",
                                                          "items": [{"product_id": product, "qty": "1", "unit_price": "100"}]}))
    order = {"warehouse_id": branch, "supplier_id": env["supplier"], "items": [{"product_id": product, "qty": "4", "unit_cost": "61"}]}
    draft, bought = await _ok(c.post("/purchases", headers=boss, json=order)), await _ok(c.post("/purchases", headers=boss, json=order))
    await _ok(c.post(f"/purchases/{bought['id']}/receive", headers=boss, json={"items": [{"product_id": product, "qty_received": "4"}]}))
    moved = await _ok(c.post("/stock/movements", headers=boss, json={"product_id": product, "warehouse_id": branch, "movement_type": "damage", "qty": "1", "note": "كسر"}))
    asked = await _ok(c.post("/operations/stock-request", headers=boss, json={"from_warehouse_id": str(env["wh3"]), "to_warehouse_id": branch,
                                                                              "items": [{"product_id": product, "qty": "1"}]}))
    sent = await _ok(c.post("/operations/dispatch", headers=boss, json={"from_warehouse_id": branch, "to_warehouse_id": str(env["wh3"]),
                                                                        "items": [{"product_id": product, "qty": "1"}]}))
    entry = await _ok(c.post("/accounting/drafts", headers=boss, json={"date": clock.today().isoformat(), "memo": f"entry {wh}", "warehouse_id": branch, "lines": []}))
    lot, rx, log = (str(uuid.uuid4()) for _ in range(3))
    await _sql(env, "INSERT INTO batches_lots (id, tenant_id, product_id, warehouse_id, batch_number, expiry_date, qty, status) VALUES (:i, :t, :p, :w, :n, :e, 5, 'active')",
               i=lot, t=tid, p=env["product"], w=env[wh], n=f"LOT-{wh}", e=clock.today() + timedelta(days=20))
    await _sql(env, "INSERT INTO pharmacy_prescriptions (id, tenant_id, rx_number, patient_name, doctor_name, copay_percentage, total_amount, patient_paid, insurance_covered, status, sale_id) VALUES (:i, :t, :n, 'مريض', 'طبيب', 0, 9, 9, 0, 'dispensed', :s)",
               i=rx, t=tid, n=f"RX-{wh}", s=sale["id"])
    await _sql(env, "INSERT INTO pharmacy_controlled_logs (id, tenant_id, product_id, sale_id, batch_number, patient_name, patient_national_id, prescriber_doctor, quantity, transaction_type) VALUES (:i, :t, :p, :s, :n, 'مريض', '1', 'طبيب', 1, 'dispense')",
               i=log, t=tid, p=env["product"], s=sale["id"], n=f"LOT-{wh}")
    papers = {str(i): n for i, n in await _sql(env, "SELECT id, doc_number FROM archived_documents WHERE tenant_id = :t AND ref_id = ANY(:r)",
                                              t=tid, r=[uuid.UUID(x) for x in (sale["id"], bought["id"])])}
    return {"shift": shift["id"], "sale": sale["id"], "draft": draft["id"], "bought": bought["id"], "movement": moved["id"], "lot": lot, "rx": rx, "log": log,
            "asked": asked["id"], "sent": sent["id"], "sent_number": sent["doc_number"], "entry": entry["id"], "paper": next(iter(papers)), "order": bought["po_number"], "branch": branch,
            "marks": {shift["id"], sale["id"], sale["invoice_number"], draft["id"], bought["id"], draft["po_number"], bought["po_number"], moved["id"], lot, rx, log,
                      asked["id"], asked["doc_number"], sent["id"], sent["doc_number"], entry["id"], *papers, *papers.values()}}


# A limited accountant: keeps the journal, doesn't answer for the company's figures.
BOOKKEEPER = ["accounting:view", "accounting:journal", "archive"]


async def _shop(c):
    env = await _env()
    await _all_modules_on(env["tid"])
    boss = await _user(env["tid"], "admin")
    env["supplier"] = (await _ok(c.post("/suppliers", headers=boss, json={"name": "المورد", "phone": "01012345678"})))["id"]
    await _ok(c.post("/stock/movements", headers=boss, json={"product_id": str(env["product"]), "warehouse_id": str(env["wh3"]), "movement_type": "opening_stock", "qty": "20", "unit_cost": "60"}))
    here, there = await _records(c, env, boss, "wh"), await _records(c, env, boss, "wh2")
    people = {"bookkeeper": await _user(env["tid"], "cashier", BOOKKEEPER), "setup": await _user(env["tid"], "cashier", ["settings"]),
              **{role: await _user(env["tid"], role) for role in ("storekeeper", "cashier", "pharmacist", "accountant")},
              # Everything a role can hold, in the first branch: every address below is asked by them too.
              "manager": await _user(env["tid"], "admin")}
    for who in people.values():
        user_id = (await _ok(c.get("/auth/me", headers=who)))["id"]
        await _ok(c.put(f"/users/{user_id}/warehouses", headers=boss, json={"warehouse_ids": [str(env["wh"])]}))
        await _sql(env, "UPDATE users SET all_branches = false WHERE tenant_id = :t AND id = :u", t=env["tid"], u=uuid.UUID(user_id))
    return env, boss, people, here, there


async def _print(c, who, path):
    token = (await _ok(c.post("/auth/print-token", headers=who, json={})))
    return await c.get(path, params={"token": token.get("token") or token.get("print_token")})


# (who, address, what of his own branch the answer still holds)
LISTS = [
    ("storekeeper", "/purchases", "bought"),
    ("storekeeper", "/purchases/price-history/{product}", "bought"),
    ("storekeeper", "/stock/movements", "movement"),
    ("storekeeper", "/products/{product}/movements", "movement"),
    ("storekeeper", "/archive", "paper"),
    ("storekeeper", "/operations/", "asked"),
    ("storekeeper", "/modules/batches", "lot"),
    ("storekeeper", "/modules/batches/expiring", "lot"),
    ("storekeeper", "/suppliers/{supplier}/ledger", "order"),
    ("pharmacist", "/pharmacy/batches", "lot"),
    ("pharmacist", "/pharmacy/prescriptions", "rx"),
    ("pharmacist", "/pharmacy/controlled", "log"),
    ("cashier", "/shifts", "shift"),
    ("cashier", "/sales", "sale"),
    ("bookkeeper", "/accounting/drafts", "entry"),
    ("bookkeeper", "/archive", "paper"),
]
NEW_ENTRY = {"date": clock.today().isoformat(), "memo": "x", "lines": []}
# (who, method, address, body, what his own branch's answers: None when nothing is asked there)
ONE = [
    ("storekeeper", "GET", "/purchases/{bought}", None, 200),
    ("storekeeper", "GET", "/purchases/{bought}/returns", None, 200),
    ("storekeeper", "POST", "/purchases/{bought}/upload-invoice", "file", 200),
    ("storekeeper", "DELETE", "/purchases/{bought}/invoice-image", None, 204),
    ("storekeeper", "PUT", "/purchases/{draft}", {"notes": "x"}, 200),
    ("storekeeper", "POST", "/purchases/{draft}/cancel", None, 200),
    ("storekeeper", "GET", "/archive/{paper}", None, 200),
    ("storekeeper", "DELETE", "/archive/{paper}", None, 400),  # a record's paper is never deleted
    ("storekeeper", "PRINT", "/print/archive/{paper}", None, 200),
    ("storekeeper", "PRINT", "/print/dispatch/{sent_number}", None, 200),
    ("storekeeper", "PRINT", "/print/purchase/{bought}", None, 200),
    ("storekeeper", "GET", "/modules/batches/{lot}/trace", None, 200),
    ("storekeeper", "POST", "/modules/batches/{lot}/status", {"status": "quarantined"}, 200),
    ("storekeeper", "POST", "/operations/stock-requests/{asked}/cancel", None, None),
    ("cashier", "GET", "/shifts/{shift}/summary", None, None),
    ("cashier", "GET", "/sales/{sale}", None, 200),
    ("cashier", "PRINT", "/print/sale/{sale}", None, 200),
    ("bookkeeper", "GET", "/accounting/drafts/{entry}", None, 200),
    ("bookkeeper", "PUT", "/accounting/drafts/{entry}", NEW_ENTRY, 200),
    ("bookkeeper", "POST", "/accounting/drafts/{entry}/post", None, None),
    ("bookkeeper", "DELETE", "/accounting/drafts/{entry}", None, 204),
]
# Asking for a branch by name: the branches are no secret, so it is refused as such.
NAMED = [
    ("setup", "DELETE", "/stock/movements?warehouse_id={branch}", None),
    ("storekeeper", "GET", "/stock/movements?warehouse_id={branch}", None),
    ("storekeeper", "GET", "/modules/batches?warehouse_id={branch}", None),
    ("storekeeper", "GET", "/modules/batches/expiring?warehouse_id={branch}", None),
    ("cashier", "GET", "/shifts?warehouse_id={branch}", None),
    ("bookkeeper", "POST", "/accounting/drafts", {**NEW_ENTRY, "warehouse_id": "{branch}"}),
]


async def _ask(c, who, method, url, body):
    if method == "PRINT":
        return await _print(c, who, url)
    kw = {"files": {"file": ("a.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")}} if body == "file" else {"json": body} if body else {}
    return await c.request(method, url, headers=who, **kw)


async def test_a_list_holds_only_the_users_branches():
    async with _client() as c:
        env, boss, people, here, there = await _shop(c)
        wrong = []
        for who, path, own in [(who, path, own) for asked, path, own in LISTS for who in (asked, "manager")]:
            path = path.format(product=env["product"], supplier=env["supplier"])
            r = await c.get(path, headers=people[who])
            if r.status_code != 200:
                wrong.append(f"{path}: {r.status_code} {r.text[:120]}")
                continue
            if shown := [k for k, v in there.items() if k != "marks" and v in r.text] or [m for m in there["marks"] if m in r.text]:
                wrong.append(f"{path}: shows the other branch's {shown} to a {who}")
            if here[own] not in r.text:
                wrong.append(f"{path}: his own branch's is missing for a {who}")
            both = (await c.get(path, headers=boss)).text
            if not (here[own] in both and there[own] in both):
                wrong.append(f"{path}: the owner no longer sees both")
        assert not wrong, "\n" + "\n".join(wrong)


async def test_the_pharmacys_counts_match_its_lists():
    async with _client() as c:
        env, boss, people, here, there = await _shop(c)
        counts = [await _ok(c.get("/pharmacy/summary", headers=who)) for who in (people["pharmacist"], boss)]
        assert [(x["expiring_batches"], x["prescriptions_today"]) for x in counts] == [(1, 1), (2, 2)]


async def test_a_doctors_number_is_looked_for_in_every_branch():
    async with _client() as c:
        env, boss, people, here, there = await _shop(c)
        theirs = next(r for r in await _ok(c.get("/pharmacy/prescriptions", headers=boss)) if r["id"] == there["rx"])
        told = await _ok(c.get("/pharmacy/prescriptions/used", headers=people["cashier"], params={"number": theirs["rx_number"], "doctor": theirs["doctor_name"]}))
        assert told.keys() == {"invoice_number", "at"} and told["invoice_number"] == theirs["invoice_number"]


async def test_a_record_of_another_branch_answers_like_one_that_doesnt_exist():
    async with _client() as c:
        env, boss, people, here, there = await _shop(c)
        nothing = {k: str(uuid.uuid4()) for k in there if k != "marks"} | {"sent_number": "DSP-999999"}
        wrong = []
        for who, method, path, body, own in ONE:
            theirs = await _ask(c, people[who], method, path.format(**there), body)
            missing = await _ask(c, people[who], method, path.format(**nothing), body)
            if (theirs.status_code, theirs.text) != (404, missing.text) or missing.status_code != 404:
                wrong.append(f"{method} {path}: {theirs.status_code} {theirs.text[:90]} for a {who} of another branch, {missing.status_code} {missing.text[:90]} for none")
            missing, theirs = [await _ask(c, people["manager"], method, path.format(**x), body) for x in (nothing, there)]
            if (theirs.status_code, theirs.text) != (404, missing.text) or missing.status_code != 404:
                wrong.append(f"{method} {path}: {theirs.status_code} {theirs.text[:90]} for a manager of another branch, {missing.status_code} {missing.text[:90]} for none")
            if own and (r := await _ask(c, people[who], method, path.format(**here), body)).status_code != own:
                wrong.append(f"{method} {path}: {r.status_code} in his own branch: {r.text[:120]}")
        for who, method, path, body in NAMED:
            body = body and {k: v.format(**there) if isinstance(v, str) else v for k, v in body.items()}
            for asker in (who, "manager"):
                if (r := await _ask(c, people[asker], method, path.format(**there), body)).status_code != 403:
                    wrong.append(f"{method} {path}: {r.status_code} for a {asker} of another branch: {r.text[:90]}")
        assert not wrong, "\n" + "\n".join(wrong)


async def _give_every_branch(c, boss, who, every: bool = True) -> str:
    user_id = (await _ok(c.get("/auth/me", headers=who)))["id"]
    now = await _ok(c.get(f"/users/{user_id}/work", headers=boss))
    await _ok(c.put(f"/users/{user_id}/work", headers=boss, json={**{k: v for k, v in now.items() if k not in ("locked", "role_code")}, "all_branches": every}))
    return user_id


async def test_a_branchs_accountant_and_the_head_offices():
    """The same rights: in the branch they work in, or, with «كل الفروع», in every one. The mark is taken back in the end."""
    async with _client() as c:
        env, boss, people, here, there = await _shop(c)
        who = people["accountant"]
        lists = (("/purchases", "bought"), ("/archive", "paper"), ("/stock/movements", "movement"), ("/accounting/drafts", "entry"),
                 (f"/suppliers/{env['supplier']}/ledger", "order"))
        named = ("/products", "/inventory/stock/export", "/stock/valuation", "/reports/sales/by-cashier?from_date=2026-01-01&to_date=2026-01-31")

        async def reach() -> tuple[set, set, tuple]:
            shown = {path for path, own in lists if there[own] in (await c.get(path, headers=who)).text}
            asked = {path for path in named if (await c.get(path, params={"warehouse_id": there["branch"]} | dict(x.split("=") for x in path.partition("?")[2].split("&") if x), headers=who)).status_code == 200}
            place = next(w for w in await _ok(c.get("/stock/warehouses", headers=who)) if w["id"] == there["branch"])
            return shown, asked, (place["mine"], place["seen"])

        for path, own in lists:
            assert here[own] in (await c.get(path, headers=who)).text, path
        assert await reach() == (set(), set(), (False, False))
        assert (await c.post(f"/purchases/{there['draft']}/cancel", headers=who)).status_code == 404

        user_id = await _give_every_branch(c, boss, who)
        assert await reach() == ({p for p, _ in lists}, set(named), (True, True))
        assert next(u for u in await _ok(c.get("/users", headers=boss)) if u["id"] == user_id)["all_branches"] is True
        await _ok(c.post(f"/purchases/{there['draft']}/cancel", headers=who))
        await _give_every_branch(c, boss, who, False)
        assert await reach() == (set(), set(), (False, False))


async def test_a_branchs_money_is_run_there():
    """Its expenses and its journal, by who works in it. Another branch's, and the company's, are ones that aren't there."""
    async with _client() as c:
        env, boss, people, here, there = await _shop(c)
        who, day = people["accountant"], clock.today().isoformat()
        for branch, name in ((here["branch"], "mine"), (there["branch"], "theirs")):
            env[name] = (await _ok(c.post("/wallets", headers=boss, json={"name": name, "type": "vodafone", "warehouse_id": branch})))["id"]
        await _sql(env, "UPDATE payment_wallets SET balance = 1000 WHERE tenant_id = :t", t=env["tid"])
        new = {"amount": "50", "description": "نور", "date": day, "payment_method": "wallet"}
        mine, theirs, company, paid = [await _ok(c.post("/expenses", headers=boss, json={**new, "warehouse_id": b, "wallet_id": w})) for b, w in (
            (here["branch"], env["mine"]), (there["branch"], env["theirs"]), (None, str(env["wallet"])), (there["branch"], env["theirs"]))]
        await _ok(c.post(f"/expenses/{paid['id']}/approve", headers=boss, json={"approved": True}))
        listed = (await c.get("/expenses", headers=who)).text
        assert mine["id"] in listed and not any(x["id"] in listed for x in (theirs, company, paid))
        for x in (theirs, company, paid):
            for method, path, body in (("PUT", "", {"notes": "x"}), ("POST", "/approve", {"approved": True}), ("DELETE", "", None), ("POST", "/cancel", {"reason": "x"})):
                assert (await c.request(method, f"/expenses/{x['id']}{path}", headers=who, json=body)).status_code == 404, path
        naming = "انت مش مضاف على الفرع الثاني. اطلب من المدير يضيفك."
        assert await _refused(c.post("/expenses", headers=who, json={**new, "wallet_id": env["mine"], "warehouse_id": there["branch"]})) == naming
        assert await _refused(c.put(f"/expenses/{mine['id']}", headers=who, json={"warehouse_id": there["branch"]})) == naming
        await _ok(c.put(f"/expenses/{mine['id']}", headers=who, json={"notes": "x"}))
        await _ok(c.post(f"/expenses/{mine['id']}/approve", headers=who, json={"approved": True}))
        await _ok(c.post(f"/expenses/{mine['id']}/cancel", headers=who, json={"reason": "x"}))

        # The journal: another branch's draft isn't there; naming that branch, or its money, is refused by name.
        assert await _refused(c.post("/accounting/drafts", headers=who, json={**NEW_ENTRY, "warehouse_id": there["branch"]})) == naming
        await _ok(c.put(f"/accounting/drafts/{here['entry']}", headers=who, json={**NEW_ENTRY, "warehouse_id": here["branch"]}))

        # Put on the branch too, they run it.
        user_id = (await _ok(c.get("/auth/me", headers=who)))["id"]
        await _ok(c.put(f"/users/{user_id}/warehouses", headers=boss, json={"warehouse_ids": [here["branch"], there["branch"]]}))
        await _ok(c.post(f"/expenses/{paid['id']}/cancel", headers=who, json={"reason": "x"}))
        await _ok(c.delete(f"/expenses/{theirs['id']}", headers=who))


async def _refused(call) -> str:
    r = await call
    assert r.status_code == 403, f"{r.status_code} {r.text}"
    return r.json()["detail"]


def test_a_branch_is_called_what_people_call_it():
    from app.platform.permissions.branches import called

    assert [called(n) for n in ("المعادي", "فرع طنطا", "المخزن الرئيسي", "Maadi", "محلات نور")] == \
        ["فرع المعادي", "فرع طنطا", "المخزن الرئيسي", "Maadi", "فرع محلات نور"]


async def test_a_suppliers_account_adds_up_without_naming_another_branchs_order():
    async with _client() as c:
        env, boss, people, here, there = await _shop(c)
        path = f"/suppliers/{env['supplier']}/ledger"
        whole, part = await _ok(c.get(path, headers=boss)), await _ok(c.get(path, headers=people["storekeeper"]))
        assert part["total"] == whole["total"] == 2
        assert [(x["amount"], x["balance"], x["date"]) for x in part["items"]] == [(x["amount"], x["balance"], x["date"]) for x in whole["items"]]
        assert [x["other_branch"] for x in part["items"]] == [False, True] and not any(x["other_branch"] for x in whole["items"])
        assert part["items"][1]["reference_doc"] is part["items"][1]["notes"] is part["items"][1]["purchase_id"] is None


async def test_a_shop_with_one_branch_keeps_its_papers_that_name_none():
    """A paper whose record is gone, or a kind nobody files any more, names no branch: with one branch there is nobody to hide it from."""
    async with _client() as c:
        env, boss, people, here, there = await _shop(c)
        paper = uuid.uuid4()
        await _sql(env, "INSERT INTO archived_documents (id, tenant_id, doc_number, doc_type, amount, metadata) VALUES (:i, :t, 'OLD-1', 'other', 5, '{}')", i=paper, t=env["tid"])
        who = people["storekeeper"]
        assert "OLD-1" not in (await c.get("/archive", headers=who)).text and "OLD-1" in (await c.get("/archive", headers=boss)).text
        assert (await c.get(f"/archive/{paper}", headers=who)).status_code == 404

        alone = await _env()
        await _all_modules_on(alone["tid"])
        keeper = await _user(alone["tid"], "storekeeper")
        await _sql(alone, "DELETE FROM user_warehouses WHERE warehouse_id = ANY(:w)", w=[alone["wh2"], alone["wh3"]])
        for table in ("stock_movements", "stock_balances"):
            await _sql(alone, f"DELETE FROM {table} WHERE tenant_id = :t AND warehouse_id = ANY(:w)", t=alone["tid"], w=[alone["wh2"], alone["wh3"]])
        await _sql(alone, "DELETE FROM warehouses WHERE tenant_id = :t AND id = ANY(:w)", t=alone["tid"], w=[alone["wh2"], alone["wh3"]])
        await _sql(alone, "INSERT INTO user_warehouses (user_id, warehouse_id) SELECT id, :w FROM users WHERE tenant_id = :t ON CONFLICT DO NOTHING", w=alone["wh"], t=alone["tid"])
        await _sql(alone, "INSERT INTO archived_documents (id, tenant_id, doc_number, doc_type, amount, metadata) VALUES (gen_random_uuid(), :t, 'OLD-1', 'other', 5, '{}')", t=alone["tid"])
        assert "OLD-1" in (await c.get("/archive", headers=keeper)).text
