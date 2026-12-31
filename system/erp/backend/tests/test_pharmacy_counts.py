"""A pharmacy records its stock by counting it, as every shop does. Nobody reads a batch number and a date off each box
while counting, so what a count finds goes in without them and is sold; the medicines that lack them are listed, and
written there. A controlled one waits for that. What a supplier delivers still comes in with both."""
import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.activities.pharmacy.modules.batches import service as batches
from app.platform.tenancy import clock
from tests.midday import midday  # noqa: F401
from tests.test_offline_last_day import _offer
from tests.test_order_is_a_sale import _sql
from tests.test_prescription_every_road import CONTROLLED, PRESCRIPTION, _client, _pharmacy, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_ready_sales_pos import _grant

PLAIN = {"requires_prescription": False}
SOON, LATER = clock.today() + timedelta(days=40), clock.today() + timedelta(days=400)
WHERE = "اكتبهم من صفحة الصيدلية، «التشغيلات والصلاحية»"


async def _call(env, method: str, path: str, expect=200, h=None, **sent):
    async with _client() as c:
        r = await c.request(method, path, headers=h or env["h"], **sent)
    assert r.status_code == expect, (path, r.status_code, r.text)
    return r.json()


async def _medicine(env, name="بنادول", **extra) -> str:
    """A medicine nobody has counted yet."""
    return (await _call(env, "POST", "/products", json={
        "name": name, "unit": "علبة", "retail_price": "45", "cost_price": "30", "barcode": f"62{uuid.uuid4().int % 10**11:011d}", "extra": extra}))["id"]


async def _count(env, expect=200, **products) -> list:
    return (await _call(env, "POST", "/inventory/stock/counts", expect, json={
        "warehouse_id": str(env["warehouse_id"]), "items": [{"product_id": p, "qty": str(q)} for p, q in products.items()]}))["items"]


async def _shelf(env, product) -> dict:
    """What each batch holds; the one for goods without a batch number is «—»."""
    rows = await _sql(env, "SELECT batch_number, qty FROM batches_lots WHERE product_id = :p AND qty > 0", p=product)
    return {r["batch_number"]: r["qty"] for r in rows}


async def _balance(env, product) -> D:
    return (await _sql(env, "SELECT qty FROM stock_balances WHERE product_id = :p AND warehouse_id = :w", p=product, w=env["warehouse_id"]))[0]["qty"]


async def _sell(env, product, qty, expect=200, **more):
    price = "114" if str(product) == str(env["product_id"]) else "45"
    return await _call(env, "POST", "/sales", expect, json={
        "warehouse_id": str(env["warehouse_id"]), "items": [{"product_id": str(product), "qty": str(qty), "unit_price": price}], **more})


async def _undated(env, **params) -> dict:
    return await _call(env, "GET", "/modules/batches/undated", params=params)


async def _write(env, row, expect=200, **said):
    body = {"batch_number": "N-1", "expiry_date": LATER.isoformat(), "seen": row["qty"], **said}
    return await _call(env, "POST", f"/modules/batches/{row['id']}/date", expect, json=body)


async def test_what_a_count_finds_is_in_stock_and_is_sold():
    env = await _pharmacy(**PLAIN)
    new = await _medicine(env)
    first, = await _count(env, **{new: 10})
    assert (first["status"], first["first"]) == ("saved", True)
    assert await _shelf(env, new) == {"—": 10}
    await _sell(env, new, 1)
    again, = await _count(env, **{new: 12})  # 9 were left
    assert D(again["difference"]) == 3
    assert (await _shelf(env, new), await _balance(env, new)) == ({"—": 12}, 12)


