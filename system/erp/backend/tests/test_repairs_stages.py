"""One list of repair stages in every activity (framework/stages.py ONE_LIST): a shop that changes activity finds each ticket
where it was, named, found by the list's filter and counted open or closed. And the migration that gave the check one name.
Runs on a real, migrated Postgres."""
import os
import uuid

import pytest
from sqlalchemy import text

from app.framework import stages as S
from tests.test_repairs_customer import _book, _receipt, _sql, _to, _words
from tests.test_repairs_module import BYPASS, _client, cleanup_db_connections, shops  # noqa: F401  (fixtures)
from tests.test_repairs_price import BOSS, DESK, _answer, _detail, _price

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
EVERY = [s["id"] for s in S.declared("repair_ticket", None)]
OF_THE_PRICE = {"quote_sent", "approved", "declined"}
NOT_IN_RETAIL = OF_THE_PRICE | {"returned_unrepaired"}  # electronics shows them, a retail shop doesn't
MIGRATION = "repairs/20261230_03_one_check_stage.sql"


async def _shop(shops, sector):  # noqa: F811
    t, h = await shops(["core", "repairs"], boss=[*BOSS, "settings"], desk=DESK)
    await _becomes(t, sector)
    return t, h


async def _becomes(tenant, sector) -> None:
    await _sql(tenant, "UPDATE tenants SET sector = :s, business_type = :s WHERE id = :t", s=sector)


async def _rows(tenant, statement: str) -> list[tuple]:
    from app.db.base import engine

    async with engine.begin() as conn:
        await conn.execute(text(BYPASS))
        return [tuple(r) for r in (await conn.execute(text(statement), {"t": tenant})).all()]


async def _at_every_stage(c, h) -> dict[str, dict]:
    """A ticket at each stage of the list, by the stages its shop shows."""
    out = {}
    for stage in EVERY:
        ticket = out[stage] = await _book(c, h["desk"])
        if stage == "cancelled":
            assert (await c.post(f"/repairs/tickets/{ticket['id']}/cancel", json={}, headers=h["desk"])).status_code == 200
        elif stage != "received":
            await _to(c, ticket, h["desk"], stage)
    return out


async def _visitor(tenant, ticket) -> tuple[str, str]:
    from app.activities.general.modules.repairs import tracking
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.context import bind_tenant, current_tenant_id

    async with AsyncSessionLocal() as db:
        await bind_tenant(db, tenant)
        view = await tracking.visitor_view(db, uuid.UUID(ticket["id"]))
    current_tenant_id.set(None)
    return view["step_key"], view["step_name"]


