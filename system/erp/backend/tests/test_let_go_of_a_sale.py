"""A sale a till kept and the server refused, taken off the device (pos/let_go.py): written down, and never money."""
import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from app.activities.general.modules.sales.services.record import of_request
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.clock import today
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_ready_sales_pos import _body, _client, _env, _sql, cleanup_db_connections, pytestmark  # noqa: F401

URL = "/pos/offline/let-go"


def _kept(env, **kw) -> dict:
    return {"local_id": str(uuid.uuid4()), "warehouse_id": str(env["wh"]), "shift_id": str(env["shift"]), "sold_at": datetime.now(UTC).isoformat(),
            "total": "250.00", "cash": "200", "lines": [{"name": "شاحن سريع", "qty": "2.000"}], "refused": "تجاوز حد الائتمان", "reason": "العميل رجّع الحاجة", **kw}


async def _post(env, body, who="cashier", expect=200) -> dict:
    async with _client() as c:
        r = await c.post(URL, json=body, headers=env["h"][who])
    assert r.status_code == expect, r.text
    return r.json()


async def _figures(env) -> list:
    """What the shift, its drawer, the sales and the reports say."""
    day = {"from_date": today().isoformat(), "to_date": today().isoformat()}
    out = []
    async with _client() as c:
        for path, params in ((f"/shifts/{env['shift']}/summary", {}), (f"/shifts/{env['shift']}/transactions", {}), ("/sales", {}), ("/reports/profit", day)):
            r = await c.get(path, params=params, headers=env["h"]["manager"])
            assert r.status_code == 200, (path, r.text)
            out.append(r.json())
    out[0] = {k: v for k, v in out[0].items() if not k.startswith("deleted_")}  # the shift's page says it apart
    rows = await _sql(env, "SELECT (SELECT count(*) FROM drawer_transactions WHERE tenant_id = :t) AS drawer, (SELECT count(*) FROM stock_movements WHERE tenant_id = :t) AS moved, "
                           "(SELECT count(*) FROM sales WHERE tenant_id = :t) AS sales, (SELECT count(*) FROM acc_entries WHERE tenant_id = :t) AS entries", t=env["tid"])
    return [*out, tuple(rows[0])]


async def _rows(env, kind=None) -> list[dict]:
    async with _client() as c:
        r = await c.get("/audit/activity", params={"when": "today", **({"kind": kind} if kind else {})}, headers=env["h"]["manager"])
    assert r.status_code == 200, r.text
    return [x for x in r.json()["items"] if "ما اتسجّلتش" in x["what"]]


async def _notices(env) -> list:
    return await _sql(env, "SELECT user_id, body, link FROM notifications WHERE tenant_id = :t AND type = 'kept_sale_deleted'", t=env["tid"])


async def test_deleting_one_is_written_on_its_shift_and_changes_no_figure():
    env = await _env()
    async with _client() as c:
        assert (await c.post("/sales", json=_body(env), headers=env["h"]["cashier"])).status_code == 200
    before = await _figures(env)
    assert await _post(env, _kept(env)) == {"recorded": None}
    assert await _figures(env) == before

    async with _client() as c:
        shift = (await c.get(f"/shifts/{env['shift']}/summary", headers=env["h"]["manager"])).json()
    assert (shift["deleted_count"], shift["deleted_cash"]) == (1, "200.00")

    row, = await _rows(env, "look")
    said = str(row)
    assert all(x in said for x in ("250", "200", "شاحن سريع × 2", "تجاوز حد الائتمان", "العميل رجّع الحاجة")), said
    assert row["branch"] == "الفرع الأول" and row["open"]["to"] == "/shifts"
    kept, = await _sql(env, "SELECT entity_id FROM audit_log WHERE tenant_id = :t AND action_type = 'kept_sale_deleted'", t=env["tid"])
    assert str(kept.entity_id) == str(env["shift"])
    told, = await _notices(env)
    assert told.user_id == env["manager"] and "250.00" in told.body and told.link == f"/audit?kind=look&branch={env['wh']}"


async def test_the_same_deletion_sent_twice_is_one():
    env = await _env()
    body = _kept(env)
    assert await asyncio.gather(_post(env, body), _post(env, body)) == [{"recorded": None}] * 2
    await _post(env, body)
    assert (len(await _rows(env, "look")), len(await _notices(env))) == (1, 1)


async def test_one_that_was_recorded_after_all_says_its_number_and_no_deletion():
    env = await _env()
    key = str(uuid.uuid4())
    async with _client() as c:
        sale = (await c.post("/sales", json=_body(env, local_id=key), headers=env["h"]["cashier"])).json()
    assert await _post(env, _kept(env, local_id=key)) == {"recorded": sale["invoice_number"]}
    assert (await _rows(env), await _notices(env)) == ([], [])


async def test_a_deletion_waits_for_a_sending_of_that_sale_that_is_under_way():
    env, key = await _env(), uuid.uuid4()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tid"])
        assert await of_request(s, key, None) is None  # what recording a sale does first
        current_tenant_id.set(None)
        deletion = asyncio.create_task(_post(env, _kept(env, local_id=str(key))))
        done, _ = await asyncio.wait({deletion}, timeout=2)
        assert not done and await _rows(env) == []
        await s.rollback()
    assert await deletion == {"recorded": None}


async def test_one_put_back_in_the_cart_is_an_ordinary_row():
    env = await _env()
    said = _kept(env, to_cart=True)
    del said["reason"]  # as the device sends it
    await _post(env, said)
    await _post(env, said)  # the first answer was lost
    assert (len(await _rows(env)), await _rows(env, "look"), await _notices(env)) == (1, [], [])


async def test_a_reason_is_needed_and_the_sale_is_the_senders_own():
    env = await _env()
    assert "سبب" in (await _post(env, _kept(env, reason=" "), expect=400))["detail"]
    other = _kept(env, cashier_id=str(env["cashier2"]), shift_id=str(env["shift2"]))
    await _post(env, other, expect=403)  # a colleague who can sign in deletes his own
    await _post(env, other, "manager", 403)
    await _sql(env, "UPDATE users SET is_active = false WHERE id = :u", u=env["cashier2"])
    await _post(env, other, "manager")
    row, = await _sql(env, "SELECT entity_id, user_id FROM audit_log WHERE tenant_id = :t AND action_type = 'kept_sale_deleted'", t=env["tid"])
    assert (str(row.entity_id), row.user_id) == (str(env["shift2"]), env["manager"])


async def test_its_shift_is_found_by_when_it_was_sold():
    """A shift opened without a connection had no id on the device; and an id that isn't his is not taken."""
    env = await _env()
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '6 hours' WHERE tenant_id = :t", t=env["tid"])
    for shift in (None, str(env["shift2"]), str(uuid.uuid4())):
        await _post(env, _kept(env, shift_id=shift, sold_at=(datetime.now(UTC) - timedelta(hours=1)).isoformat()))
    await _post(env, _kept(env, shift_id=None, sold_at=(datetime.now(UTC) - timedelta(days=2)).isoformat()))  # before any shift of his
    found = await _sql(env, "SELECT entity_id FROM audit_log WHERE tenant_id = :t AND action_type = 'kept_sale_deleted' ORDER BY created_at", t=env["tid"])
    assert [f.entity_id and str(f.entity_id) for f in found] == [str(env["shift"])] * 3 + [None]
