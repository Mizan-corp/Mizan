"""What a branch knows of a product's stock (v177): services have none; a product not counted yet sells freely
and claims no quantity; counting makes the balance known, first as opening stock, later as an adjustment.
Everything is sold as a cashier: a manager may sell below stock, which hid every fault here."""
import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event, text

from app.activities.general.modules.accounting.services import opening, reports
from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.schemas.stock import CountIn
from app.activities.general.modules.inventory.services import counting
from app.activities.general.modules.inventory.services.stock import apply_movement
from app.activities.general.modules.inventory.storefront import stock as site_stock
from app.activities.general.modules.pos.models import Shift
from app.activities.general.modules.sales.models.sale import Sale
from app.activities.general.modules.sales.schemas import SaleCreate
from app.activities.general.modules.sales.services import sales as sales_service
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_c_stock_pur import _client, _env, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

D = Decimal


async def _sql(env, sql: str, **params):
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        res = await s.execute(text(sql), params)
        rows = res.all() if res.returns_rows else []
        await s.commit()
        return rows


async def _shop(accounting: bool = False) -> dict:
    """The stock tests' workspace, its cashier working in both branches with a shift open in A."""
    env = await _env(accounting=accounting)
    cashier = env["users"]["cashier"]
    for w in ("a", "b"):
        await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=cashier, w=env[w])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        s.add(Shift(id=uuid.uuid4(), tenant_id=env["tenant_id"], cashier_id=cashier, warehouse_id=env["a"], status="open",
                    initial_amount=D(0), started_at=datetime.now(UTC)))
        await s.commit()
    return env


async def _add(env, c, name: str, **fields) -> str:
    r = await c.post("/products", headers=env["h"]["manager"], json={"name": name, "retail_price": "100", "cost_price": "60", **fields})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _sell(env, c, pid, qty=1, branch="a", ok=True):
    await _sql(env, "UPDATE shifts SET warehouse_id = :w WHERE tenant_id = :t AND cashier_id = :u", w=env[branch], t=env["tenant_id"],
               u=env["users"]["cashier"])
    r = await c.post("/sales", headers=env["h"]["cashier"], json={
        "warehouse_id": str(env[branch]), "items": [{"product_id": str(pid), "qty": str(qty), "unit_price": "100"}],
        "payments": [{"method": "cash", "amount": str(100 * qty)}]})
    assert (r.status_code == 200) is ok, r.text
    return r.json()


async def _count(env, c, items: dict, branch="a", who="manager", ok=200, **more):
    r = await c.post("/inventory/stock/counts", headers=env["h"][who], json={
        "warehouse_id": str(env[branch]), "items": [{"product_id": str(p), "qty": str(q)} for p, q in items.items()], **more})
    assert r.status_code == ok, r.text
    return {i["product_id"]: i for i in r.json()["items"]} if ok == 200 else r.json()["detail"]


async def _arrive(env, pid, kind, qty, branch="a", cost="60"):
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await apply_movement(s, product_id=uuid.UUID(str(pid)), warehouse_id=env[branch], movement_type=kind, qty=D(qty), unit_cost=D(cost))
        await s.commit()


async def _known(env, pid, branch="a"):
    """The quantity the branch claims: None when it hasn't counted the product. The recorded balance is always
    the sum of the movements, and never below zero where nothing is claimed."""
    row = (await _sql(env, """
        SELECT (SELECT status = 'tracked' FROM warehouse_product_status WHERE product_id = :p AND warehouse_id = :w) AS known,
               COALESCE((SELECT qty FROM stock_balances WHERE product_id = :p AND warehouse_id = :w), 0) AS qty,
               COALESCE((SELECT SUM(CASE WHEN movement_type::text IN ('opening_stock', 'purchase', 'return_in', 'adjustment_in', 'transfer_in')
                                         THEN qty ELSE -qty END) FROM stock_movements WHERE product_id = :p AND warehouse_id = :w), 0) AS moved
        """, p=uuid.UUID(str(pid)), w=env[branch]))[0]
    assert row.qty == row.moved and (row.known or row.qty >= 0)
    return row.qty if row.known else None


