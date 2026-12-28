"""The customer's answer to being messaged (app/platform/messaging): asked at the repair counter, changed
since by the team, and shown on tickets and website orders. Runs on a real, migrated Postgres."""
import os
import uuid

import pytest
from sqlalchemy import text

from tests.test_repairs_module import BYPASS, TICKET, _client, cleanup_db_connections, shops  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
DESK = ["repairs:view", "repairs:manage"]


async def _rows(statement: str, **values):
    from app.db.base import engine

    async with engine.begin() as conn:
        await conn.execute(text(BYPASS))
        done = await conn.execute(text(statement), values)
        return done.all() if done.returns_rows else None


async def _book(c, headers, **over) -> str:
    r = await c.post("/repairs/tickets", json={**TICKET, **over}, headers=headers)
    assert r.status_code == 200, r.text
    return f"/repairs/tickets/{r.json()['item']['id']}"


async def _said(c, ticket: str, headers) -> dict | None:
    return (await c.get(f"{ticket}/messages", headers=headers)).json()["consent"]


async def test_the_counter_asks_and_the_last_answer_counts_however_the_number_was_typed(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK, viewer=["repairs:view"])
    _, other = await shops(["core", "repairs"], desk=DESK)
    async with _client() as c:
        unasked = await _book(c, h["desk"])
        assert await _said(c, unasked, h["desk"]) is None, "nobody asked: that is not a yes"
        yes = await _book(c, h["desk"], customer_phone="+20 101 234 5678", messages_ok=True)
        said = await _said(c, unasked, h["viewer"])
        assert (said["agreed"], said["source"], said["by"]) == (True, "counter", "desk"), "the same person's other ticket"
        assert await _said(c, await _book(c, other["desk"]), other["desk"]) is None, "another shop's customer"

        stopped = await c.put(f"{yes}/consent", json={"agreed": False}, headers=h["desk"])
        assert stopped.status_code == 200 and stopped.json()["agreed"] is False and stopped.json()["source"] == "team"
        assert (await _said(c, unasked, h["desk"]))["agreed"] is False
        assert (await c.put(f"{yes}/consent", json={"agreed": True}, headers=h["viewer"])).status_code == 403
        assert (await c.put(f"{yes}/consent", json={"agreed": True}, headers=other["desk"])).status_code == 404

        # Not a whole number: nobody to message, so the ticket is booked and the answer is refused.
        short = await _book(c, h["desk"], customer_phone="12345", messages_ok=True)
        assert await _said(c, short, h["desk"]) is None
        assert (await c.put(f"{short}/consent", json={"agreed": True}, headers=h["desk"])).status_code == 422
    kept = await _rows("SELECT phone, agreed, record FROM message_consents WHERE tenant_id = :t ORDER BY created_at", t=t)
    assert [tuple(r) for r in kept] == [("+201012345678", True, "repair_ticket"), ("+201012345678", False, "repair_ticket")]


async def test_a_website_order_shows_the_answer_and_takes_a_new_one(shops):  # noqa: F811
    t, h = await shops(["core", "website"], orders=["site.orders"], seller=["sales"])
    order = uuid.uuid4()
    await _rows("INSERT INTO storefront_orders (id, tenant_id, order_number, customer_name, customer_phone, delivery_type, subtotal,"
                " delivery_fee, discount_amount, total_amount, status, payment_method, payment_status)"
                " VALUES (:i, :t, 'ORD-1', 'منى', '+201012345678', 'delivery', 1, 0, 0, 1, 'pending', 'cod', 'unpaid')", i=order, t=t)

    async def shown(c):
        return (await c.get("/site/orders", headers=h["orders"])).json()["items"][0]["messages"]["consent"]

    async with _client() as c:
        assert await shown(c) is None
        put = await c.put(f"/site/orders/{order}/consent", json={"agreed": True}, headers=h["orders"])
        assert put.status_code == 200, put.text
        assert await shown(c) == put.json() and put.json()["by"] == "orders"
        assert (await c.put(f"/site/orders/{order}/consent", json={"agreed": True}, headers=h["seller"])).status_code == 403
        assert (await c.put(f"/site/orders/{uuid.uuid4()}/consent", json={"agreed": True}, headers=h["orders"])).status_code == 404
