"""The queue of messages to customers (app/platform/messaging): what each ticket and order calls for, once,
and what became of it. Runs on a real, migrated Postgres."""
import os
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.platform.messaging import providers, queue
from tests.test_message_consent import DESK, _book, _rows
from tests.test_repairs_module import _client, cleanup_db_connections, shops  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


async def _queued(t) -> list[tuple]:
    return [tuple(r) for r in await _rows(
        "SELECT message, status, reason FROM customer_messages WHERE tenant_id = :t ORDER BY created_at, message", t=t)]


async def _move(c, ticket: str, stage: str, headers, **note):
    r = await c.post(f"{ticket}/stage", json={"stage": stage, **note}, headers=headers)
    assert r.status_code == 200, r.text


async def _opened(c, ticket: str, message: str, headers, lang="ar"):
    return await c.post("/customer-messages/opened", headers=headers, json={
        "record": "repair_ticket", "record_id": ticket.rsplit("/", 1)[1], "message": message, "lang": lang})


async def test_a_ticket_queues_what_it_calls_for_once_and_drops_what_is_no_longer_true(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=[*DESK, "repairs:price"])
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        assert await _queued(t) == [], "a receipt is handed over: that message is off until the shop wants it"
        await _move(c, ticket, "ready", h["desk"])
        assert await _queued(t) == [("repair.ready", "waiting", None)]
        await _move(c, ticket, "repairing", h["desk"], internal_note="رجع يتجرب")
        assert await _queued(t) == [("repair.ready", "skipped", "newer")], "not ready any more"
        await _move(c, ticket, "ready", h["desk"])
        assert await _queued(t) == [("repair.ready", "waiting", None)], "and it waits again"

        assert (await _opened(c, ticket, "repair.ready", h["desk"], "en")).status_code == 200
        assert await _queued(t) == [("repair.ready", "sent", None)]
        await _move(c, ticket, "repairing", h["desk"], internal_note="تاني")
        await _move(c, ticket, "ready", h["desk"])
        assert await _queued(t) == [("repair.ready", "sent", None)], "the customer was told once"
        row = (await _rows("SELECT provider, lang, user_name, sent_at IS NOT NULL, cost FROM customer_messages WHERE tenant_id = :t", t=t))[0]
        assert tuple(row) == ("one_tap", "en", "desk", True, None)


async def test_each_price_is_a_message_of_its_own_and_an_answer_ends_it(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=[*DESK, "repairs:price"])
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        for amount in ("1850", "1700"):
            r = await c.post(f"{ticket}/price", json={"amount": amount}, headers=h["desk"])
            assert r.status_code == 200, r.text
        assert await _queued(t) == [("repair.price", "skipped", "newer"), ("repair.price", "waiting", None)]
        price = r.json()["item"]["price"]
        r = await c.post(f"{ticket}/price-answer", json={"price_id": price["id"], "answer": "approved", "via": "phone"}, headers=h["desk"])
        assert r.status_code == 200, r.text
        assert [s for _, s, _ in await _queued(t)] == ["skipped", "skipped"]


async def test_a_ticket_says_whether_its_message_still_waits(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=[*DESK, "repairs:price"])
    async with _client() as c:
        async def waits(ticket: str) -> bool:
            return (await c.get(ticket, headers=h["desk"])).json()["message_waiting"]

        other, ticket = await _book(c, h["desk"]), await _book(c, h["desk"])
        assert not await waits(ticket)
        price = (await c.post(f"{ticket}/price", json={"amount": "1850"}, headers=h["desk"])).json()["item"]["price"]
        assert (await waits(ticket), await waits(other)) == (True, False)
        await _opened(c, ticket, "repair.general", h["desk"])
        assert await waits(ticket), "another message was sent, not the one that waits"
        await _opened(c, ticket, "repair.price", h["desk"])
        assert not await waits(ticket)
        await _move(c, ticket, "ready", h["desk"])
        assert not await waits(ticket), "the price is still unanswered, and they were asked once"
        await c.post(f"{ticket}/price-answer", json={"price_id": price["id"], "answer": "approved", "via": "phone"}, headers=h["desk"])
        assert await waits(ticket), "now they can be told it is ready"
        await c.put(f"{ticket}/consent", json={"agreed": False}, headers=h["desk"])
        assert not await waits(ticket), "they asked not to be messaged"