async def _list(c, h, **params) -> dict:
    r = await c.get("/repairs/tickets", params={"page_size": 50, **params}, headers=h["desk"])
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_shop_that_changes_activity_finds_a_ticket_at_any_stage_where_it_was(shops):  # noqa: F811
    t, h = await _shop(shops, "electronics")
    async with _client() as c:
        tickets = await _at_every_stage(c, h)
        for sector in ("electronics", "retail"):
            await _becomes(t, sector)
            page = await _list(c, h)
            stages = {s["id"]: s for s in page["stages"]}
            assert {i["id"]: i["stage"] for i in page["items"]} == {v["id"]: k for k, v in tickets.items()}
            assert list(stages) == EVERY
            assert {k for k, s in stages.items() if s["hidden"]} == {k for k, s in stages.items() if s["in_use"]} == (
                NOT_IN_RETAIL if sector == "retail" else set())
            for stage, ticket in tickets.items():
                assert [i["id"] for i in (await _list(c, h, stage=stage))["items"]] == [ticket["id"]], (sector, stage)
                history = (await c.get(f"/repairs/tickets/{ticket['id']}/history", headers=h["desk"])).json()["items"]
                assert all(e["name"] == stages[e["to"]]["name"] for e in history), (sector, stage)
            # Open or closed as the list says, whether the activity shows the stage or not.
            counts = (await c.get("/repairs/tickets/open", headers=h["desk"])).json()
            assert (counts["ready"], counts["answer"] + counts["workshop"]) == (1, 7), sector
            page = _words((await _receipt(c, tickets["returned_unrepaired"], h["desk"])).text)
            assert "تسليم جهاز" in page and ("النتيجة تم التسليم دون إصلاح" in page) == (sector == "electronics"), sector
            # The customer never reads a stage the shop doesn't show: the last one before it that it does.
            words = {s["id"]: s["customer_name"] or s["name"] for s in S.declared("repair_ticket", sector)}
            for stage, ticket in tickets.items():
                read = stage if not stages[stage]["hidden"] else "delivered" if stage == "returned_unrepaired" else "diagnosis"
                assert await _visitor(t, ticket) == (read, words[read]), (sector, stage)

        # From a stage retail doesn't show a ticket goes on or back, and none comes to it.
        for stage in OF_THE_PRICE:
            moves = {m["id"]: m["how"] for m in (await _detail(c, tickets[stage], h["desk"]))["item"]["moves"]}
            assert moves == {"diagnosis": "back", "waiting_parts": "forward", "repairing": "forward", "ready": "forward",
                             "delivered": "forward", "cancelled": "cancel"}, stage
            await _to(c, tickets[stage], h["desk"], "repairing")
            assert (await c.post(f"/repairs/tickets/{tickets['received']['id']}/stage", json={"stage": stage},
                                 headers=h["desk"])).status_code == 409
        assert [s["id"] for s in (await _list(c, h))["stages"] if s["in_use"]] == ["returned_unrepaired"], "the last one left the others"


async def test_a_device_given_back_unrepaired_by_mistake_goes_back_to_where_it_waited(shops):  # noqa: F811
    _, h = await _shop(shops, "electronics")
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        await _to(c, ticket, h["desk"], "returned_unrepaired")
        # The last open stage, not «تم التسليم», a handover that never was.
        assert (await _detail(c, ticket, h["desk"]))["item"]["moves"] == [{"id": "ready", "how": "back"}]


async def test_nobody_in_a_retail_shop_reaches_a_stage_it_does_not_show(shops):  # noqa: F811
    """The release before this one can't read «تم التسليم دون إصلاح» in such a shop: its customer's page and its paper would say
    nothing of it after a rollback. So no screen offers it, and no route takes a ticket there."""
    t, h = await _shop(shops, "retail")
    async with _client() as c:
        async def refused(ticket, stage) -> None:
            r = await c.post(f"/repairs/tickets/{ticket['id']}/stage", json={"stage": stage, "internal_note": "x"}, headers=h["boss"])
            assert r.status_code == 409, (stage, r.text)

        waiting, ready, gone, refusing = [await _book(c, h["desk"]) for _ in range(4)]
        await _to(c, ready, h["desk"], "ready")
        await _to(c, gone, h["desk"], "delivered")
        for stage in NOT_IN_RETAIL:
            for ticket in (waiting, ready, gone):
                assert stage not in [m["id"] for m in (await _detail(c, ticket, h["boss"]))["item"]["moves"]]
                await refused(ticket, stage)
            # Nor can the shop bring it out: not in its settings, nor by a change left from another activity.
            assert (await c.put(f"/settings/stages/repair_ticket/{stage}", json={"name": "", "name_en": "", "hidden": False, "customer_sees": True},
                                headers=h["boss"])).status_code == 404
            await _sql(t, "INSERT INTO workspace_stages (tenant_id, record, stage_id, name, hidden, customer_sees) "
                          "VALUES (:t, 'repair_ticket', :s, 'باقية', false, true)", s=stage)
            await refused(ready, stage)
        # A price asked, refused or agreed moves nothing there either.
        price = (await _price(c, refusing, h["boss"])).json()["item"]["price"]
        for answer in ("declined", "approved"):
            assert (await _answer(c, refusing, h["desk"], price, answer)).json()["item"]["stage"] == "received"
        assert {s["id"] for s in (await _list(c, h))["stages"] if s["hidden"]} == NOT_IN_RETAIL
        reached = await _rows(t, "SELECT DISTINCT stage FROM repair_tickets WHERE tenant_id = :t")
        assert {r[0] for r in reached} == {"received", "ready", "delivered"}


