"""Website orders on stages (ERP-GAPS G3, E1-05), against the database.

- Settings › Stages (`settings`): the owner renames «مؤكد», hides a stage that isn't required and
  keeps one from customers; a required stage can't be hidden; another workspace sees none of it.
- The orders list names the stages as the workspace does and offers only the moves allowed.
- Moves: forward (skipping the hidden stage), back one with a note, never two back, never out of
  a cancelled order; every move is an event with who and the notes.
- The visitor's own orders read the shop's new name.
- Customers always see how an order ended (sf7): «ملغي» and «مكتمل» can't be kept from them, and a
  "not seen" stored before doesn't count.
- An order older than the stage history says when the history starts (sf7).
"""
import os

import pytest

from app.framework import stages as S
from app.models.registry import load_all_models
from app.platform.tenancy.context import current_tenant_id, install_tenancy_events
from tests.test_reporting import _auth, _client
from tests.test_site_order_warehouse import _order, _q, _shop

load_all_models()
install_tenancy_events()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _by_id(items, sid):
    return next(i for i in items if i["id"] == sid)


def _record(settings, record):
    """One record's entry in Settings › Stages (website orders and repair tickets are both there)."""
    return next(r for r in settings["records"] if r["record"] == record)


async def test_the_owner_renames_hides_and_keeps_stages_from_customers():
    env = await _shop()
    admin, clerk = _auth(env["admin"], env["tenant_id"]), _auth(env["clerk"], env["tenant_id"])
    async with _client() as c:
        r = await c.get("/settings/stages", headers=admin)
        assert r.status_code == 200, r.text
        record = _record(r.json(), "website_order")
        assert [s["id"] for s in record["stages"]] == ["pending", "confirmed", "preparing", "out_for_delivery",
                                                        "completed", "cancelled"]
        assert record["label_en"] == "Website orders"

        r = await c.put("/settings/stages/website_order/confirmed", json={"name": "اتأكد", "name_en": "Accepted"},
                        headers=admin)
        assert r.status_code == 200, r.text
        assert (r.json()["name"], r.json()["name_en"], r.json()["declared"]["name"]) == ("اتأكد", "Accepted", "مؤكد")
        r = await c.put("/settings/stages/website_order/preparing", json={"hidden": True}, headers=admin)
        assert r.status_code == 200 and r.json()["hidden"] is True
        r = await c.put("/settings/stages/website_order/out_for_delivery", json={"customer_sees": False}, headers=admin)
        assert r.status_code == 200 and r.json()["public"] is None

        # Required stages stay visible; unknown ones are 404; the clerk has no `settings`.
        assert (await c.put("/settings/stages/website_order/confirmed", json={"hidden": True},
                            headers=admin)).status_code == 422
        assert (await c.put("/settings/stages/website_order/shipped", json={}, headers=admin)).status_code == 404
        assert (await c.put("/settings/stages/repairs/x", json={}, headers=admin)).status_code == 404
        assert (await c.get("/settings/stages", headers=clerk)).status_code == 403
        assert (await c.put("/settings/stages/website_order/confirmed", json={"name": "x"},
                            headers=clerk)).status_code == 403

        # The orders list uses the workspace's names and hides the hidden stage from the moves.
        oid = await _order(env, "mouse")
        await c.post("/site/orders/stock-warehouse", json={"create": True}, headers=admin)
        listing = (await c.get("/site/orders", headers=clerk)).json()
        assert _by_id(listing["stages"], "confirmed")["name"] == "اتأكد"
        assert _by_id(listing["stages"], "preparing")["hidden"] is True
        assert "preparing" not in listing["statuses"]
        order = next(o for o in listing["items"] if o["id"] == str(oid))
        assert [m["id"] for m in order["moves"]] == ["confirmed", "out_for_delivery", "completed", "cancelled"]

        # Reset: the activity's own again.
        assert (await c.delete("/settings/stages/website_order/confirmed", headers=admin)).status_code == 204
        stages = _record((await c.get("/settings/stages", headers=admin)).json(), "website_order")["stages"]
        assert _by_id(stages, "confirmed")["name"] == "مؤكد" and _by_id(stages, "confirmed")["changed"] is False

    # Another workspace runs the activity's stages untouched.
    other = await _shop()
    async with _client() as c:
        stages = (await c.get("/settings/stages", headers=_auth(other["admin"], other["tenant_id"]))).json()
    assert not any(s["hidden"] or s["changed"] for s in _record(stages, "website_order")["stages"])


