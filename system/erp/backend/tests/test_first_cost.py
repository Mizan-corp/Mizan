"""A product sold and counted before anyone wrote its cost: its first cost, typed, bought at or given in a count,
puts the books, the invoices and the website orders where they would be had the cost been known all along."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.activities.general.modules.accounting.services import opening, reports
from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.services.stock import apply_movement
from app.activities.general.modules.pos.models import Shift
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.clock import today
from app.platform.tenancy.context import bind_tenant
from tests import test_site_order_ledger as site
from tests.test_product_counting import D, _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401

COST = D(50)


async def _shop(cost) -> dict:
    """A shop with one product to follow, at `cost` (0: nobody wrote it)."""
    env = await site._shop()
    pid = uuid.uuid4()
    await _sql(env, "INSERT INTO products (id, tenant_id, name, unit, retail_price, wholesale_price, cost_price, stock_status, kind, is_active) "
                    "VALUES (:i, :t, 'شاحن', 'عدد', 114, 100, :c, 'untracked', 'stocked', true)", i=pid, t=env["tenant_id"], c=cost)
    owner, = await _sql(env, "SELECT id FROM users WHERE tenant_id = :t AND username LIKE 'own_%'", t=env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        s.add(Shift(id=uuid.uuid4(), tenant_id=env["tenant_id"], cashier_id=owner.id, warehouse_id=env["warehouse_id"], status="open",
                    initial_amount=D(0), started_at=datetime.now(UTC)))
        await s.commit()
    return {**env, "a": env["warehouse_id"], "pid": pid, "order": {**env, "product_id": pid}}


async def _call(env, method: str, path: str, ok=200, **body):
    async with _client() as c:
        r = await c.request(method, path, headers=env["h"], json=body)
    assert r.status_code == ok, r.text
    return r.json()


async def _sell(env, qty: int) -> str:
    return (await _call(env, "POST", "/sales", warehouse_id=str(env["a"]), items=[{"product_id": str(env["pid"]), "qty": qty, "unit_price": 114}],
                        payments=[{"method": "cash", "amount": 114 * qty}]))["id"]


async def _count(env, qty: int, **line):
    said = await _call(env, "POST", "/inventory/stock/counts", warehouse_id=str(env["a"]), items=[{"product_id": str(env["pid"]), "qty": qty, **line}])
    assert said["items"][0]["status"] == "saved"


async def _start_books(env) -> None:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await opening.create(s, env["tenant_id"], today() - timedelta(days=1), None)
        await s.commit()


async def _week(env) -> uuid.UUID:
    """Everything a product does: sold, returned, cancelled, counted twice, damaged, and ordered on the website.
    Returns an order taken on and not delivered yet."""
    await _sell(env, 3)
    back = await _sell(env, 2)
    await _call(env, "POST", f"/sales/{back}/return")
    await _call(env, "PUT", f"/sales/{await _sell(env, 4)}/cancel")
    await _count(env, 20)
    await _sell(env, 1)
    await _call(env, "POST", "/stock/movements", product_id=str(env["pid"]), warehouse_id=str(env["a"]), movement_type="damage", qty=2, note="اتكسر")
    await _count(env, 18)
    for last in ("completed", "cancelled"):
        oid = await site._order(env["order"])
        for stage in ("confirmed", last):
            await site._move(env, oid, stage)
    waiting = await site._order(env["order"])
    await site._move(env, waiting, "confirmed")
    return waiting


async def _books(env) -> dict:
    rows = await _sql(env, "SELECT a.role, SUM(l.debit - l.credit) AS v FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id "
                           "WHERE a.tenant_id = :t GROUP BY a.role", t=env["tenant_id"])
    return {r.role: r.v for r in rows if r.v}


async def _stock_difference(env) -> Decimal:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        books = await reports.reconciliation(s, env["tenant_id"])
    return next(i for i in books["items"] if i["key"] == "inventory")["difference"]


async def _learn(env, how: str) -> None:
    if how == "typed":
        await _call(env, "PUT", f"/products/{env['pid']}", cost_price=str(COST))
    elif how == "bought":
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            await apply_movement(s, product_id=env["pid"], warehouse_id=env["a"], movement_type=MovementType.purchase, qty=D(5), unit_cost=COST)
            await s.commit()
    else:
        await _count(env, 40, unit_cost=str(COST))


@pytest.mark.parametrize("books_first", [True, False])
@pytest.mark.parametrize("how", ["typed", "bought", "counted"])
async def test_a_cost_learned_late_ends_where_one_known_from_the_start_does(how, books_first):
    late, known = await _shop(0), await _shop(COST)
    waiting = {}
    for env in (late, known):
        if books_first:
            await _sell(env, 1)  # on an invoice the ledger has from before its opening entry
            await _start_books(env)
        waiting[env["pid"]] = await _week(env)
    if books_first:
        assert await _books(late) != await _books(known)
    for env in (late, known):
        await _learn(env, how)
    if not books_first:
        for env in (late, known):
            await _start_books(env)
    assert await _books(late) == await _books(known)
    for env in (late, known):
        await site._move(env, waiting[env["pid"]], "completed")
    assert await _books(late) == await _books(known)
    assert await _stock_difference(late) == await _stock_difference(known)
    if how == "typed" and books_first:
        assert await _stock_difference(late) == 0

    # Each line and movement has the cost, one entry did it, and it is dated today.
    for table in ("sale_items", "stock_movements", "storefront_order_items"):
        costs = await _sql(late, f"SELECT DISTINCT unit_cost FROM {table} WHERE tenant_id = :t AND product_id = :p AND unit_cost IS NOT NULL",
                           t=late["tenant_id"], p=late["pid"])
        assert [c.unit_cost for c in costs] == [COST], table
    entry, = await _sql(late, "SELECT date FROM acc_entries WHERE tenant_id = :t AND source_type = 'stock_movement' AND event = 'cost'", t=late["tenant_id"])
    assert entry.date == today()


async def test_a_product_with_a_cost_is_left_alone():
    """A new price for what already has a cost changes what comes, never what was sold."""
    env = await _shop(COST)
    await _start_books(env)
    await _week(env)
    before = await _books(env)
    await _call(env, "PUT", f"/products/{env['pid']}", cost_price="80")
    assert await _books(env) == before
    assert {r.unit_cost for r in await _sql(env, "SELECT unit_cost FROM sale_items WHERE product_id = :p", p=env["pid"])} == {COST}


async def test_profit_without_a_cost_is_marked_until_it_has_one():
    env = await _shop(0)
    span = f"from_date={today()}&to_date={today()}"
    await _sell(env, 3)
    await _count(env, 10)

    async def marks() -> list[dict]:
        async with _client() as c:
            profit, overview = [(await c.get(path, headers=env["h"])).json() for path in (f"/reports/profit?{span}", f"/admin/overview?{span}")]
        branch = next(b for b in overview["branches"] if b["id"] == str(env["a"]))
        assert overview["uncosted"] == profit["uncosted"] and branch["uncosted_sales"] == profit["uncosted"]["sales"]
        return [profit["uncosted"], profit]

    async def exported() -> tuple:
        async with _client() as c:
            r = await c.get("/export/stock", headers=env["h"])
        sheet = load_workbook(BytesIO(r.content)).active
        rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
        head = next(i for i, row in enumerate(rows) if "سعر التكلفة" in row)
        line = next(row for row in rows[head + 1:] if row[0] == "شاحن")
        return tuple(line[rows[head].index(k)] or None for k in ("سعر التكلفة", "قيمة المخزون بالتكلفة"))

    mark, profit = await marks()
    assert mark == {"sales": profit["net_revenue"], "products": 1, "without_cost": 1, "product_ids": [str(env["pid"])]} and D(mark["sales"]) > 0
    assert await exported() == (None, None)
    await _learn(env, "typed")
    mark, profit = await marks()
    assert mark == {"sales": "0.00", "products": 0, "without_cost": 0, "product_ids": []} and profit["total_cogs"] == "150.00"
    assert await exported() == (50, 500)


async def test_a_service_is_never_without_a_cost_and_goods_nobody_counts_are():
    """Repair labour has no cost and never will: a repair shop must not see the mark forever."""
    env, ids = await _shop(COST), {k: uuid.uuid4() for k in ("service", "never")}
    for k, pid in ids.items():
        await _sql(env, "INSERT INTO products (id, tenant_id, name, unit, retail_price, wholesale_price, cost_price, stock_status, kind, never_count, is_active) "
                        "VALUES (:i, :t, :k, 'عدد', 114, 0, 0, 'untracked', :kind, :never, true)", i=pid, t=env["tenant_id"], k=k,
                   kind="service" if k == "service" else "stocked", never=k == "never")

    async def mark() -> dict:
        async with _client() as c:
            return (await c.get(f"/reports/profit?from_date={today()}&to_date={today()}", headers=env["h"])).json()["uncosted"]

    await _sell({**env, "pid": ids["service"]}, 2)
    assert await mark() == {"sales": "0.00", "products": 0, "without_cost": 0, "product_ids": []}
    await _sell({**env, "pid": ids["never"]}, 1)
    assert ((await mark())["products"], (await mark())["product_ids"]) == (1, [str(ids["never"])])
    async with _client() as c:  # what the notice opens
        listed = (await c.get("/products", params={"ids": (await mark())["product_ids"]}, headers=env["h"])).json()
    assert ([p["id"] for p in listed["items"]], listed["total"]) == ([str(ids["never"])], 1)
    await _call(env, "PUT", f"/products/{ids['never']}", cost_price="30")
    assert (await mark())["products"] == 0


async def test_a_cost_learned_while_sales_is_off_reaches_what_was_sold():
    """The till and the website sell while «Sales» is off, and only a first cost is written back: once, or never."""
    env = await _shop(0)

    async def sales(state: str) -> None:
        change = "active_modules - 'sales'" if state == "off" else "active_modules || '[\"sales\"]'"
        await _sql(env, f"UPDATE tenants SET active_modules = {change} WHERE id = :t", t=env["tenant_id"])

    async def costs(table: str) -> set[Decimal]:
        return {r.unit_cost for r in await _sql(env, f"SELECT unit_cost FROM {table} WHERE product_id = :p", p=env["pid"])}

    await sales("off")
    await _sell(env, 3)
    order = await site._order(env["order"])
    await site._move(env, order, "confirmed")
    assert await costs("sale_items") == await costs("storefront_order_items") == {D(0)}
    await _learn(env, "bought")
    assert await costs("sale_items") == await costs("storefront_order_items") == await costs("stock_movements") == {COST}
    await sales("on")
    await site._move(env, order, "completed")  # its invoice, made now
    assert await costs("sale_items") == {COST}


async def test_undoing_an_import_takes_its_first_cost_back_out_of_the_books():
    """Imported with a quantity and no cost, then the cost typed: the undo reverses what that posted too."""
    from tests import test_import_undo as imp

    env = await imp._ws(accounting=True)
    async with imp._client() as c:
        assert (await c.post("/accounting/opening", json={}, headers=env["h"]["accountant"])).status_code in (200, 201)
        before = await imp.account(env, "inventory"), await imp.account(env, "opening_equity")
        out = await imp.run(c, "/products/import", imp.xlsx(["الاسم", "الباركود", "السعر", "الرصيد الافتتاحي"], [["شاي", "N1", "45", "10"]]), env["h"]["admin"])
        pid = await imp._one(env, "SELECT id FROM products WHERE barcode = 'N1'")
        assert await imp.account(env, "inventory") == before[0]
        assert (await c.put(f"/products/{pid}", json={"cost_price": "30"}, headers=env["h"]["admin"])).status_code == 200
        assert await imp.account(env, "inventory") == before[0] + 300
        r = await c.post(f"/products/import/history/{out['batch_id']}/undo", headers=env["h"]["admin"])
        assert r.status_code == 200, r.text
    assert (await imp.account(env, "inventory"), await imp.account(env, "opening_equity")) == before


@pytest.mark.parametrize("lowest", ["sale", "import"])
@pytest.mark.parametrize("opened", [True, False])
async def test_an_import_undone_leaves_the_first_cost_of_everything_else(opened, lowest):
    """One entry holds the first cost of all a product did without one, filed under one of its movements. Whichever that is,
    undoing an import takes out what its own pieces put there, and names its file: the 2 sold before it stay sold at 60."""
    from tests import test_import_undo as imp
    from tests.test_ready_finance import _sale

    env = await imp._ws(accounting=True)
    pid, h = env["product_id"], env["h"]["admin"]
    await imp._sql(env, "UPDATE products SET barcode = 'B1', cost_price = 0, avg_cost = 0 WHERE id = :p", p=pid)
    for table in ("stock_balances", "stock_movements"):
        await imp._sql(env, f"DELETE FROM {table} WHERE tenant_id = :t AND product_id = :p", p=pid, t=env["tenant_id"])

    async def books() -> tuple:
        return tuple([await imp.account(env, role) for role in ("inventory", "cogs", "opening_equity")])

    async with imp._client() as c:
        if opened:
            assert (await c.post("/accounting/opening", json={}, headers=env["h"]["accountant"])).status_code in (200, 201)
        inventory, cogs, equity = await books()
        await _sale(env, items=[imp.SaleItemCreate(product_id=pid, qty=D(2), unit_price=D(100))])
        files = []
        third = uuid.uuid4()
        await imp._sql(env, "INSERT INTO warehouses (id, tenant_id, code, name, is_active) VALUES (:i, :t, :c, 'فرع ٣', true)", i=third, t=env["tenant_id"], c=f"W3-{third.hex[:6]}")
        for branch, qty in ((env["warehouse2_id"], "5"), (third, "4")):
            name = await imp._one(env, "SELECT name FROM warehouses WHERE id = :w", w=branch)
            files.append((await imp.run(c, "/products/import", imp.xlsx(["الاسم", "الباركود", "السعر", f"الرصيد الافتتاحي — {name}"], [["صنف", "B1", "100", qty]]), h))["batch_id"])
        await imp._sql(env, "UPDATE stock_movements SET id = :i WHERE tenant_id = :t AND product_id = :p AND movement_type::text = 'sale'",
                       i=uuid.UUID(("0" if lowest == "sale" else "f") * 8 + str(uuid.uuid4())[8:]), p=pid, t=env["tenant_id"])
        assert (await c.put(f"/products/{pid}", json={"cost_price": "60"}, headers=h)).status_code == 200
        came = 540 if opened else 0  # before the opening entry, the books have none of what came in
        assert await books() == (inventory + came - 120, cogs + 120, equity - came)
        for batch, left in ((files[1], came and 300), (files[0], 0)):
            r = await c.post(f"/products/import/history/{batch}/undo", headers=h)
            assert r.status_code == 200, r.text
            assert await books() == (inventory + left - 120, cogs + 120, equity - left)
    said = await imp._sql(env, "SELECT memo FROM acc_entries WHERE source_type = 'stock_movement' AND event <> 'cost'")
    assert [m.memo for m in said] == ["تراجع عن استيراد من ملف «list.xlsx»"] * (2 if opened else 0)
    if opened:
        assert await _stock_difference(env) == 0


def _lowest(first: bool, movement_id) -> uuid.UUID:
    return uuid.UUID(("0" if first else "f") * 8 + str(movement_id)[8:])


@pytest.mark.parametrize("own_lowest", [True, False])
@pytest.mark.parametrize("books_first", [True, False])
@pytest.mark.parametrize("story", ["cancelled", "part returned first", "cost after the cancel", "corrected first", "website order"])
async def test_a_cancelled_sale_takes_its_first_cost_with_it(story, books_first, own_lowest):
    """Sold without a cost, which is typed later: the cost is in one entry for all the product did, filed under one of its
    movements. Whichever that is, a sale cancelled leaves nothing of its own there, as in a shop that knew the cost from the start."""
    late, known = await _shop(0), await _shop(COST)
    for env in (late, known):
        if books_first:
            await _start_books(env)
        await _sell(env, 1)
        if story == "website order":
            sold = await site._order(env["order"])
            for stage in ("confirmed", "completed"):
                await site._move(env, sold, stage)
        else:
            sold = await _sell(env, 2)
        for m in await _sql(late, "SELECT id, sale_id, ref_id FROM stock_movements WHERE tenant_id = :t AND product_id = :p", t=late["tenant_id"], p=late["pid"]) if env is late else []:
            await _sql(late, "UPDATE stock_movements SET id = :n WHERE tenant_id = :t AND id = :i", t=late["tenant_id"], i=m.id,
                       n=_lowest((str(sold) in (str(m.sale_id), str(m.ref_id))) == own_lowest, m.id))
        if story == "cost after the cancel":
            await _call(env, "PUT", f"/sales/{sold}/cancel")
        await _learn(env, "typed")
        if story == "corrected first":
            await _call(env, "PUT", f"/products/{env['pid']}", cost_price="80")
        if story == "part returned first":
            await _call(env, "POST", f"/sales/{sold}/partial-return", items=[{"product_id": str(env["pid"]), "qty": 1}])
            await _call(env, "PUT", f"/sales/{sold}/cancel", ok=400)  # what is left of it is returned, never cancelled
            await _call(env, "POST", f"/sales/{sold}/return")
        elif story == "website order":  # back a stage: its goods are still with the courier, and then delivered after all
            await site._move(env, sold, "out_for_delivery", internal_note="رجع")
        elif story != "cost after the cancel":
            await _call(env, "PUT", f"/sales/{sold}/cancel")
    assert await _books(late) == await _books(known)
    assert (await _books(late))["cogs"] == COST
    if story == "website order":
        for env in (late, known):
            order, = await _sql(env, "SELECT id FROM storefront_orders WHERE tenant_id = :t", t=env["tenant_id"])
            for stage in ("completed", "out_for_delivery"):  # a second invoice, which has the cost itself
                await site._move(env, order.id, stage, **({"internal_note": "رجع"} if stage != "completed" else {}))
        assert await _books(late) == await _books(known)
    if not books_first:
        for env in (late, known):
            await _start_books(env)
        assert await _books(late) == await _books(known)
    assert await _stock_difference(late) == await _stock_difference(known) == 0


@pytest.mark.parametrize("own_lowest", [True, False])
async def test_a_branch_with_a_part_in_a_shared_first_cost_is_not_reset(own_lowest):
    """Whichever branch's movement the entry is under. A branch with nothing of its own in it still is."""
    env = await _shop(0)
    await _sell(env, 1)  # the books have begun
    damaged, holds, stocked = [uuid.uuid4() for _ in range(3)]
    for n, branch in enumerate((damaged, holds, stocked)):
        await _sql(env, "INSERT INTO warehouses (id, tenant_id, code, name, is_active) VALUES (:i, :t, :c, :n, true)",
                   i=branch, t=env["tenant_id"], c=f"R{n}-{branch.hex[:6]}", n=f"فرع {n}")
        await _call(env, "POST", "/stock/movements", product_id=str(env["pid"]), warehouse_id=str(branch), movement_type="opening_stock", qty=10, note="أول رصيد")
        if branch != stocked:
            await _call(env, "POST", "/stock/movements", product_id=str(env["pid"]), warehouse_id=str(branch), movement_type="damage", qty=2, note="اتكسر")
    for m in await _sql(env, "SELECT id, warehouse_id FROM stock_movements WHERE tenant_id = :t AND product_id = :p", t=env["tenant_id"], p=env["pid"]):
        await _sql(env, "UPDATE stock_movements SET id = :n WHERE tenant_id = :t AND id = :i", t=env["tenant_id"], i=m.id,
                   n=_lowest(m.warehouse_id == (damaged if own_lowest else holds), m.id))
    await _learn(env, "typed")
    before = await _books(env)
    assert before["inventory_loss"] == 4 * COST

    async with _client() as c:
        for branch in (damaged, holds):
            r = await c.delete("/stock/movements", params={"warehouse_id": str(branch)}, headers=env["h"])
            assert r.status_code == 409 and "مُرحّلة في الدفاتر" in r.text and "استخدم تسوية المخزون" in r.text, r.text
        r = await c.delete("/stock/movements", params={"warehouse_id": str(stocked)}, headers=env["h"])
        assert r.status_code == 204, r.text
    assert await _books(env) == before
    assert {r.warehouse_id for r in await _sql(env, "SELECT DISTINCT warehouse_id FROM stock_balances WHERE tenant_id = :t AND product_id = :p AND qty <> 0",
                                               t=env["tenant_id"], p=env["pid"])} >= {damaged, holds}