async def _account(env, role: str) -> Decimal:
    rows = await _sql(env, "SELECT COALESCE(SUM(l.debit - l.credit), 0) AS v FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id "
                           "WHERE a.tenant_id = :t AND a.role = :r", t=env["tenant_id"], r=role)
    return D(rows[0].v)


async def test_a_product_not_counted_yet_sells_freely_and_never_reads_as_zero():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "كابل شحن", barcode="6221000000017")
        sale = await _sell(env, c, pid, 3)
        assert await _known(env, pid) is None
        h, w = env["h"]["cashier"], {"warehouse_id": str(env["a"])}
        row = (await c.get("/products", params={**w, "search": "كابل شحن"}, headers=h)).json()["items"][0]
        assert (row["current_qty"], row["stock_status"], row["kind"]) == (None, "untracked", "stocked")
        assert (await c.get("/products", params={"search": "كابل شحن"}, headers=h)).json()["items"][0]["current_qty"] is None
        assert (await c.get("/pos/scan/6221000000017", params=w, headers=h)).json()["available"] is None
        kept = (await c.get("/pos/offline", params=w, headers=h)).json()["products"]
        assert {p["name"]: p["tracked"] for p in kept}["كابل شحن"] is False
        low = (await c.get("/stock/low-stock", params=w, headers=env["h"]["manager"])).json()
        assert pid not in {r["product_id"] for r in low}
        assert (await c.get(f"/stock/balance/breakdown/{pid}", headers=h)).json()[0]["qty"] is None
        assert pid not in (await c.post("/stock/balance/bulk", params=w, json=[pid], headers=h)).json()
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            assert await site_stock.stock_state(s, env["tenant_id"], uuid.UUID(pid)) == (None, False)

        # Returned, or bought after it had been selling: the shelf still isn't known, and it still sells.
        assert (await c.post(f"/sales/{sale['id']}/return", headers=h)).status_code == 200
        assert await _known(env, pid) is None
        await _sell(env, c, pid, 5)
        await _arrive(env, pid, MovementType.purchase, 2)
        assert await _known(env, pid) is None
        await _sell(env, c, pid, 4)
        todo = (await c.get("/inventory/stock/uncounted", params=w, headers=env["h"]["storekeeper"])).json()
        assert [(i["name"], D(i["sold"])) for i in todo["items"]] == [("كابل شحن", D(9)), ("صنف آخر", D(0))] and todo["total"] == 2


async def test_the_first_count_is_opening_stock_and_never_a_gain():
    env = await _shop(accounting=True)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await opening.create(s, env["tenant_id"], clock.today() - timedelta(days=1), env["users"]["manager"])
        await s.commit()
    before = {r: await _account(env, r) for r in ("inventory", "other_income", "inventory_loss", "cogs")}
    async with _client() as c:
        pid = await _add(env, c, "سماعة")
        await _sell(env, c, pid, 3)
        # Sold before the count: its cost of sales is booked, and the inventory account hasn't moved.
        assert await _account(env, "cogs") - before["cogs"] == D(180)
        assert await _account(env, "inventory") == before["inventory"]
        line = (await _count(env, c, {pid: 20}, who="storekeeper"))[pid]
        assert (line["status"], line["first"], line["before"], line["difference"]) == ("saved", True, None, None)
        assert await _known(env, pid) == D(20)  # the 3 sold before change nothing
        assert await _account(env, "inventory") - before["inventory"] == D(1200)
        assert (await _account(env, "other_income"), await _account(env, "inventory_loss")) == (before["other_income"], before["inventory_loss"])
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            books = await reports.reconciliation(s, env["tenant_id"])
        assert next(i for i in books["items"] if i["key"] == "inventory")["difference"] == 0

        # The next count is an adjustment: 2 missing are a loss.
        await _count(env, c, {pid: 18})
        assert await _account(env, "inventory_loss") - before["inventory_loss"] == D(120) and await _known(env, pid) == D(18)
    assert (await _sql(env, "SELECT counted_at FROM warehouse_product_status WHERE product_id = :p", p=uuid.UUID(pid)))[0].counted_at