async def test_dated_batches_are_sold_first_and_a_shortage_is_theirs_first():
    env = await _pharmacy(**PLAIN)
    drug = str(env["product_id"])  # 50 of batch B-1
    await _count(env, **{drug: 54})
    assert await _shelf(env, drug) == {"B-1": 50, "—": 4}
    await _count(env, **{drug: 52})
    assert await _shelf(env, drug) == {"B-1": 48, "—": 4}
    sale = await _sell(env, drug, 49)
    assert await _shelf(env, drug) == {"—": 3}
    line, = await _sql(env, "SELECT extra FROM sale_items WHERE sale_id = :s", s=uuid.UUID(sale["id"]))
    assert [(b["batch_number"], D(str(b["qty"]))) for b in line["extra"]["batches"]] == [("B-1", 48), ("—", 1)]
    await _count(env, **{drug: 0})
    assert (await _shelf(env, drug), await _balance(env, drug)) == ({}, 0)


async def test_a_stocktake_that_was_stuck_at_its_approval_gets_through(monkeypatch):
    env = await _pharmacy(**PLAIN)
    new, drug = await _medicine(env), str(env["product_id"])
    url, now = "/inventory/stocktakes", datetime.now(UTC).isoformat()
    st = (await _call(env, "POST", url, 201, json={"warehouse_id": str(env["warehouse_id"]), "scope": "all"}))["id"]
    await _call(env, "POST", f"{url}/{st}/entries", json={"sent_at": now, "products": [], "entries": [
        {"id": str(uuid.uuid4()), "product_id": p, "op": "set", "qty": q, "counted_at": now} for p, q in ((new, "12"), (drug, "53"))]})

    async def approve(expect):
        seen = (await _call(env, "GET", f"{url}/{st}/review"))["version"]
        return await _call(env, "POST", f"{url}/{st}/approve", expect, json={"version": seen, "without_phones": True})

    receive = batches.receive
    with monkeypatch.context() as before:
        before.setattr(batches, "receive", lambda db, movement, lot, required, **_: receive(db, movement, lot, required))  # as it was
        assert "رقم التشغيلة" in (await approve(422))["detail"]
    assert (await approve(200))["status"] == "approved"
    assert (await _shelf(env, new), await _shelf(env, drug)) == ({"—": 12}, {"B-1": 50, "—": 3})
    assert (await _undated(env, page_size=1))["total"] == 2


async def _approve(env, **found) -> dict:
    """A stocktake of the branch that found these, approved."""
    url, now = "/inventory/stocktakes", datetime.now(UTC).isoformat()
    st = (await _call(env, "POST", url, 201, json={"warehouse_id": str(env["warehouse_id"]), "scope": "all"}))["id"]
    await _call(env, "POST", f"{url}/{st}/entries", json={"sent_at": now, "products": [], "entries": [
        {"id": str(uuid.uuid4()), "product_id": p, "op": "set", "qty": str(q), "counted_at": now} for p, q in found.items()]})
    seen = (await _call(env, "GET", f"{url}/{st}/review"))["version"]
    return await _call(env, "POST", f"{url}/{st}/approve", json={"version": seen, "without_phones": True})


async def test_a_stocktake_that_finds_less_than_the_batches_say_is_approved():
    """The balance is 50 and the batches hold 44, as an older sale could leave them: 48 are missing."""
    env = await _pharmacy(**PLAIN)
    drug = str(env["product_id"])
    await _sql(env, "UPDATE batches_lots SET qty = 44 WHERE tenant_id = :t AND product_id = :p", t=env["tenant_id"], p=env["product_id"])
    assert (await _approve(env, **{drug: 2}))["status"] == "approved"
    assert (await _balance(env, drug), await _shelf(env, drug)) == (2, {"B-1": 2})
    await _sell(env, drug, 2)  # what the count found is there to sell
    # None in the batches at all.
    await _sql(env, "UPDATE stock_balances SET qty = 9 WHERE tenant_id = :t AND product_id = :p", t=env["tenant_id"], p=env["product_id"])
    assert (await _approve(env, **{drug: 4}))["status"] == "approved"
    assert (await _balance(env, drug), await _shelf(env, drug)) == (4, {})