async def test_the_settings_offer_only_the_stages_the_activity_shows(shops):  # noqa: F811
    t, h = await _shop(shops, "retail")

    async def offered(c) -> list[str]:
        records = (await c.get("/settings/stages", headers=h["boss"])).json()["records"]
        return next([s["id"] for s in r["stages"]] for r in records if r["record"] == "repair_ticket")

    async with _client() as c:
        assert await offered(c) == [s for s in EVERY if s not in NOT_IN_RETAIL]
        path, change = "/settings/stages/repair_ticket/quote_sent", {"name": "مستنيين رده", "name_en": "", "hidden": False}
        assert (await c.put(path, json=change, headers=h["boss"])).status_code == 404
        await _becomes(t, "electronics")
        assert await offered(c) == EVERY
        assert (await c.put(path, json=change, headers=h["boss"])).status_code == 200
        await _becomes(t, "retail")
        assert await offered(c) == [s for s in EVERY if s not in NOT_IN_RETAIL]


async def test_the_check_has_one_name_in_every_shop(shops):  # noqa: F811
    from app.db.base import engine
    from app.db.migrate import _execute_script
    from app.db.migrations import MIGRATIONS
    from app.framework.migrations import module_migrations

    script = dict([*MIGRATIONS, *module_migrations()])[MIGRATION]
    shop, h = await _shop(shops, "electronics")
    changed, _ = await _shop(shops, "retail")
    async with _client() as c:
        tickets = await _at_every_stage(c, h)
        before = await _rows(shop, "SELECT id, stage FROM repair_tickets WHERE tenant_id = :t ORDER BY id")
        moves = "SELECT id, from_stage, to_stage, created_at FROM record_stage_events WHERE tenant_id = :t ORDER BY id"
        was = await _rows(shop, moves)
        # As the release before wrote them.
        await _sql(shop, "UPDATE repair_tickets SET stage = 'diagnosing' WHERE tenant_id = :t AND stage = 'diagnosis'")
        for side in ("from_stage", "to_stage"):
            await _sql(shop, f"UPDATE record_stage_events SET {side} = 'diagnosing' WHERE tenant_id = :t AND {side} = 'diagnosis'")
        assert await _rows(shop, moves) != was
        for tenant in (shop, changed):  # both were an electronics shop and another one: each keeps what it reads today
            for stage, name in (("diagnosing", "بنكشف عليه"), ("diagnosis", "في الكشف")):
                await _sql(tenant, "INSERT INTO workspace_stages (tenant_id, record, stage_id, name) VALUES (:t, 'repair_ticket', :s, :n)",
                           s=stage, n=name)
        await _sql(shop, "INSERT INTO workspace_stages (tenant_id, record, stage_id, name) VALUES (:t, 'website_order', 'diagnosing', 'x')")
        for _ in range(2):  # a second run changes nothing
            async with engine.begin() as conn:
                await _execute_script(conn, script, lambda _line: None)
            assert await _rows(shop, "SELECT id, stage FROM repair_tickets WHERE tenant_id = :t ORDER BY id") == before
            assert await _rows(shop, moves) == was
            names = "SELECT record, stage_id, name FROM workspace_stages WHERE tenant_id = :t ORDER BY record"
            assert await _rows(shop, names) == [("repair_ticket", "diagnosis", "بنكشف عليه"), ("website_order", "diagnosing", "x")]
            assert await _rows(changed, names) == [("repair_ticket", "diagnosis", "في الكشف")]
        item = (await _detail(c, tickets["diagnosis"], h["desk"]))
        assert next(s["name"] for s in item["stages"] if s["id"] == item["item"]["stage"]) == "بنكشف عليه"