async def test_each_branch_counts_for_itself():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "شنطة")
        await _count(env, c, {pid: 10})
        assert (await _known(env, pid, "a"), await _known(env, pid, "b")) == (D(10), None)
        await _sell(env, c, pid, 2, "b")
        assert await _known(env, pid, "b") is None
        await _sell(env, c, pid, 11, "a", ok=False)
        h = env["h"]["manager"]
        shown = {w: (await c.get("/products", params={"warehouse_id": str(env[w]), "search": "شنطة"}, headers=h)).json()["items"][0]
                 for w in "ab"}
        assert (D(shown["a"]["current_qty"]), shown["b"]["current_qty"], shown["b"]["stock_status"]) == (D(10), None, "untracked")
        async with AsyncSessionLocal() as s:  # the site adds up what is known
            await bind_tenant(s, env["tenant_id"])
            assert (await site_stock.stock_state(s, env["tenant_id"], uuid.UUID(pid)))[0] == 10

        # The reports of B's stock leave it out and say so: this product and the workspace's «صنف آخر».
        value = (await c.get("/stock/valuation", params={"warehouse_id": str(env["b"])}, headers=h)).json()
        assert (D(str(value["total_cost_value"])), value["product_count"], value["uncounted"]) == (D(1200), 1, 2)
        over = (await c.get("/admin/overview", headers=h)).json()["stock_per_warehouse"]
        assert {r["name"]: r["uncounted"] for r in over} == {"المخزن أ": 1, "المخزن ب": 2}
        token = (await c.post("/auth/print-token", headers=h)).json()
        sheet = await c.get("/reports/inventory/print", params={"warehouse_id": str(env["b"]), "token": token.get("token") or token["print_token"]})
        assert "لسه ما اتجردش" in sheet.text and "صنف لسه ما اتجردش في الفرع ده" in sheet.text

        # What isn't known can't be sent to another branch.
        r = await c.post("/inventory/transfers", headers=h, json={"from_warehouse_id": str(env["b"]), "to_warehouse_id": str(env["a"]),
                                                                  "items": [{"product_id": pid, "qty": "1"}], "arrived": True})
        assert r.status_code == 400 and "لسه ما اتجردش في «المخزن ب»" in r.text


async def test_a_count_that_changes_recorded_stock_needs_approval_line_by_line():
    env = await _shop()
    async with _client() as c:
        new = await _add(env, c, "جديد")
        same, differs = str(env["product"]), await _add(env, c, "ناقص", opening_qty="8", opening_warehouse_id=str(env["a"]))
        bought = await _add(env, c, "اتباع واتورّد")
        await _sell(env, c, bought, 1)
        await _arrive(env, bought, MovementType.purchase, 5)

        said = await _count(env, c, {differs: 6, same: 10, new: 4, bought: 3}, who="storekeeper", note="جرد الشهر")
        assert list(said) == [differs, same, new, bought]  # in the order sent
        assert [i["status"] for i in said.values()] == ["needs_approval", "saved", "saved", "needs_approval"]
        assert [(i["before"], i["difference"]) for i in (said[differs], said[bought])] == [("8.000", "-2.000"), (None, None)]  # a first count says no number
        # Refused lines changed nothing; the others are saved.
        assert (await _known(env, differs), await _known(env, bought), await _known(env, new)) == (D(8), None, D(4))
        logged = await _sql(env, "SELECT action_type, user_id, details FROM audit_log WHERE entity_type = 'stock' AND entity_id = :p AND action_type LIKE 'count%'",
                            p=uuid.UUID(differs))
        refused = [r for r in logged if r.user_id == env["users"]["storekeeper"]]
        assert [r.action_type for r in refused] == ["count_refused"] and '"counted": "6"' in refused[0].details

        assert [i["status"] for i in (await _count(env, c, {differs: 6, bought: 3})).values()] == ["saved", "saved"]
        assert (await _known(env, differs), await _known(env, bought)) == (D(6), D(3))


async def test_a_mistake_in_the_list_saves_nothing():
    env = await _shop()
    async with _client() as c:
        good, service = await _add(env, c, "صنف سليم"), await _add(env, c, "تركيب", kind="service")
        assert "خدمة" in await _count(env, c, {good: 5, service: 1}, ok=400)
        await _count(env, c, {good: 5, uuid.uuid4(): 1}, ok=404)
        r = await c.post("/inventory/stock/counts", headers=env["h"]["manager"], json={
            "warehouse_id": str(env["a"]), "items": [{"product_id": good, "qty": "5"}, {"product_id": good, "qty": "6"}]})
        assert r.status_code == 400 and "مرتين" in r.text
        await _count(env, c, {good: 5}, "b", who="storekeeper", ok=403)  # works in A only
        await _count(env, c, {good: 5}, who="cashier", ok=403)
        assert await _known(env, good) is None