async def test_who_said_no_and_who_has_no_whole_number_are_left_alone(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK)
    async with _client() as c:
        for over in ({"messages_ok": False}, {"customer_phone": "0227351234"}):
            await _move(c, await _book(c, h["desk"], **over), "ready", h["desk"])
        assert await _queued(t) == []


async def test_the_shop_turns_a_message_on_or_off(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK, owner=[*DESK, "settings"])
    other, both = await shops(["core", "repairs", "website"], desk=DESK, owner=["settings"])
    async with _client() as c:
        async def put(message, on, who="owner"):
            return await c.put(f"/customer-messages/switches/{message}", json={"on": on}, headers=h[who])

        items = (await c.get("/customer-messages/switches", headers=h["owner"])).json()["items"]
        assert {i["id"]: i["on"] for i in items} == {"repair.received": False, "repair.price": True, "repair.inspection": True, "repair.ready": True}
        # A module's messages come and go with it.
        items = (await c.get("/customer-messages/switches", headers=both["owner"])).json()["items"]
        assert [i["id"] for i in items if i["record"] == "website_order"] == ["order.received", "order.confirmed", "order.out", "order.pickup"]
        assert (await put("repair.received", True, "desk")).status_code == 403
        assert (await put("repair.general", True)).status_code == 404, "only a person picks that one"
        assert (await put("repair.received", True)).status_code == 200
        out = (await put("repair.ready", False)).json()["items"]
        assert {i["id"]: i["on"] for i in out} == {"repair.received": True, "repair.price": True, "repair.inspection": True, "repair.ready": False}
        ticket = await _book(c, h["desk"])
        assert await _queued(t) == [("repair.received", "waiting", None)]
        await _move(c, ticket, "ready", h["desk"])
        assert await _queued(t) == [("repair.received", "skipped", "newer")]
    assert await _queued(other) == []


async def test_opening_a_message_needs_the_records_permission_and_shop(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK, seller=["sales"])
    _, other = await shops(["core", "repairs"], desk=DESK)
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        assert (await _opened(c, ticket, "repair.general", h["seller"])).status_code == 403
        assert (await _opened(c, ticket, "repair.general", other["desk"])).status_code == 404
        assert (await _opened(c, ticket, "order.received", h["desk"])).status_code == 404
        assert await _queued(t) == []
        # A message nobody queues is still kept once someone sends it.
        assert (await _opened(c, ticket, "repair.general", h["desk"])).status_code == 200
        assert await _queued(t) == [("repair.general", "sent", None)]


async def test_a_queue_that_fails_never_costs_the_shop_its_ticket(shops, monkeypatch, caplog):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK)

    async def broken(*_):
        await _rows("SELECT 1")
        raise RuntimeError("no room for +201012345678")

    async with _client() as c:
        ticket = await _book(c, h["desk"])
        monkeypatch.setattr(providers, "provider_of", broken)
        await _move(c, ticket, "ready", h["desk"])
        assert (await c.get(ticket, headers=h["desk"])).json()["item"]["stage"] == "ready"
    assert await _queued(t) == []
    assert "RuntimeError" in caplog.text and "1012345678" not in caplog.text


async def test_a_provider_that_sends_by_itself_fits_without_reshaping(shops, monkeypatch):  # noqa: F811
    """What a later provider needs is here: it asks for a yes, gets the text by id, version and values, and
    its status, reference and cost have a place."""
    seen = []

    class Robot:
        id, needs_yes = "robot", True

        async def take(self, db, message, ready):
            seen.append((message.id, message.version, ready.phone, message.text("en", ready.values)))
            return providers.Outcome("sent", ref="wamid.1", cost=Decimal("0.0036"), currency="USD")

    async def robot(_):
        return Robot()

    monkeypatch.setattr(providers, "provider_of", robot)
    t, h = await shops(["core", "repairs"], desk=DESK)
    async with _client() as c:
        silent = await _book(c, h["desk"], customer_phone="01099999999")
        await _move(c, silent, "ready", h["desk"])
        assert await _queued(t) == [] and seen == [], "nobody asked them: that is not a yes"
        ticket = await _book(c, h["desk"], messages_ok=True)
        await _move(c, ticket, "ready", h["desk"])
        await _move(c, ticket, "ready", h["desk"], public_note="تعالى بدري")
    assert [s[:3] for s in seen] == [("repair.ready", 3, "01012345678")], "taken once"
    row = (await _rows("SELECT provider, status, provider_ref, cost, currency, sent_at IS NOT NULL FROM customer_messages WHERE tenant_id = :t", t=t))[0]
    assert tuple(row) == ("robot", "sent", "wamid.1", Decimal("0.003600"), "USD", True)


