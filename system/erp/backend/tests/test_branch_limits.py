"""A user limited to some branches neither reads nor changes another branch's records, through any
address. The shop has two branches with the same records in each; the users hold their role's standard
permissions and work in the first only."""
import os
import uuid
from datetime import date, timedelta

import pytest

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


async def _records(c, env, boss, wh: str, supplier: str) -> dict:
    """One of each record in a branch, and what an answer that shows them would hold."""
    branch, product = str(env[wh]), str(env["product"])
    clerk = await _user(env["tid"], "cashier")
    clerk_id = (await _ok(c.get("/auth/me", headers=clerk)))["id"]
    await _ok(c.put(f"/users/{clerk_id}/warehouses", headers=boss, json={"warehouse_ids": [branch]}))
    if wh != "wh":
        await _ok(c.post("/stock/movements", headers=boss, json={"product_id": product, "warehouse_id": branch, "movement_type": "opening_stock", "qty": "20", "unit_cost": "60"}))
    shift = await _ok(c.post("/shifts/open", headers=clerk, json={"warehouse_id": branch, "initial_amount": "100"}))
    sale = await _ok(c.post("/sales", headers=clerk, json={"warehouse_id": branch, "shift_id": shift["id"], "payment_method": "cash",
                                                          "items": [{"product_id": product, "qty": "1", "unit_price": "100"}]}))
    order = {"warehouse_id": branch, "supplier_id": supplier, "items": [{"product_id": product, "qty": "4", "unit_cost": "61"}]}
    draft, bought = await _ok(c.post("/purchases", headers=boss, json=order)), await _ok(c.post("/purchases", headers=boss, json=order))
    await _ok(c.post(f"/purchases/{bought['id']}/receive", headers=boss, json={"items": [{"product_id": product, "qty_received": "4"}]}))
    moved = await _ok(c.post("/stock/movements", headers=boss, json={"product_id": product, "warehouse_id": branch, "movement_type": "damage", "qty": "1", "note": "كسر"}))
    lot = str(uuid.uuid4())
    await _sql(env, "INSERT INTO batches_lots (id, tenant_id, product_id, warehouse_id, batch_number, expiry_date, qty, status) VALUES (:i, :t, :p, :w, :n, :e, 5, 'active')",
               i=lot, t=env["tid"], p=env["product"], w=env[wh], n=f"LOT-{wh}", e=date.today() + timedelta(days=20))
    papers = {str(i): n for i, n in await _sql(env, "SELECT id, doc_number FROM archived_documents WHERE tenant_id = :t AND ref_id = ANY(:r)",
                                              t=env["tid"], r=[uuid.UUID(x) for x in (sale["id"], draft["id"], bought["id"], shift["id"])])}
    return {"shift": shift["id"], "sale": sale["id"], "draft": draft["id"], "bought": bought["id"], "movement": moved["id"], "lot": lot,
            "paper": next(iter(papers)), "marks": {shift["id"], sale["id"], sale["invoice_number"], draft["id"], bought["id"], draft["po_number"],
                                                   bought["po_number"], moved["id"], lot, *papers, *papers.values()}}


async def _shop(c):
    env = await _env()
    await _all_modules_on(env["tid"])
    boss = await _user(env["tid"], "admin")
    env["supplier"] = supplier = (await _ok(c.post("/suppliers", headers=boss, json={"name": "المورد", "phone": "01012345678"})))["id"]
    here, there = await _records(c, env, boss, "wh", supplier), await _records(c, env, boss, "wh2", supplier)
    people = {}
    for role in ("storekeeper", "cashier", "pharmacist"):
        people[role] = await _user(env["tid"], role)
        who = (await _ok(c.get("/auth/me", headers=people[role])))["id"]
        await _ok(c.put(f"/users/{who}/warehouses", headers=boss, json={"warehouse_ids": [str(env["wh"])]}))
    return env, boss, people, here, there


# (who, address, what of his own branch the answer still holds)
LISTS = [
    ("storekeeper", "/purchases", "bought"),
    ("storekeeper", "/purchases/price-history/{product}", None),
    ("storekeeper", "/stock/movements", "movement"),
    ("storekeeper", "/products/{product}/movements", "movement"),
    ("storekeeper", "/archive", "paper"),
    ("storekeeper", "/operations/", None),
    ("storekeeper", "/modules/batches", "lot"),
    ("storekeeper", "/modules/batches/expiring", "lot"),
    ("pharmacist", "/pharmacy/batches", "lot"),
    ("cashier", "/shifts", "shift"),
    ("cashier", "/sales", "sale"),
]
ONE = [
    ("storekeeper", "GET", "/purchases/{bought}", None),
    ("storekeeper", "GET", "/purchases/{bought}/returns", None),
    ("storekeeper", "GET", "/archive/{paper}", None),
    ("storekeeper", "GET", "/modules/batches/{lot}/trace", None),
    ("storekeeper", "POST", "/modules/batches/{lot}/status", {"status": "quarantined"}),
    ("storekeeper", "POST", "/purchases/{draft}/cancel", None),
    ("storekeeper", "POST", "/purchases/{bought}/upload-invoice", "file"),
    ("cashier", "GET", "/shifts/{shift}/summary", None),
    ("cashier", "GET", "/sales/{sale}", None),
]


async def test_a_list_holds_only_the_users_branches():
    async with _client() as c:
        env, boss, people, here, there = await _shop(c)
        wrong = []
        for who, path, own in LISTS:
            path = path.format(product=env["product"])
            r = await c.get(path, headers=people[who])
            if r.status_code != 200:
                wrong.append(f"{path}: {r.status_code} {r.text[:120]}")
                continue
            if shown := [m for m in there["marks"] if m in r.text]:
                wrong.append(f"{path}: shows {len(shown)} of the other branch's to a {who}")
            if own and here[own] not in r.text:
                wrong.append(f"{path}: his own branch's is missing for a {who}")
            both = (await c.get(path, headers=boss)).text
            if own and not (here[own] in both and there[own] in both):
                wrong.append(f"{path}: the owner no longer sees both")
        assert not wrong, "\n" + "\n".join(wrong)


async def test_one_record_of_another_branch_is_refused():
    async with _client() as c:
        env, boss, people, here, there = await _shop(c)
        wrong = []
        for who, method, path, body in ONE:
            for whose, records in (("other", there), ("own", here)):
                url = path.format(**{k: v for k, v in records.items() if k != "marks"})
                kw = {"files": {"file": ("a.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")}} if body == "file" else {"json": body} if body else {}
                r = await c.request(method, url, headers=people[who], **kw)
                if whose == "other" and r.status_code not in (403, 404):
                    wrong.append(f"{method} {path}: {r.status_code} for a {who} of another branch")
                if whose == "own" and r.status_code >= 300 and body != "file":
                    wrong.append(f"{method} {path}: {r.status_code} in his own branch: {r.text[:120]}")
        assert not wrong, "\n" + "\n".join(wrong)