async def test_none_here_zeroes_only_what_was_never_counted():
    env = await _shop()
    async with _client() as c:
        one, two = await _add(env, c, "واحد"), await _add(env, c, "اتنين")
        said = await _count(env, c, {one: 0, two: 0, env["product"]: 0}, "b", first_only=True)
        assert [i["status"] for i in said.values()] == ["saved", "saved", "already_counted"]
        assert [await _known(env, p, "b") for p in (one, two, env["product"])] == [D(0), D(0), D(20)]
        await _sell(env, c, one, 1, "b", ok=False)  # known now, and there is none
        assert await _known(env, one, "a") is None


async def test_what_arrives_makes_stock_known_only_where_nothing_was_there():
    env = await _shop()
    async with _client() as c:
        bought, sold, moved, never = [await _add(env, c, n) for n in ("مشترى", "اتباع", "محوّل", "ما بيتعدّش")]
        assert (await c.put(f"/products/{never}", headers=env["h"]["manager"], json={"never_count": True})).status_code == 200
        await _arrive(env, bought, MovementType.purchase, 5)
        assert (await _known(env, bought, "a"), await _known(env, bought, "b")) == (D(5), D(0))  # the shop's first ever
        await _sell(env, c, sold, 1, "b")
        await _arrive(env, sold, MovementType.purchase, 5)
        assert (await _known(env, sold, "a"), await _known(env, sold, "b")) == (D(5), None)  # B was selling it
        await _count(env, c, {moved: 5})
        r = await c.post("/inventory/transfers", headers=env["h"]["manager"], json={
            "from_warehouse_id": str(env["a"]), "to_warehouse_id": str(env["b"]), "items": [{"product_id": moved, "qty": "2"}], "arrived": True})
        assert r.status_code == 201, r.text
        assert (await _known(env, moved, "a"), await _known(env, moved, "b")) == (D(3), D(2))
        await _arrive(env, never, MovementType.purchase, 5)
        assert await _known(env, never) is None


async def test_a_service_has_no_stock_anywhere():
    env = await _shop()
    async with _client() as c:
        h = env["h"]["manager"]
        pid = await _add(env, c, "تركيب ويندوز", kind="service", never_count=True)
        sale = await _sell(env, c, pid, 2)
        assert D(str(sale["items"][0]["unit_cost"] or 0)) == 0
        assert (await c.post(f"/sales/{sale['id']}/return", headers=env["h"]["cashier"])).status_code == 200
        cancelled = await _sell(env, c, pid, 1)
        assert (await c.put(f"/sales/{cancelled['id']}/cancel", headers=h)).status_code == 200
        assert not await _sql(env, "SELECT 1 FROM stock_movements WHERE product_id = :p UNION SELECT 1 FROM stock_balances WHERE product_id = :p",
                              p=uuid.UUID(pid))
        w = str(env["a"])
        order = {"supplier_id": str(env["supplier"]), "warehouse_id": w, "items": [{"product_id": pid, "qty": "1", "unit_cost": "10"}]}
        for url, body in (("/purchases", order),
                          ("/stock/movements", {"product_id": pid, "warehouse_id": w, "movement_type": "opening_stock", "qty": "1"}),
                          ("/stock/movements", {"product_id": pid, "warehouse_id": w, "movement_type": "adjustment_in", "qty": "1"}),
                          ("/inventory/transfers", {"from_warehouse_id": w, "to_warehouse_id": str(env["b"]), "items": [{"product_id": pid, "qty": "1"}]})):
            r = await c.post(url, headers=h, json=body)
            assert r.status_code == 400 and "خدمة" in r.text, (url, r.text)
        assert pid not in {i["product_id"] for i in (await c.get("/inventory/stock/uncounted", params={"warehouse_id": w}, headers=h)).json()["items"]}
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            assert (await site_stock.stock_state(s, env["tenant_id"], uuid.UUID(pid)))[0] is None

        # Sold as a service: not goods any more. Goods on the shelf: not a service until they are gone.
        assert (await c.put(f"/products/{pid}", headers=h, json={"kind": "stocked"})).status_code == 409
        goods = await _add(env, c, "كيبورد", opening_qty="2", opening_warehouse_id=w)
        assert (await c.put(f"/products/{goods}", headers=h, json={"kind": "service"})).status_code == 409
        await _count(env, c, {goods: 0})
        r = await c.put(f"/products/{goods}", headers=h, json={"kind": "service"})
        assert (r.status_code, r.json()["kind"], r.json()["stock_status"]) == (200, "service", "untracked")