async def _order(t) -> uuid.UUID:
    """An order from the site, offered to the queue as the checkout does."""
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.context import bind_tenant, current_tenant_id

    order = uuid.uuid4()
    await _rows("INSERT INTO storefront_orders (id, tenant_id, order_number, customer_name, customer_phone, delivery_type, subtotal,"
                " delivery_fee, discount_amount, total_amount, status, payment_method, payment_status)"
                " VALUES (:i, :t, 'ORD-1', 'منى', '+201012345678', 'delivery', 1, 0, 0, 1, 'pending', 'cod', 'unpaid')", i=order, t=t)
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, t)
        await queue.offer(db, "website_order", SimpleNamespace(id=order))
        await db.commit()
    current_tenant_id.set(None)
    return order


async def test_a_website_order_goes_through_the_same_queue(shops):  # noqa: F811
    t, h = await shops(["core", "website"], orders=["site.orders"])
    order = await _order(t)
    assert await _queued(t) == [("order.received", "waiting", None)]
    async with _client() as c:
        said = (await c.get("/site/orders", headers=h["orders"])).json()["items"][0]["messages"]
        assert (said["whatsapp"], said["lang"], said["suggested"]) == ("201012345678", "ar", "order.received")
        assert [i["id"] for i in said["items"]] == ["order.received", "order.about"]
        r = await c.post("/customer-messages/opened", headers=h["orders"], json={
            "record": "website_order", "record_id": str(order), "message": "order.received", "lang": "ar"})
        assert r.status_code == 200, r.text
    assert await _queued(t) == [("order.received", "sent", None)]


async def test_a_website_that_is_off_still_tells_the_customers_of_the_orders_in_it(shops):  # noqa: F811
    """The site was switched off with orders in it (QA, 29 December 2026), and the messages about them went with it."""
    t, h = await shops(["core", "website"], orders=["site.orders"])
    order = await _order(t)
    await _rows("UPDATE tenants SET active_modules = '[\"core\"]' WHERE id = :t", t=t)
    async with _client() as c:
        async def in_the_menu() -> bool:
            out = (await c.get("/settings/screens", headers=h["orders"])).json()
            return "/customer-messages" in [i["path"] for g in out["menu"] for i in g["items"]]

        async def left() -> int:
            return (await c.get("/site/orders/unfinished", headers=h["orders"])).json()["n"]

        async def move(status: str, **note):
            r = await c.post(f"/site/orders/{order}/status", json={"status": status, **note}, headers=h["orders"])
            assert r.status_code == 200, r.text

        assert await in_the_menu() and await left() == 1
        assert [m["message"] for m in await _waiting(c, h["orders"])] == ["order.received"]
        await move("confirmed")
        assert [m["message"] for m in await _waiting(c, h["orders"])] == ["order.confirmed"], "the next step is told too"
        await move("cancelled")
        assert [s for _, s, _ in await _queued(t)] == ["skipped", "skipped"]
        assert not await in_the_menu() and await left() == 0, "nothing is left to tell"
        assert (await c.get("/customer-messages/waiting", headers=h["orders"])).status_code == 403


async def _waiting(c, headers) -> list[dict]:
    """The list, which the menu's count always agrees with."""
    r = await c.get("/customer-messages/waiting", headers=headers)
    assert r.status_code == 200, r.text
    assert (await c.get("/customer-messages/waiting/count", headers=headers)).json() == {"n": len(r.json()["items"])}
    return r.json()["items"]