async def test_orders_move_only_as_the_stages_allow_and_each_move_is_an_event():
    env = await _shop()
    admin, clerk = _auth(env["admin"], env["tenant_id"]), _auth(env["clerk"], env["tenant_id"])
    oid = await _order(env, "mouse")
    async with _client() as c:
        await c.post("/site/orders/stock-warehouse", json={"create": True}, headers=admin)
        await c.put("/settings/stages/website_order/preparing", json={"hidden": True}, headers=admin)

        async def move(status, headers=clerk, **notes):
            return await c.post(f"/site/orders/{oid}/status", json={"status": status, **notes}, headers=headers)

        assert (await move("confirmed", note="جهّزنا طلبك")).status_code == 200
        r = await move("preparing")
        assert r.status_code == 409 and r.json()["detail"] == S.HIDDEN
        assert (await move("out_for_delivery")).status_code == 200
        # Two stages back is refused; one back needs a note.
        r = await move("pending", internal_note="غلط")
        assert r.status_code == 409 and r.json()["detail"] == S.ONE_BACK
        r = await move("confirmed")
        assert r.status_code == 422 and r.json()["detail"] == S.NOTE_NEEDED
        r = await move("confirmed", internal_note="المندوب رجع، العنوان ناقص")
        assert r.status_code == 200 and r.json()["status"] == "confirmed"
        assert (await move("cancelled", note="اتلغى بناءً على طلبك")).status_code == 200
        # A cancelled order stays cancelled; cancelling it again changes nothing.
        r = await move("confirmed", internal_note="رجّعه")
        assert r.status_code == 409 and r.json()["detail"] == S.FINAL
        assert (await move("cancelled")).status_code == 409

        history = (await c.get(f"/site/orders/{oid}/history", headers=clerk)).json()["items"]
        assert [(h["from"], h["to"]) for h in history] == [
            ("confirmed", "cancelled"), ("out_for_delivery", "confirmed"), ("confirmed", "out_for_delivery"),
            ("pending", "confirmed")]
        assert history[1]["internal_note"] == "المندوب رجع، العنوان ناقص" and history[1]["user_name"] == "Clerk"
        assert history[3]["public_note"] == "جهّزنا طلبك"
        foreign = await _shop()
        assert (await c.get(f"/site/orders/{oid}/history",
                            headers=_auth(foreign["admin"], foreign["tenant_id"]))).status_code == 404

    # The goods went out once and came back once. (Nobody counted them, so they are taken in first: opening stock.)
    moves = await _q(env, "SELECT ref_type FROM stock_movements WHERE ref_id = :o AND movement_type::text <> 'opening_stock' ORDER BY created_at", o=oid)
    assert [m[0] for m in moves] == ["site_order", "site_order_cancel"]
    events = await _q(env, "SELECT count(*) FROM record_stage_events WHERE record_id = :o", o=oid)
    assert events[0][0] == 4


async def test_the_visitor_reads_the_shops_name_for_a_stage():
    from app.db.base import AsyncSessionLocal
    from app.platform.site.customer_orders import read_orders
    from app.platform.tenancy.context import bind_tenant

    env = await _shop()
    admin = _auth(env["admin"], env["tenant_id"])
    oid = await _order(env, "mouse")
    async with _client() as c:
        await c.post("/site/orders/stock-warehouse", json={"create": True}, headers=admin)
        await c.put("/settings/stages/website_order/confirmed", json={"name": "اتأكد", "name_en": "Accepted"},
                    headers=admin)
        await c.put("/settings/stages/website_order/preparing", json={"customer_sees": False}, headers=admin)
        for step in ("confirmed", "preparing"):
            assert (await c.post(f"/site/orders/{oid}/status", json={"status": step}, headers=admin)).status_code == 200
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        rows = await read_orders(s, "+201012345678")
    number = (await _q(env, "SELECT order_number FROM storefront_orders WHERE id = :o", o=oid))[0][0]
    mine = next(r for r in rows if r["order_number"] == number)
    # «بيتحضّر» is kept from customers: they read the stage before it, by its new name.
    assert mine["status_shown"] == "confirmed"
    assert mine["status_names"] == {"ar": "اتأكد", "en": "Accepted"}