async def test_never_count_and_the_first_quantity_on_the_product_itself():
    env = await _shop()
    async with _client() as c:
        h, w = env["h"]["manager"], str(env["a"])
        five = await _add(env, c, "خمسة", opening_qty="5", opening_warehouse_id=w)
        none = await _add(env, c, "صفر", opening_qty="0", opening_warehouse_id=w)
        assert (await _known(env, five), await _known(env, five, "b"), await _known(env, none)) == (D(5), None, D(0))
        r = await c.post("/products", headers=h, json={"name": "اسم وكمية بس", "opening_qty": "3", "opening_warehouse_id": w})
        assert r.status_code == 200 and await _known(env, r.json()["id"]) == D(3)  # no price, no cost
        token = (await c.post("/auth/print-token", headers=h)).json()
        sheet = (await c.get("/reports/inventory/print", params={"warehouse_id": w, "token": token.get("token") or token["print_token"]})).text
        assert [s.split("</tr>")[0].count("—") for s in sheet.split("اسم وكمية بس")[1:]] == [2]  # its cost and its value
        assert [s.split("</tr>")[0].count("—") for s in sheet.split(">خمسة<")[1:]] == [0]
        for body in ({"opening_qty": "5"}, {"opening_qty": "5", "opening_warehouse_id": w, "kind": "service"},
                     {"opening_qty": "5", "opening_warehouse_id": w, "never_count": True}):
            assert (await c.post("/products", headers=h, json={"name": "غلط", "retail_price": "1", **body})).status_code == 422
        assert not await _sql(env, "SELECT 1 FROM products WHERE name = 'غلط'")

        # Counted, then never again: no quantity is claimed, it sells freely and isn't asked for.
        r = await c.put(f"/products/{five}", headers=h, json={"never_count": True})
        assert (r.json()["never_count"], r.json()["stock_status"]) == (True, "untracked")
        await _sell(env, c, five, 9)
        assert await _known(env, five) is None
        todo = (await c.get("/inventory/stock/uncounted", params={"warehouse_id": w}, headers=h)).json()["items"]
        assert "خمسة" not in {i["name"] for i in todo}
        await _count(env, c, {five: 2})  # counting it after all
        assert (await c.get(f"/products/{five}", headers=h)).json()["never_count"] is False and await _known(env, five) == D(2)


async def test_an_adjustment_needs_a_number_to_adjust():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "من غير جرد")
        body = {"product_id": pid, "warehouse_id": str(env["a"]), "qty": "2", "note": "x"}
        for kind in ("adjustment_in", "adjustment_out"):
            r = await c.post("/stock/movements", headers=env["h"]["manager"], json={**body, "movement_type": kind})
            assert r.status_code == 400 and "اجرده الأول" in r.text
        assert (await c.post("/stock/movements", headers=env["h"]["manager"], json={**body, "movement_type": "damage"})).status_code == 200
        assert await _known(env, pid) is None


async def _offline(env, pid, qty, sold_at):
    """A sale that reaches the server later than it was made: `sales.created_at` is when it was sold."""
    def made_then(sale, args, kwargs):
        kwargs["created_at"] = sold_at

    event.listen(Sale, "init", made_then)
    try:
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            await sales_service.create_sale(s, SaleCreate(
                warehouse_id=env["a"], items=[{"product_id": pid, "qty": qty, "unit_price": "100"}],
                payments=[{"method": "cash", "amount": 100 * qty}]), env["users"]["cashier"])
    finally:
        event.remove(Sale, "init", made_then)