async def test_the_list_holds_what_waits_about_the_records_each_person_may_open(shops):  # noqa: F811
    t, h = await shops(["core", "repairs", "website"], desk=DESK, orders=["site.orders"], both=[*DESK, "site.orders"], seller=["sales"])
    _, other = await shops(["core", "repairs"], desk=DESK)
    async with _client() as c:
        await _order(t)
        ticket = await _book(c, h["desk"], customer_name="Omar Adel")
        await _move(c, ticket, "ready", h["desk"])
        assert [m["message"] for m in await _waiting(c, h["both"])] == ["order.received", "repair.ready"], "the oldest first"
        assert [m["message"] for m in await _waiting(c, h["orders"])] == ["order.received"]
        assert await _waiting(c, other["desk"]) == []
        for path in ("/customer-messages/waiting", "/customer-messages/waiting/count"):
            assert (await c.get(path, headers=h["seller"])).status_code == 403
        [m] = await _waiting(c, h["desk"])
        assert (m["customer"], m["lang"], m["link"]) == ("Omar Adel", "en", ticket)
        assert m["whatsapp"].isdigit() and m["ref"] in m["text"] and m["ref"] in m["text_en"]

        for who, answer in ((h["orders"], 404), (h["seller"], 403), (other["desk"], 404)):
            assert (await c.post(f"/customer-messages/waiting/{m['id']}/drop", headers=who)).status_code == answer
        assert (await c.post(f"/customer-messages/waiting/{m['id']}/drop", headers=h["desk"])).status_code == 200
        assert await _waiting(c, h["desk"]) == []
        # It was a choice: coming back to the same stage doesn't bring it back.
        await _move(c, ticket, "repairing", h["desk"], internal_note="رجع")
        await _move(c, ticket, "ready", h["desk"])
        assert await _waiting(c, h["desk"]) == []
        row = await _rows("SELECT status, reason, user_name FROM customer_messages WHERE tenant_id = :t AND message = 'repair.ready'", t=t)
        assert [tuple(r) for r in row] == [("skipped", "dropped", "desk")]


async def test_the_list_leaves_out_what_expired_what_was_sent_and_who_said_no_since(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK)
    async with _client() as c:
        tickets = [await _book(c, h["desk"], customer_phone=f"0101234567{n}") for n in range(4)]
        for ticket in tickets:
            await _move(c, ticket, "ready", h["desk"])
        assert [m["link"] for m in await _waiting(c, h["desk"])] == tickets
        old, sent, refused, left = tickets
        await _rows("UPDATE customer_messages SET expires_at = now() WHERE tenant_id = :t AND record_id = :i", t=t, i=uuid.UUID(old.rsplit("/", 1)[1]))
        assert (await _opened(c, sent, "repair.ready", h["desk"])).status_code == 200
        assert (await c.put(f"{refused}/consent", json={"agreed": False}, headers=h["desk"])).status_code == 200
        assert [m["link"] for m in await _waiting(c, h["desk"])] == [left]
        # Dropping one a colleague has just sent leaves it sent.
        row = (await _rows("SELECT id FROM customer_messages WHERE tenant_id = :t AND status = 'sent'", t=t))[0]
        assert (await c.post(f"/customer-messages/waiting/{row.id}/drop", headers=h["desk"])).status_code == 200
        assert [s for _, s, _ in await _queued(t)].count("sent") == 1


def test_the_list_is_in_the_menu_where_an_installed_module_has_messages_the_role_may_send():
    from app.framework import messages, screens

    def beside(granted, active, activity="retail"):
        """The entry before it in its group, the group's own name when it comes first; None: it isn't in the menu."""
        for g in screens.resolve({}, activity, "owner", frozenset(granted), active)["menu"]:
            paths = [i["path"] for i in g["items"]]
            if "/customer-messages" in paths:
                at = paths.index("/customer-messages")
                return paths[at - 1] if at else g["id"]
        return None

    assert messages.senders()
    for module_id, permission in messages.senders():
        for activity in ("retail", "electronics", "maintenance"):
            assert beside({permission, "customers"}, ["core", "contacts", "finance", module_id], activity) == "/customers"
        assert beside({permission}, ["core", "finance", module_id]) in ("/website", "/repairs"), "no customers for this role: by the module's own screen"
        assert beside({"sales", "customers"}, ["core", "finance", module_id]) is None, "nobody sends without the module's permission"
        assert beside({permission, "customers"}, ["core", "finance", "pos"]) is None, "nor without a module that has messages"
