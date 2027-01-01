"""One rule says a product is low, on every screen (coordinator, after #555).

A tracked, active product is low when its stock in all branches together is at or below the reorder
point the owner set; with no point, only when it has run out. The inventory list and its badge, the
home's card, the system scan, the alert after a sale, the digest, the purchase suggestions and the
company overview each had a rule of their own: 5 units or fewer in one branch, `reorder_level` (5 on
every product nobody had set), `reorder_point`.

The same number is judged on each branch's shelf too: at zero there while others have it (`out_here`), or at
its point there while all together have enough (`low_here`). It needs a transfer, so it isn't among what is bought; the
home, the digest and the alerts count it.
"""
import os
import uuid

import pytest

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.models.stock_balance import StockBalance
from app.activities.general.modules.inventory.services.stock import mark_known
from app.db.base import AsyncSessionLocal
from app.platform.automation_worker.runner import run_job
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_c_stock_pur import _client, _env, _exec, _rows, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

# name: (reorder point, stock in A, stock in B, low, out in A)
SHOP = {
    "فوق الحد": (10, 6, 5, False, False),                # low in each branch, enough together
    "عند الحد": (10, 6, 4, True, False),
    "تحت الحد": (10, 0, 3, True, False),                 # low everywhere: buy, though A has none
    "من غير حد ومتوفر": (0, 1, 0, False, False),         # one unit left, no point set: not low
    "من غير حد ونفد": (0, 0, 0, True, False),
    "خلص في الفرع": (10, 0, 40, False, True),            # B has plenty: transfer
    "من غير حد وخلص في الفرع": (0, 0, 2, False, True),
    "لم يدخل الفرع": (0, None, 7, False, True),          # never stocked in A: nothing there either
}
LOW = {name for name, row in SHOP.items() if row[3]}
OUT_IN_A = {name for name, row in SHOP.items() if row[4]}
SHORT_IN_A = {*LOW, *OUT_IN_A, "فوق الحد"}
SHORT_IN_B = {*LOW, "فوق الحد", "من غير حد ومتوفر"}


async def _shop_env() -> dict:
    """The stock tests' workspace, without its product that has no stock at all (it would be low)."""
    env = await _env()
    await _exec(env, "UPDATE products SET stock_status = 'untracked' WHERE id = :p", p=env["other"])
    return env


async def _shop() -> tuple[dict, dict]:
    env = await _shop_env()  # its own product has stock and no point: not low
    ids = {}
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        rows = {**SHOP, "خدمة": (10, None, None), "موقوف": (10, 1, 0)}
        for name, (point, a, b, *_) in rows.items():
            p = Product(id=uuid.uuid4(), tenant_id=env["tenant_id"], name=name, name_en=f"EN {name}", code=f"L-{uuid.uuid4().hex[:8]}",
                        retail_price=10, cost_price=5, reorder_point=point, is_active=name != "موقوف",
                        stock_status="untracked" if name == "خدمة" else "tracked")
            s.add(p)
            await s.flush()
            ids[name] = p.id
            if name != "خدمة":  # counted in both branches: at zero where nothing came
                await mark_known(s, p.id, [env["a"], env["b"]])
            for warehouse, qty in (("a", a), ("b", b)):
                if qty is not None:
                    s.add(StockBalance(tenant_id=env["tenant_id"], product_id=p.id, warehouse_id=env[warehouse], qty=qty))
        await s.commit()
    return env, ids


async def _get(c, env, path, who="manager", **params):
    r = await c.get(path, params=params, headers=env["h"][who])
    assert r.status_code == 200, r.text
    return r.json()


async def _alerts(env, who) -> list:
    return await _rows(env, "SELECT title, body, body_en, data_json FROM notifications WHERE type = 'low_stock' AND user_id = :u ORDER BY created_at",
                       u=env["users"][who])