async def test_a_sale_made_before_a_count_and_sent_after_it_keeps_the_counted_number():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "بيع من غير نت")
        start = datetime.now(UTC)
        await _count(env, c, {pid: 20})
        await _offline(env, pid, 2, start - timedelta(hours=1))
        assert await _known(env, pid) == D(20)
        between = datetime.now(UTC)
        await _count(env, c, {pid: 17})  # 3 missing: they were sold offline
        await _offline(env, pid, 3, between)
        assert await _known(env, pid) == D(17)
        await _offline(env, pid, 1, datetime.now(UTC) + timedelta(seconds=5))  # after the count: it counts
        assert await _known(env, pid) == D(16)
    kinds = [r.kind for r in await _sql(env, "SELECT movement_type::text AS kind FROM stock_movements WHERE product_id = :p "
                                             "AND ref_type = 'sale' AND movement_type::text <> 'sale' ORDER BY created_at", p=uuid.UUID(pid))]
    assert kinds == ["opening_stock", "adjustment_in"]  # what a later count wrote off comes back
    # Every sale's stock left when it was sold, not when it was sent.
    assert not await _sql(env, "SELECT 1 FROM stock_movements m JOIN sales s ON s.id = m.sale_id WHERE m.product_id = :p AND m.created_at <> s.created_at",
                          p=uuid.UUID(pid))


async def test_the_till_says_when_it_sold():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "وقت البيع")
        sold_at = datetime.now(UTC) - timedelta(minutes=5)
        await _count(env, c, {pid: 20})
        r = await c.post("/sales", headers=env["h"]["cashier"], json={
            "warehouse_id": str(env["a"]), "created_at": sold_at.isoformat(), "local_id": str(uuid.uuid4()),
            "items": [{"product_id": pid, "qty": "2", "unit_price": "100"}], "payments": [{"method": "cash", "amount": "200"}]})
        assert r.status_code == 200, r.text
        assert await _known(env, pid) == D(20)


async def test_a_sale_sent_late_and_one_at_the_till_take_the_shelf_and_the_number_in_one_order(monkeypatch):
    """Each took the product's balance and the invoice's number the other way round, and the database stopped one of
    them: the cashier was told of a server error. The same between two sales with a first count ending in between."""
    env = await _shop()
    numbered, number = asyncio.Event(), sales_service._invoice_number

    async def slow(db):
        got = await number(db)
        if not numbered.is_set():
            numbered.set()
            await asyncio.sleep(1)  # the other sale goes as far as it can
        return got

    async with _client() as c:
        async def sell(**when):
            r = await c.post("/sales", headers=env["h"]["cashier"], json={
                "warehouse_id": str(env["a"]), "local_id": str(uuid.uuid4()), "items": [{"product_id": pid, "qty": "1", "unit_price": "100"}],
                "payments": [{"method": "cash", "amount": "100"}], **when})
            assert r.status_code == 200, r.text

        async def meanwhile():
            await numbered.wait()
            await sell()

        pid = await _add(env, c, "بيعتين في نفس اللحظة")
        before = datetime.now(UTC) - timedelta(minutes=5)
        await _count(env, c, {pid: 20})
        monkeypatch.setattr(sales_service, "_invoice_number", slow)
        await asyncio.gather(sell(created_at=before.isoformat()), meanwhile())
        assert await _known(env, pid) == D(19)


