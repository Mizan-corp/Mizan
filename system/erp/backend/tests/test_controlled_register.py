"""The register of controlled medicines, when what was dispensed comes back (pharmacy/register.py): a returned medicine and a
cancelled sale still read as dispensed (QA on r708, 31 December 2026)."""
import uuid
from datetime import timedelta

from app.activities.pharmacy.modules.pharmacy import register
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from tests.test_order_is_a_sale import _sql
from tests.test_pharmacy_counts import _call, _sell
from tests.test_prescription_every_road import CONTROLLED, PRESCRIPTION, _pharmacy, cleanup_db_connections, pytestmark  # noqa: F401

async def _lines(env) -> list[dict]:
    return [dict(r) for r in await _sql(env, "SELECT * FROM pharmacy_controlled_logs WHERE tenant_id = :t ORDER BY logged_at, batch_number", t=env["tenant_id"])]


async def _written(env) -> list[tuple]:
    return [tuple(r.values()) for r in await _sql(env, "SELECT log_id, sale_id, kind, batch_number, quantity, done_by, done_at FROM pharmacy_controlled_returns "
                                                       "WHERE tenant_id = :t ORDER BY done_at, batch_number", t=env["tenant_id"])]


async def _dispensed() -> tuple[dict, dict]:
    """Three boxes of a controlled medicine on one prescription: two of the batch that expires first, and one of the next."""
    env = await _pharmacy(**CONTROLLED)
    await _sql(env, "INSERT INTO batches_lots (id, tenant_id, product_id, warehouse_id, batch_number, expiry_date, qty, status) "
                    "VALUES (gen_random_uuid(), :t, :p, :w, 'B-0', :e, 2, 'active')",
               t=env["tenant_id"], p=env["product_id"], w=env["warehouse_id"], e=clock.today() + timedelta(days=60))
    return env, await _sell(env, env["product_id"], 3, extra=PRESCRIPTION)


async def test_a_return_is_said_under_its_line_which_stays_as_it_was():
    env, sale = await _dispensed()
    before = await _lines(env)
    assert [(r["batch_number"], r["quantity"]) for r in before] == [("B-0", 2), ("B-1", 1)]
    one = {"items": [{"product_id": str(env["product_id"]), "qty": 1}]}
    papers = [(await _call(env, "POST", f"/sales/{sale['id']}/partial-return", json=one))["doc_number"] for _ in range(3)]
    assert await _lines(env) == before  # nothing here reads as another dispensing, on an older page either

    said = await _call(env, "GET", "/pharmacy/controlled-log")
    assert len(said) == 2
    for line in said:  # each batch's own come back to it, and never more than it gave
        assert {(b["kind"], b["by"], b["batch_number"], b["quantity"]) for b in line["came_back"]} == {("return", "Owner", line["batch_number"], 1)}
        assert sum(b["quantity"] for b in line["came_back"]) == line["quantity"]
    assert sorted(b["invoice_number"] for line in said for b in line["came_back"]) == sorted(papers)
    shelf = {r["batch_number"]: r["qty"] for r in await _sql(env, "SELECT batch_number, qty FROM batches_lots WHERE product_id = :p", p=env["product_id"])}
    assert shelf == {"B-0": 2, "B-1": 50}


async def test_a_cancelled_sale_says_so_even_with_the_module_off():
    env, sale = await _dispensed()
    before = await _lines(env)
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'pharmacy' WHERE id = :t", t=env["tenant_id"])
    await _call(env, "PUT", f"/sales/{sale['id']}/cancel")
    await _sql(env, "UPDATE tenants SET active_modules = active_modules || '[\"pharmacy\"]' WHERE id = :t", t=env["tenant_id"])
    assert await _lines(env) == before
    said = await _call(env, "GET", "/pharmacy/controlled-log")
    assert [[(b["kind"], b["by"], b["batch_number"], b["quantity"], b["invoice_number"]) for b in line["came_back"]] for line in said] == [
        [("cancel", "Owner", line["batch_number"], line["quantity"], sale["invoice_number"])] for line in said]


async def test_what_came_back_before_is_written_once_with_its_date_and_person():
    env, sale = await _dispensed()
    await _call(env, "POST", f"/sales/{sale['id']}/partial-return", json={"items": [{"product_id": str(env["product_id"]), "qty": 3}]})
    second = await _sell(env, env["product_id"], 1, extra=PRESCRIPTION)
    await _call(env, "PUT", f"/sales/{second['id']}/cancel")
    await _sell(env, env["product_id"], 1, extra=PRESCRIPTION)  # still out
    written = await _written(env)
    assert [w[2] for w in written] == ["return", "return", "cancel"]
    await _sql(env, "DELETE FROM pharmacy_controlled_returns WHERE tenant_id = :t", t=env["tenant_id"])
    # Of the second nobody is recorded: its movement has no name, and none is made up.
    await _sql(env, "UPDATE stock_movements SET created_by = NULL, created_at = created_at - interval '3 days' WHERE tenant_id = :t AND sale_id = :s AND ref_type = 'sale_cancel'",
               t=env["tenant_id"], s=uuid.UUID(second["id"]))
    for _ in range(2):  # running it again changes nothing
        async with AsyncSessionLocal() as s:  # as migrations run: in no workspace
            await register.write_what_came_back(s)
            await s.commit()
    cancelled, *returned = await _written(env)
    assert returned == written[:2]
    assert cancelled == (*written[2][:5], None, written[2][6] - timedelta(days=3))
    said = [b for line in await _call(env, "GET", "/pharmacy/controlled-log") for b in line["came_back"]]
    assert sorted((b["kind"], b["by"] or "") for b in said) == [("cancel", ""), ("return", "Owner"), ("return", "Owner")]


async def test_a_sale_that_says_cancelled_with_nothing_back_in_stock_is_left_out():
    """Where the stock doesn't say the medicine came back, nor does the register."""
    env, sale = await _dispensed()
    await _sql(env, "UPDATE sales SET status = 'cancelled' WHERE tenant_id = :t AND id = :s", t=env["tenant_id"], s=uuid.UUID(sale["id"]))
    async with AsyncSessionLocal() as s:
        await register.write_what_came_back(s)
        await s.commit()
    assert await _written(env) == []


async def test_a_medicine_that_isnt_controlled_writes_nothing():
    env = await _pharmacy(requires_prescription=True)
    sale = await _sell(env, env["product_id"], 1, extra=PRESCRIPTION)
    await _call(env, "PUT", f"/sales/{sale['id']}/cancel")
    assert await _lines(env) == [] and await _written(env) == []