async def test_every_screen_counts_the_same_products_as_low():
    env, _ = await _shop()
    async with _client() as c:
        for branch, short in (("a", SHORT_IN_A), ("b", SHORT_IN_B)):
            rows = await _get(c, env, "/stock/low-stock", warehouse_id=str(env[branch]))
            assert {r["product_name"] for r in rows if r["state"] == "low"} == LOW, branch
            assert {r["product_name"] for r in rows} == short, branch
            counted = await _get(c, env, "/stock/low-stock/summary", warehouse_id=str(env[branch]))
            assert (counted["products"], counted["low"], [b["products"] for b in counted["branches"]]) == (len(short), len(LOW), [len(short)])
        every = await _get(c, env, "/stock/low-stock/summary")
        assert every["products"] == len(SHORT_IN_A | SHORT_IN_B) == 8 and every["low"] == 3
        assert [(b["name"], b["products"]) for b in every["branches"]] == [("المخزن أ", 7), ("المخزن ب", 5)]
        assert {r["name"] for r in await _get(c, env, "/purchases/suggestions")} == LOW
        overview = await _get(c, env, "/admin/overview")
        assert {r["name"] for r in overview["low_stock"]} == LOW
        assert (await c.post("/notifications/generate-system-alerts", headers=env["h"]["manager"])).status_code == 200
    [scan] = await _alerts(env, "manager")
    assert scan.data_json["count"] == len(LOW)
    assert scan.body_en.startswith("3 products at or below the reorder point: ")
    assert scan.body.endswith("في فرعين أصناف قرّبت تخلص أو خلصت: \u2068المخزن أ\u2069 (7)، \u2068المخزن ب\u2069 (5).")
    [branch] = await _alerts(env, "storekeeper")  # who works in A alone reads of A
    assert "المخزن أ" in branch.title and branch.body.startswith("7 أصناف في الفرع عند حد الطلب أو أقل، منها: ")

    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        assert (await run_job("generate_daily_metrics_digest", s))["status"] == "success"
    digest = (await _rows(env, "SELECT body, body_en FROM notifications WHERE type = 'system' ORDER BY created_at DESC LIMIT 1"))[0]
    assert "محتاج توريد: 8 أصناف عند حد الطلب أو أقل." in digest.body  # as the home says of every branch
    assert digest.body_en.endswith("8 items reached their reorder point or ran out and need restocking.")


async def test_a_product_out_in_one_branch_is_marked_there_and_not_low():
    env, _ = await _shop()
    async with _client() as c:
        here = await _get(c, env, "/stock/low-stock", warehouse_id=str(env["a"]))
        there = await _get(c, env, "/stock/low-stock", warehouse_id=str(env["b"]))
    assert {r["product_name"] for r in here if r["state"] == "out_here"} == OUT_IN_A
    # In B, only the product A alone holds; the shared env's own have stock in both or in A.
    assert "من غير حد ومتوفر" in {r["product_name"] for r in there if r["state"] == "out_here"}
    assert not OUT_IN_A & {r["product_name"] for r in there if r["state"] == "out_here"}
    for rows in (here, there):  # 6 and 5 of it against a point of 10, and 11 in all
        assert {r["product_name"] for r in rows if r["state"] == "low_here"} == {"فوق الحد"}
    # Low ones first, and each row has this branch's quantity beside the total and the point.
    assert [r["state"] for r in here] == sorted((r["state"] for r in here), key=["low", "out_here", "low_here"].index)
    row = next(r for r in here if r["product_name"] == "تحت الحد")
    assert (float(row["current_qty"]), float(row["total_qty"]), float(row["reorder_point"])) == (0, 3, 10)
    assert row["name_en"] == "EN تحت الحد"


async def test_the_alert_after_a_sale_follows_the_same_rule():
    from app.activities.general.modules.inventory.services.stock import check_low_stock_and_notify

    env, ids = await _shop()

    async def alert(*names):
        current_tenant_id.set(env["tenant_id"])
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            await check_low_stock_and_notify(s, env["tenant_id"], [ids[n] for n in names], env["a"])
        return await _alerts(env, "manager")

    assert await alert("فوق الحد", "من غير حد ومتوفر", "خلص في الفرع", "خدمة") == []
    note = (await alert("فوق الحد", "عند الحد", "من غير حد ونفد"))[0]
    assert set(note.data_json["items"]) == {str(ids["عند الحد"]), str(ids["من غير حد ونفد"])}
    assert "\u2068عند الحد\u2069 (فاضل 10)" in note.body  # what all branches have, not this one's 6
    assert note.body_en.startswith("2 products at or below the reorder point: ")

    # The first sale left two of A's shelves short, and A's storekeeper heard it. The second came within the four hours.
    [told] = await _alerts(env, "storekeeper")
    assert set(told.data_json["items"]) == {str(ids["فوق الحد"]), str(ids["خلص في الفرع"])}
    assert "\u2068فوق الحد\u2069 (فاضل 6)" in told.body and "المخزن أ" in told.title