async def test_what_a_count_missed_and_the_next_finds_goes_back_to_its_batches():
    env = await _pharmacy(**PLAIN)
    drug = str(env["product_id"])
    await _count(env, **{drug: 57})  # 50 of B-1 and 7 with no date
    await _sql(env, "INSERT INTO batches_lots (id, tenant_id, product_id, warehouse_id, batch_number, expiry_date, qty, status) "
                    "VALUES (gen_random_uuid(), :t, :p, :w, 'OLD', :e, 5, 'active')",
               t=env["tenant_id"], p=env["product_id"], w=env["warehouse_id"], e=clock.today() - timedelta(days=9))
    await _sql(env, "UPDATE stock_balances SET qty = 62 WHERE tenant_id = :t AND product_id = :p", t=env["tenant_id"], p=env["product_id"])
    await _approve(env, **{drug: 56})  # the 5 that expired, set aside, and one more
    assert await _shelf(env, drug) == {"B-1": 49, "—": 7}
    await _approve(env, **{drug: 59})  # 3 of them are found: they are taken for the expired ones first
    assert await _shelf(env, drug) == {"OLD": 3, "B-1": 49, "—": 7}
    await _count(env, **{drug: 64})  # the 2 expired left, the one of B-1, and 2 nobody knew of
    assert (await _balance(env, drug), await _shelf(env, drug)) == (64, {"OLD": 5, "B-1": 50, "—": 9})
    said = (await _sell(env, drug, 60, 409))["detail"]
    assert "5" in said and "صلاحيتها منتهية" in said, said
    await _sell(env, drug, 59)
    assert await _shelf(env, drug) == {"OLD": 5}


async def test_what_is_delivered_or_typed_in_still_needs_its_batch_and_date():
    env = await _pharmacy(**PLAIN)
    new = await _medicine(env)
    move = {"product_id": new, "warehouse_id": str(env["warehouse_id"]), "movement_type": "opening_stock", "qty": "5", "unit_cost": "30"}
    assert "رقم التشغيلة" in (await _call(env, "POST", "/stock/movements", 422, json=move))["detail"]
    line = {"product_id": new, "qty": "5"}
    for said in ({"expiry_date": SOON.isoformat()}, {"batch_number": "A-1"}):  # half of it, in a count too
        await _call(env, "POST", "/inventory/stock/counts", 422, json={"warehouse_id": str(env["warehouse_id"]), "items": [{**line, **said}]})
    assert await _shelf(env, new) == {}


async def _at_the_till(env, product) -> list[dict]:
    """What the till knows of a medicine: from its list, from a scan, and from what the device keeps."""
    w = {"warehouse_id": str(env["warehouse_id"])}
    code = (await _sql(env, "SELECT barcode FROM products WHERE id = :p", p=product))[0]["barcode"]
    listed = next(p for p in (await _call(env, "GET", "/products", params={**w, "for_sale": "true", "page_size": 50}))["items"] if p["id"] == str(product))
    scanned = await _call(env, "GET", f"/pos/scan/{code}", params=w)
    kept = next(p for p in (await _call(env, "GET", "/pos/offline", params=w))["products"] if p["id"] == str(product))
    return [{k: D(str(p.get(k) or 0)) for k in ("current_qty", "undated_qty", "needs_date_qty")}
            for p in (listed, {**scanned["product"], "current_qty": scanned["available"]}, kept)]


async def test_the_till_knows_how_many_have_no_date():
    env = await _pharmacy(**PLAIN)
    drug = env["product_id"]
    await _sql(env, "UPDATE products SET barcode = '6220001112223' WHERE id = :p", p=drug)
    await _count(env, **{str(drug): 54})
    assert await _at_the_till(env, drug) == [{"current_qty": 54, "undated_qty": 4, "needs_date_qty": 0}] * 3