async def test_the_customers_note_and_the_cancel_reason_reach_the_owner():
    """Wirya trial of #488 (sf5): the checkout note was saved but shown nowhere, and a cancel took no
    reason. The orders list carries the note; a cancel's reason is an event note in the history; the
    Studio's «اللي وصلك» card gets both."""
    import json

    from sqlalchemy import text

    from app.db.base import AsyncSessionLocal
    from app.platform.settings.models import StoreSetting
    from app.platform.tenancy.context import bind_tenant

    env = await _shop()
    admin = _auth(env["admin"], env["tenant_id"])
    oid = await _order(env, "mouse")
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await s.execute(text("UPDATE storefront_orders SET notes = :n WHERE id = :o"),
                        {"n": "اتصل قبل ما توصل، الجرس بايظ", "o": oid})
        s.add(StoreSetting(tenant_id=env["tenant_id"], key="site.simple_studio", value=json.dumps({"enabled": True})))
        await s.commit()
    async with _client() as c:
        listed = (await c.get("/site/orders", headers=admin)).json()["items"]
        assert next(o for o in listed if o["id"] == str(oid))["notes"] == "اتصل قبل ما توصل، الجرس بايظ"
        r = await c.post(f"/site/orders/{oid}/status", json={"status": "cancelled", "internal_note": "العميل لغى بالتليفون"},
                         headers=admin)
        assert r.status_code == 200, r.text
        history = (await c.get(f"/site/orders/{oid}/history", headers=admin)).json()["items"]
        assert history[0]["to"] == "cancelled" and history[0]["internal_note"] == "العميل لغى بالتليفون"

        r = await c.get("/site/simple/today", headers=admin)
        assert r.status_code == 200, r.text
        card = next(i for i in r.json()["items"] if i["kind"] == "order" and i["id"] == str(oid))
        assert card["note"] == "اتصل قبل ما توصل، الجرس بايظ"
        assert card["status"] == "cancelled" and card["stage_note"] == "العميل لغى بالتليفون"


async def test_raw_sql_writes_stage_rows_as_the_app_role_without_naming_the_workspace():
    """M0-03: a new install, a local stack and CI make these tables from the models before v158 runs.
    Its defaults must hold there too: with RLS forced, a row written by raw SQL as mizan_app with no
    tenant_id and no id gets the bound workspace and a new id, and another workspace never sees it."""
    import uuid

    from sqlalchemy import text

    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.context import bind_tenant

    env, other = await _shop(), await _shop()
    tid, oid = env["tenant_id"], uuid.uuid4()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, tid)
        assert await s.scalar(text("SELECT current_user")) == "mizan_app"
        stage = await s.execute(text(
            "INSERT INTO workspace_stages (record, stage_id, name) VALUES ('website_order', 'confirmed', 'اتأكد') "
            "RETURNING id, tenant_id, hidden, updated_at"))
        event = await s.execute(text(
            "INSERT INTO record_stage_events (record, record_id, from_stage, to_stage) "
            "VALUES ('website_order', :o, 'pending', 'confirmed') RETURNING id, tenant_id, created_at"), {"o": oid})
        for row in (stage.one(), event.one()):
            assert row.id is not None and row.tenant_id == tid and row[-1] is not None
        await s.commit()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, other["tenant_id"])
        assert await s.scalar(text("SELECT count(*) FROM workspace_stages WHERE tenant_id = :t"), {"t": tid}) == 0
        assert await s.scalar(text("SELECT count(*) FROM record_stage_events WHERE record_id = :o"), {"o": oid}) == 0
        flags = (await s.execute(text(
            "SELECT bool_and(relrowsecurity), bool_and(relforcerowsecurity) FROM pg_class "
            "WHERE relname IN ('workspace_stages', 'record_stage_events')"))).one()
        assert flags == (True, True)


