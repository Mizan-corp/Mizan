"""What a repair shop's people start with: the home's three cards, which add up to every open ticket, and the two roles
the repairs module makes itself. Runs on a real, migrated Postgres."""
import os

import pytest

from tests.test_repairs_customer import _book
from tests.test_repairs_module import _client, cleanup_db_connections, shops  # noqa: F401  (fixtures)
from tests.test_repairs_price import _answer, _price, _shop

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


@pytest.mark.parametrize("sector", [None, "electronics"])
async def test_every_open_ticket_is_in_one_card_which_opens_exactly_what_it_counts(shops, sector):  # noqa: F811
    _, h = await _shop(shops, sector)
    async with _client() as c:
        async def cards() -> dict:
            r = await c.get("/repairs/tickets/open", headers=h["viewer"])
            assert r.status_code == 200, r.text
            for card, count in r.json().items():
                assert len(await listed(card)) == count, card
            return r.json()

        async def listed(card) -> set:
            return {t["id"] for t in (await c.get("/repairs/tickets", params={"now": card}, headers=h["viewer"])).json()["items"]}

        async def move(ticket, stage):
            r = await c.post(f"/repairs/tickets/{ticket['id']}/stage", json={"stage": stage}, headers=h["desk"])
            assert r.status_code == 200, r.text

        assert await cards() == {"ready": 0, "answer": 0, "workshop": 0}
        a, b, d, e = [await _book(c, h["desk"]) for _ in range(4)]
        assert await cards() == {"ready": 0, "answer": 0, "workshop": 4}
        first = (await _price(c, a, h["boss"])).json()["item"]["price"]
        assert await listed("answer") == {a["id"]}
        await _answer(c, a, h["desk"], first)
        assert await cards() == {"ready": 0, "answer": 0, "workshop": 4}
        await _price(c, a, h["boss"], "2000")  # another price asks again
        await move(b, "ready")
        assert await cards() == {"ready": 1, "answer": 1, "workshop": 2}
        assert await listed("ready") == {b["id"]}
        await move(a, "ready")  # finished before the customer answered: it is ready, and counted once
        assert await cards() == {"ready": 2, "answer": 0, "workshop": 2}
        await move(b, "delivered")
        await c.post(f"/repairs/tickets/{d['id']}/cancel", json={}, headers=h["desk"])
        assert await cards() == {"ready": 1, "answer": 0, "workshop": 1}
        assert await listed("workshop") == {e["id"]}
        assert (await c.get("/repairs/tickets", params={"now": "elsewhere"}, headers=h["viewer"])).status_code == 422


async def test_a_stage_that_says_the_customer_is_asked_counts_without_a_price(shops):  # noqa: F811
    _, h = await _shop(shops, "electronics")
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        for stage in ("diagnosis", "quote_sent"):
            r = await c.post(f"/repairs/tickets/{ticket['id']}/stage", json={"stage": stage}, headers=h["desk"])
            assert r.status_code == 200, r.text
        assert (await c.get("/repairs/tickets/open", headers=h["viewer"])).json() == {"ready": 0, "answer": 1, "workshop": 0}



@pytest.mark.parametrize("activity", ["electronics", "retail"])
def test_the_desk_takes_money_and_the_technician_none_and_both_start_at_the_tickets(activity):
    from app.framework.screens import resolve
    from app.platform.permissions.access import roles_with_work
    from app.platform.permissions.positions import declared_positions, suggested_roles
    from app.platform.permissions.roles import ROLE_LABELS, standard_permissions

    on = ["core", "contacts", "inventory", "sales", "pos", "finance", "repairs"]
    seen = {}
    for role in ("repairs_desk", "repairs_technician"):
        grants = frozenset(standard_permissions(role))
        page = resolve(None, activity, role, grants, on)
        assert page["home"] == "/repairs"
        seen[role] = grants, {s["path"] for s in page["screens"]}
        assert {role} <= roles_with_work(on) and role not in roles_with_work(["core", "pos"])
    (desk, desk_sees), (tech, tech_sees) = seen.values()
    assert tech == {"repairs:view", "repairs:manage"}
    assert desk - tech == {"repairs:bill", "shifts", "customers"}
    assert "/shifts" in desk_sees and not tech_sees & {"/shifts", "/pos", "/products", "/inventory", "/finance", "/customers"}
    if activity == "electronics":
        assert suggested_roles(activity, "repair_technician") == ["repairs_technician"]
        assert suggested_roles(activity, "front_desk")[0] == "repairs_desk"
        assert all(set(p["suggested_roles"]) <= set(ROLE_LABELS) for p in declared_positions()[activity])
        cards = [w["id"] for w in resolve(None, activity, "repairs_technician", tech, on)["dashboard"]]
        assert cards == ["repairs.ready", "repairs.answer", "repairs.workshop"]