async def test_a_controlled_medicine_waits_for_its_batch_and_date():
    env = await _pharmacy(**CONTROLLED)
    drug = env["product_id"]
    await _sql(env, "UPDATE products SET barcode = '6220001112223' WHERE id = :p", p=drug)
    await _count(env, **{str(drug): 60})
    assert await _at_the_till(env, drug) == [{"current_qty": 50, "undated_qty": 0, "needs_date_qty": 10}] * 3
    said = (await _sell(env, drug, 55, 409, extra=PRESCRIPTION))["detail"]
    assert WHERE in said and "10" in said, said
    await _sell(env, drug, 50, extra=PRESCRIPTION)  # the dated ones
    row, = (await _undated(env))["items"]
    assert (row["is_controlled"], D(row["qty"])) == (True, 10)
    await _write(env, row, qty="4")
    await _sell(env, drug, 4, extra=PRESCRIPTION)
    assert await _shelf(env, drug) == {"—": 6}
    logged = await _sql(env, "SELECT batch_number, quantity FROM pharmacy_controlled_logs WHERE product_id = :p ORDER BY logged_at", p=drug)
    assert [tuple(r.values()) for r in logged] == [("B-1", 50), ("N-1", 4)]


async def test_the_list_says_what_has_no_date_and_takes_it_for_all_or_some():
    env = await _pharmacy(**PLAIN)
    a, b = await _medicine(env, "أوجمنتين"), await _medicine(env, "بروفين")
    await _count(env, **{a: 10, b: 6, str(env["product_id"]): 50})
    found = await _undated(env)
    assert (found["total"], D(found["pieces"])) == (2, 16)
    assert [(r["product_name"], D(r["qty"]), r["warehouse_id"], r["unit"]) for r in found["items"]] == [
        ("أوجمنتين", 10, str(env["warehouse_id"]), "علبة"), ("بروفين", 6, str(env["warehouse_id"]), "علبة")]
    barcode = (await _sql(env, "SELECT barcode FROM products WHERE id = :p", p=uuid.UUID(b)))[0]["barcode"]
    for search in ("بروف", barcode):
        assert [r["product_id"] for r in (await _undated(env, search=search))["items"]] == [b]
    assert [len((await _undated(env, page_size=1, page=n))["items"]) for n in (1, 2, 3)] == [1, 1, 0]

    row = found["items"][0]
    assert D((await _write(env, row, qty="4", batch_number="A-1", expiry_date=SOON.isoformat()))["left"]) == 6
    assert await _shelf(env, a) == {"—": 6, "A-1": 4}
    row = (await _undated(env))["items"][0]
    await _write(env, row, qty="2", batch_number="A-1", expiry_date=SOON.isoformat())  # more of the same batch
    row = (await _undated(env))["items"][0]
    assert D((await _write(env, row, batch_number="A-2"))["left"]) == 0  # all the rest
    assert await _shelf(env, a) == {"A-1": 6, "A-2": 4}
    assert [r["product_id"] for r in (await _undated(env))["items"]] == [b]
    assert await _balance(env, uuid.UUID(a)) == 10  # nothing moved

    # Where each batch came from is still known: the count.
    lots = await _sql(env, "SELECT l.batch_number, SUM(m.qty) AS qty, l.qty AS holds FROM batches_lots l JOIN batches_lot_movements m ON m.lot_id = l.id "
                           "WHERE l.product_id = :p GROUP BY l.id", p=uuid.UUID(a))
    assert all(r["qty"] == r["holds"] for r in lots) and len(lots) == 3
    told = await _sql(env, "SELECT details FROM audit_log WHERE entity_type = 'batch' AND entity_id = :p ORDER BY created_at", p=uuid.UUID(a))
    assert [(d["product"], d["batch_number"], D(d["qty"])) for d in (json.loads(r["details"]) if isinstance(r["details"], str) else r["details"] for r in told)] == [
        ("أوجمنتين", "A-1", 4), ("أوجمنتين", "A-1", 2), ("أوجمنتين", "A-2", 4)]


async def test_a_date_that_cant_be_right_is_refused_and_nothing_changes():
    env = await _pharmacy(**PLAIN)
    drug = str(env["product_id"])
    await _count(env, **{drug: 54})
    row, = (await _undated(env))["items"]
    for expect, said in ((422, {"batch_number": "B-1"}),  # that batch has another date
                         (422, {"batch_number": "—"}), (422, {"batch_number": " "}), (422, {"qty": "0"}), (400, {"qty": "5"}),
                         (409, {"seen": "3"})):  # sold, or written by somebody else, since he looked
        await _write(env, row, expect, **said)
    dated = (await _sql(env, "SELECT id FROM batches_lots WHERE batch_number = 'B-1' AND product_id = :p", p=env["product_id"]))[0]["id"]
    await _write(env, {**row, "id": str(dated)}, 409, seen="50")  # it has its date
    assert await _shelf(env, drug) == {"B-1": 50, "—": 4}