async def test_v177_reads_what_the_movements_say():
    from app.db.migrations import MIGRATIONS, split_statements

    env = await _env()
    t = env["tenant_id"]
    ids = {n: uuid.uuid4() for n in ("bought", "never_moved", "counted", "sold_then_bought", "sold", "off")}
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        for name, pid in ids.items():
            await s.execute(text("INSERT INTO products (id, tenant_id, name, unit, retail_price, wholesale_price, cost_price, stock_status, is_active) "
                                 "VALUES (:i, :t, :n, 'عدد', 1, 1, 7, :s, true)"),
                            {"i": pid, "t": t, "n": name, "s": "untracked" if name in ("sold", "off") else "tracked"})

        async def moved(name, kind, qty, minutes, balance, tracked=True):
            await s.execute(text("INSERT INTO stock_movements (id, tenant_id, product_id, warehouse_id, movement_type, qty, unit_cost, unit_price, created_at) "
                                 "VALUES (gen_random_uuid(), :t, :p, :w, CAST(:k AS movement_type_enum), :q, 7, 0, now() - make_interval(mins => :m))"),
                            {"t": t, "p": ids[name], "w": env["a"], "k": kind, "q": qty, "m": minutes})
            await s.execute(text("INSERT INTO stock_balances (tenant_id, product_id, warehouse_id, qty) VALUES (:t, :p, :w, :q) "
                                 "ON CONFLICT (product_id, warehouse_id) DO UPDATE SET qty = :q"), {"t": t, "p": ids[name], "w": env["a"], "q": balance})
            if tracked:
                await s.execute(text("INSERT INTO warehouse_product_status (tenant_id, product_id, warehouse_id, status) VALUES (:t, :p, :w, 'tracked') "
                                     "ON CONFLICT DO NOTHING"), {"t": t, "p": ids[name], "w": env["a"]})
        await moved("bought", "purchase", 5, 9, 5)
        await moved("counted", "opening_stock", 5, 9, 5)
        await moved("sold_then_bought", "sale", 3, 9, -3, tracked=False)
        await moved("sold_then_bought", "purchase", 2, 5, -1)
        await moved("sold", "sale", 3, 9, -3, tracked=False)
        await moved("off", "opening_stock", 4, 9, 4)
        for stmt in split_statements(dict(MIGRATIONS)["v177_product_counting"]):
            if "ALTER TABLE" not in stmt:  # done already, and only the tables' owner may
                await s.execute(text(stmt))
        rows = (await s.execute(text("""
            SELECT p.name, CASE WHEN w.id = :a THEN 'a' ELSE 'b' END AS branch, st.status = 'tracked' AS known, COALESCE(b.qty, 0) AS qty,
                   p.stock_status, p.kind, p.never_count
              FROM products p JOIN warehouses w ON w.tenant_id = p.tenant_id
              LEFT JOIN warehouse_product_status st ON st.product_id = p.id AND st.warehouse_id = w.id
              LEFT JOIN stock_balances b ON b.product_id = p.id AND b.warehouse_id = w.id WHERE p.id = ANY(:ids)"""),
            {"a": env["a"], "ids": list(ids.values())})).all()
        opened = (await s.execute(text("SELECT p.name, m.qty, m.unit_cost FROM stock_movements m JOIN products p ON p.id = m.product_id "
                                       "WHERE m.product_id = ANY(:ids) AND m.note LIKE 'خرج من غير%' ORDER BY p.name"), {"ids": list(ids.values())})).all()
        await s.rollback()
    got = {(r.name, r.branch): r.qty if r.known else None for r in rows}
    assert got == {("bought", "a"): 5, ("bought", "b"): 0,              # step 2: nothing came to B, as before
                   ("never_moved", "a"): 0, ("never_moved", "b"): 0,    # step 2: tracking switched on by hand
                   ("counted", "a"): 5, ("counted", "b"): None,
                   ("sold_then_bought", "a"): None, ("sold_then_bought", "b"): None,
                   ("sold", "a"): None, ("sold", "b"): None, ("off", "a"): None, ("off", "b"): None}
    assert {r.name: r.stock_status for r in rows} == {"bought": "tracked", "never_moved": "tracked", "counted": "tracked",
                                                      "sold_then_bought": "untracked", "sold": "untracked", "off": "untracked"}
    assert {(r.kind, r.never_count) for r in rows} == {("stocked", False)}
    assert [tuple(r) for r in opened] == [("sold", 3, 7), ("sold_then_bought", 1, 7)]  # step 3