async def test_customers_always_see_how_an_order_ended():
    """Wirya acceptance of #497 (sf7): «ملغي» shipped as kept from customers, and «مكتمل» could be kept
    from them, so the account page kept the stage before. The API refuses it, a "not seen" stored
    before doesn't count, and the customer's own history has the cancel and its note."""
    from sqlalchemy import text

    from app.db.base import AsyncSessionLocal
    from app.platform.site.customer_orders import read_orders
    from app.platform.tenancy.context import bind_tenant

    env = await _shop()
    admin = _auth(env["admin"], env["tenant_id"])
    done, gone = await _order(env, "mouse"), await _order(env, "mouse")
    async with _client() as c:
        await c.post("/site/orders/stock-warehouse", json={"create": True}, headers=admin)
        for stage_id in ("completed", "cancelled"):
            r = await c.put(f"/settings/stages/website_order/{stage_id}", json={"customer_sees": False}, headers=admin)
            assert r.status_code == 422 and r.json()["detail"] == S.ALWAYS_SEEN, r.text
        r = await c.put("/settings/stages/website_order/cancelled", json={"name_en": "Called off", "customer_sees": True},
                        headers=admin)
        assert r.status_code == 200 and r.json()["public"] is not None
        stages = _record((await c.get("/settings/stages", headers=admin)).json(), "website_order")["stages"]
        assert all(_by_id(stages, sid)["public"] is not None for sid in ("completed", "cancelled"))
        for step in ("confirmed", "completed"):
            assert (await c.post(f"/site/orders/{done}/status", json={"status": step}, headers=admin)).status_code == 200
        r = await c.post(f"/site/orders/{gone}/status", json={"status": "cancelled", "note": "المنتج خلص"}, headers=admin)
        assert r.status_code == 200, r.text
    numbers = dict(await _q(env, "SELECT id, order_number FROM storefront_orders WHERE id IN (:a, :b)", a=done, b=gone))
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        # What a workspace may have stored before the API refused it.
        await s.execute(text("UPDATE workspace_stages SET customer_sees = false WHERE tenant_id = :t"
                             " AND record = 'website_order' AND stage_id = 'cancelled'"), {"t": env["tenant_id"]})
        await s.execute(text("INSERT INTO workspace_stages (record, stage_id, customer_sees)"
                             " VALUES ('website_order', 'completed', false)"))
        await s.commit()
        shown = {r["order_number"]: r["status_shown"] for r in await read_orders(s, "+201012345678")}
        seen = await S.history(s, "website_order", gone, for_customer=True)
    assert shown[numbers[done]] == "completed" and shown[numbers[gone]] == "cancelled"
    assert [(h["to"], h["public_note"]) for h in seen] == [("cancelled", "المنتج خلص")]


async def test_an_order_older_than_the_stage_history_says_when_it_starts():
    """sf7: an order placed before #497 has no moves recorded, and its details said it had never left
    its first stage. The history says when this database began recording moves (v158 in the
    migrations ledger) and whether the order is older than that."""
    from datetime import timedelta

    from sqlalchemy import text

    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.context import bind_tenant

    env = await _shop()
    admin = _auth(env["admin"], env["tenant_id"])
    old, new = await _order(env, "mouse"), await _order(env, "mouse")
    since = (await _q(env, "SELECT applied_at FROM schema_migrations WHERE id = 'v158_record_stages'"))[0][0]
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await s.execute(text("UPDATE storefront_orders SET created_at = :at, status = 'completed'"
                             " WHERE tenant_id = :t AND id = :o"),
                        {"at": since - timedelta(days=30), "t": env["tenant_id"], "o": old})
        await s.commit()
    async with _client() as c:
        before = (await c.get(f"/site/orders/{old}/history", headers=admin)).json()
        after = (await c.get(f"/site/orders/{new}/history", headers=admin)).json()
    # The screen reads `since` in the workspace's time zone (its country profile's; Egypt here).
    assert before == {"items": [], "since": since.isoformat(), "older": True, "time_zone": "Africa/Cairo"}
    assert after == {"items": [], "since": since.isoformat(), "older": False, "time_zone": "Africa/Cairo"}