async def test_the_scan_counts_beyond_what_it_lists():
    env = await _shop_env()
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        s.add_all([Product(id=uuid.uuid4(), tenant_id=env["tenant_id"], name=f"ناقص {n}", code=f"N-{uuid.uuid4().hex[:8]}",
                           retail_price=1, cost_price=1, stock_status="tracked", is_active=True) for n in range(60)])
        await s.commit()
    async with _client() as c:
        await c.post("/notifications/generate-system-alerts", headers=env["h"]["manager"])
    [note] = await _alerts(env, "manager")
    assert note.data_json["count"] == 60  # it said 50, the length of the list it read
    assert note.body.startswith("60 صنف عند حد الطلب أو أقل، منها: ")
    assert note.body_en.startswith("60 products at or below the reorder point, including: ")


async def test_a_shop_of_one_place_reads_what_it_always_did():
    env, _ = await _shop()
    for table in ("stock_movements", "stock_balances", "warehouse_product_status"):
        await _exec(env, f"DELETE FROM {table} WHERE tenant_id = :t AND warehouse_id = :w", w=env["b"])
    await _exec(env, "DELETE FROM warehouses WHERE tenant_id = :t AND id = :w", w=env["b"])
    async with _client() as c:
        rows = await _get(c, env, "/stock/low-stock", warehouse_id=str(env["a"]))
        assert {r["state"] for r in rows} == {"low"}
        summary = await _get(c, env, "/stock/low-stock/summary")
        assert summary["products"] == summary["low"] == len(rows)
        await c.post("/notifications/generate-system-alerts", headers=env["h"]["manager"])
    [boss], [keeper] = await _alerts(env, "manager"), await _alerts(env, "storekeeper")
    assert boss.body == keeper.body and "أصناف قرّبت تخلص أو خلصت" not in boss.body, "there are no branches to name"


async def test_a_storekeeper_still_sees_only_their_branch():
    env, _ = await _shop()
    async with _client() as c:
        assert (await c.get("/stock/low-stock", params={"warehouse_id": str(env["b"])}, headers=env["h"]["storekeeper"])).status_code == 403
        assert (await c.get("/stock/low-stock/summary", params={"warehouse_id": str(env["b"])}, headers=env["h"]["storekeeper"])).status_code == 403
        rows = await _get(c, env, "/stock/low-stock", who="storekeeper", warehouse_id=str(env["a"]))
        assert [b["name"] for b in (await _get(c, env, "/stock/low-stock/summary", who="storekeeper"))["branches"]] == ["المخزن أ"]
    assert {r["product_name"] for r in rows if r["state"] == "low"} == LOW


async def test_the_demo_shop_has_something_low():
    """Its products had stock but stayed untracked, which no receipt leaves: none could be low."""
    from random import Random
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from app.activities.general.modules.inventory import seed

    rows: list = []
    db = SimpleNamespace(add_all=rows.extend, add=rows.append, flush=AsyncMock())
    ctx = SimpleNamespace(rng=Random(7), new_id=uuid.uuid4, n_products=24, warehouses=[SimpleNamespace(id=uuid.uuid4())], products=[],
                          catalog=[("بقالة", ["أرز", "سكر", "زيت", "شاي"])], names_en={}, scale=Mock())
    await seed.seed_catalog(db, ctx)
    await seed.seed_stock(db, ctx)
    assert {p.stock_status for p in ctx.products} == {"tracked"}
    stock = {b.product_id: b.qty for b in rows if isinstance(b, StockBalance)}
    low = [p for p in ctx.products if stock[p.id] <= p.reorder_point]
    assert 0 < len(low) < len(ctx.products) / 2