async def test_a_website_order_of_a_service_and_of_a_product_not_counted():
    """One order taken on and cancelled, the next completed: nothing is refused, the service moves no stock, and
    what isn't counted still isn't."""
    from tests import test_site_order_ledger as site

    env = await site._shop()
    env["a"], ids = env["warehouse_id"], {k: uuid.uuid4() for k in ("stocked", "service")}
    for kind, pid in ids.items():
        await _sql(env, "INSERT INTO products (id, tenant_id, name, unit, retail_price, wholesale_price, cost_price, stock_status, kind, is_active) "
                        "VALUES (:i, :t, :k, 'عدد', 114, 100, 60, 'untracked', :k, true)", i=pid, t=env["tenant_id"], k=kind)
    for last in ("cancelled", "completed"):
        oid = await site._order({**env, "product_id": ids["stocked"], "exempt_id": ids["service"]})
        for stage in ("confirmed", last):
            await site._move(env, oid, stage)
    assert await _known(env, ids["stocked"]) is None
    moved = await _sql(env, "SELECT product_id, movement_type::text AS kind, qty, unit_cost FROM stock_movements WHERE product_id = ANY(:p) ORDER BY created_at, id",
                       p=list(ids.values()))
    assert {m.product_id for m in moved} == {ids["stocked"]} and {m.unit_cost for m in moved} == {D(60)}
    assert sorted((m.kind, m.qty) for m in moved) == [("opening_stock", D(2)), ("return_in", D(2)), ("sale", D(2)), ("sale", D(2))]
    lines = await _sql(env, "SELECT i.product_id, i.unit_cost FROM sale_items i JOIN sales s ON s.id = i.sale_id WHERE s.order_id = :o", o=oid)
    assert {ln.product_id: ln.unit_cost for ln in lines} == {ids["stocked"]: D(60), ids["service"]: D(0)}


async def test_a_count_made_earlier_is_posted_as_what_is_there_now():
    """A stocktake's approval: counted, then sold, then posted by who may only approve; nothing is saved until it commits."""
    env = await _shop()
    async with _client() as c:
        new, known = await _add(env, c, "من غير تكلفة", cost_price="0"), str(env["product"])
        scanned = datetime.now(UTC)
        await _sell(env, c, new, 1)
        await _sell(env, c, known, 2)
        for p in (new, known):  # sold offline before the scan and sent after it: the shelf was already without it
            await _offline(env, p, 1, scanned - timedelta(milliseconds=1))
        ids, ref = [uuid.UUID(new), uuid.UUID(known)], uuid.uuid4()
        for commit in (False, True):
            async with AsyncSessionLocal() as s:
                await bind_tenant(s, env["tenant_id"])
                moved = await counting.moved_since(s, env["a"], dict.fromkeys(ids, scanned))
                assert moved == {ids[0]: D(-1), ids[1]: D(-2)}
                lines = [{"product_id": p, "qty": D(11) + moved[p]} for p in ids]
                user = await s.get(User, env["users"]["manager"])
                user.effective_permissions = frozenset({counting.APPROVE})  # as a request loads it
                said = await counting.count(s, CountIn(warehouse_id=env["a"], items=lines), user,
                                            ref_type="stocktake", ref_id=ref, counted_at=dict.fromkeys(ids, scanned))
                assert [(i["status"], i["first"], i["before"]) for i in said] == [("saved", True, None), ("saved", False, D(7))]
                await (s.commit() if commit else s.rollback())
            assert await _known(env, new) == (D(10) if commit else None)
        assert await _known(env, known) == D(9)
        # Sold offline: before it was counted changes nothing, after it (though before the approval) lowers it.
        await _offline(env, new, 1, scanned - timedelta(minutes=5))
        assert await _known(env, new) == D(10)
        await _offline(env, new, 1, scanned + timedelta(milliseconds=1))
        assert await _known(env, new) == D(9)
    rows = await _sql(env, "SELECT product_id, movement_type::text AS kind, qty, unit_cost FROM stock_movements WHERE ref_type = 'stocktake' AND ref_id = :r", r=ref)
    assert {(r.product_id, r.kind, r.qty) for r in rows} == {(ids[0], "opening_stock", D(10)), (ids[1], "adjustment_in", D(2))}
    assert {r.unit_cost for r in rows if r.product_id == ids[0]} == {D(0)}  # no cost is accepted


async def test_who_may_approve_counts_may_count():
    env = await _shop()
    await _sql(env, "UPDATE sys_roles SET grants = CAST('[\"inventory:approve_count\"]' AS jsonb) WHERE tenant_id = :t AND code LIKE 'cashier-%'", t=env["tenant_id"])
    async with _client() as c:
        pid = await _add(env, c, "اعتماد بس")
        assert (await _count(env, c, {pid: 4}, who="cashier"))[pid]["status"] == "saved"
        assert (await _count(env, c, {pid: 3}, who="cashier"))[pid]["status"] == "saved"
        assert (await c.get("/products", headers=env["h"]["cashier"])).status_code == 403