async def test_an_expired_box_is_out_of_sale_once_its_date_is_written():
    env = await _pharmacy(**PLAIN)
    new = await _medicine(env)
    await _count(env, **{new: 5})
    row, = (await _undated(env))["items"]
    await _write(env, row, qty="2", expiry_date=(clock.today() - timedelta(days=1)).isoformat())
    assert (await _call(env, "GET", "/pharmacy/summary"))["expired_batches"] == 1
    await _sell(env, new, 4, 409)
    await _sell(env, new, 3)
    assert "العلبتين صلاحيتهم منتهية" in (await _sell(env, new, 1, 409))["detail"]
    assert await _shelf(env, new) == {"N-1": 2}


async def test_the_expiry_figures_say_what_they_cant_judge():
    env = await _pharmacy(**PLAIN)
    await _count(env, **{str(env["product_id"]): 54, await _medicine(env): 7})
    s = await _call(env, "GET", "/pharmacy/summary")
    assert (s["undated_products"], D(s["undated_pieces"]), s["expired_batches"]) == (2, 11, 0)


async def test_only_who_works_with_the_branchs_stock_writes_a_date():
    env = await _pharmacy(**PLAIN)
    new = await _medicine(env)
    await _count(env, **{new: 5})
    row, = (await _undated(env))["items"]
    from app.db.base import AsyncSessionLocal
    from app.platform.auth.models.user import User
    from app.platform.tenancy.context import bind_tenant
    from tests.test_ready_sales_pos import _headers

    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        cashier = User(id=uuid.uuid4(), tenant_id=env["tenant_id"], username=f"c_{uuid.uuid4().hex[:8]}", full_name="كاشير", role="cashier",
                       password_hash="x", is_active=True)
        s.add(cashier)
        await s.flush()
        await _grant(s, cashier.id, env["tenant_id"], "cashier")
        await s.commit()
        theirs = _headers(cashier.id, env["tenant_id"])
    await _call(env, "POST", f"/modules/batches/{row['id']}/date", 403, h=theirs,
                json={"batch_number": "N-1", "expiry_date": LATER.isoformat(), "seen": row["qty"]})
    other = await _pharmacy(**PLAIN)
    await _call(other, "POST", f"/modules/batches/{row['id']}/date", 404,
                json={"batch_number": "N-1", "expiry_date": LATER.isoformat(), "seen": row["qty"]})
    assert await _shelf(env, new) == {"—": 5}


def _waited_sale(env, qty: int) -> dict:
    """What a till sends of a sale it kept half an hour ago, at the prices of an hour ago."""
    now = datetime.now(UTC)
    offer = _offer(env, now - timedelta(hours=1))
    return {"warehouse_id": str(env["warehouse_id"]), "local_id": str(uuid.uuid4()), "created_at": (now - timedelta(minutes=30)).isoformat(),
            "saved_seconds_ago": 1800, "items": [{"product_id": str(env["product_id"]), "qty": str(qty), "unit_price": "114", "offer": offer}]}


async def _missed(env, counted: int, sold: int, expect=200, **shelf):
    """`sold` boxes sold without a connection ten minutes ago, then a count that finds `counted`, then the sale arrives."""
    drug = str(env["product_id"])
    offer = _offer(env, datetime.now(UTC) - timedelta(minutes=20))
    sold_at = datetime.now(UTC) - timedelta(minutes=10)
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '1 hour' WHERE tenant_id = :t", t=env["tenant_id"])
    await _count(env, **{drug: counted})
    if shelf:
        await _sql(env, "UPDATE batches_lots SET expiry_date = :e WHERE tenant_id = :t AND product_id = :p", e=shelf["expiry"], t=env["tenant_id"], p=env["product_id"])
    return await _call(env, "POST", "/sales", expect, json={
        "warehouse_id": str(env["warehouse_id"]), "local_id": str(uuid.uuid4()), "created_at": sold_at.isoformat(), "saved_seconds_ago": 600,
        "items": [{"product_id": drug, "qty": str(sold), "unit_price": "114", "offer": offer}]})


@pytest.mark.parametrize("known", [False, True])
async def test_a_sale_a_count_missed_changes_neither_the_batches_nor_the_balance(known):
    """The count found the shelf without those boxes, so the batches lack them already."""
    env = await _pharmacy(**PLAIN)
    drug = env["product_id"]
    if known:  # its number was known before the sale
        await _sql(env, "UPDATE warehouse_product_status SET known_since = now() - interval '1 hour', counted_at = now() - interval '1 hour' WHERE tenant_id = :t AND product_id = :p",
                   t=env["tenant_id"], p=drug)
    sale = await _missed(env, counted=47, sold=3)
    assert (await _balance(env, drug), await _shelf(env, drug)) == (47, {"B-1": 47})
    line, = await _sql(env, "SELECT extra FROM sale_items WHERE sale_id = :s", s=uuid.UUID(sale["id"]))
    assert line["extra"]["batch_number"] == "B-1"


async def test_a_sale_of_the_last_boxes_is_recorded_after_a_count_found_none():
    env = await _pharmacy(**PLAIN)
    drug = env["product_id"]
    sale = await _missed(env, counted=0, sold=50)
    assert (await _balance(env, drug), await _shelf(env, drug)) == (0, {})
    line, = await _sql(env, "SELECT extra FROM sale_items WHERE sale_id = :s", s=uuid.UUID(sale["id"]))
    assert line["extra"]["batch_number"] == "—"


async def test_the_last_good_boxes_sold_before_a_count_that_found_only_expired_ones():
    """The sale is recorded with no batch, for somebody to look at; nothing that has expired leaves its batch."""
    env = await _pharmacy(**PLAIN)
    drug = env["product_id"]
    sale = await _missed(env, counted=47, sold=3, expiry=clock.today() - timedelta(days=1))
    assert (await _balance(env, drug), await _shelf(env, drug)) == (47, {"B-1": 47})
    line, = await _sql(env, "SELECT extra FROM sale_items WHERE sale_id = :s", s=uuid.UUID(sale["id"]))
    assert line["extra"]["batch_number"] == "—"
    look, = await _sql(env, "SELECT details::text AS said FROM audit_log WHERE tenant_id = :t AND entity_type = 'sold_short'", t=env["tenant_id"])
    assert D(json.loads(look["said"])["missing"]) == 3


async def test_the_last_box_sold_on_two_tills_of_a_pharmacy():
    """One sold it with a connection, the other without: the batches give what they have, and the count after puts both right."""
    env = await _pharmacy(**PLAIN)
    drug = str(env["product_id"])
    await _sql(env, "UPDATE warehouse_product_status SET known_since = now() - interval '2 hours', counted_at = now() - interval '2 hours' WHERE tenant_id = :t",
               t=env["tenant_id"])
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '1 hour' WHERE tenant_id = :t", t=env["tenant_id"])
    kept = _waited_sale(env, qty=3)
    await _sell(env, drug, 48)
    sale = await _call(env, "POST", "/sales", json=kept)
    assert (await _call(env, "POST", "/sales", json=kept))["id"] == sale["id"]
    assert (await _balance(env, drug), await _shelf(env, drug)) == (-1, {})
    line, = await _sql(env, "SELECT extra, unit_cost FROM sale_items WHERE sale_id = :s", s=uuid.UUID(sale["id"]))
    assert [(b["batch_number"], D(str(b["qty"]))) for b in line["extra"]["batches"]] == [("B-1", 2), ("—", 1)] and line["unit_cost"] > 0
    await _count(env, **{drug: 4})
    assert (await _balance(env, drug), await _shelf(env, drug)) == (4, {"—": 4})
