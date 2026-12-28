"""The price of a repair and the customer's answer: an approval is for one exact amount, and says who
wrote it down, when and how. A changed price asks again. Runs on a real, migrated Postgres."""
import asyncio
import os
import uuid

import pytest
from sqlalchemy import text

from tests.test_repairs_customer import _book, _sql
from tests.test_repairs_module import BYPASS, _client, cleanup_db_connections, shops  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
DESK, BOSS = ["repairs:view", "repairs:manage"], ["repairs:view", "repairs:manage", "repairs:price"]


async def _shop(shops, sector=None):  # noqa: F811
    t, h = await shops(["core", "repairs"], boss=BOSS, desk=DESK, viewer=["repairs:view"])
    if sector:
        await _sql(t, "UPDATE tenants SET sector = :s WHERE id = :t", s=sector)
    return t, h


async def _price(c, ticket, headers, amount="1850", **over):
    return await c.post(f"/repairs/tickets/{ticket['id']}/price", json={"amount": amount, **over}, headers=headers)


async def _answer(c, ticket, headers, price, answer="approved", via="counter"):
    return await c.post(f"/repairs/tickets/{ticket['id']}/price-answer", headers=headers,
                        json={"price_id": price["id"], "answer": answer, "via": via})


async def _detail(c, ticket, headers) -> dict:
    return (await c.get(f"/repairs/tickets/{ticket['id']}", headers=headers)).json()


async def test_an_approval_is_for_the_exact_price_and_a_changed_one_asks_again(shops):  # noqa: F811
    _, h = await _shop(shops)
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        assert ticket["price"] is None
        r = await _price(c, ticket, h["boss"], "1850.5", note=" تغيير الشاشة ")
        assert r.status_code == 200, r.text
        first = r.json()["item"]["price"]
        assert (first["amount"], first["currency"], first["note"], first["state"], first["set_by"]) == ("1850.50", "EGP", "تغيير الشاشة", "asked", "boss")

        got = (await _answer(c, ticket, h["desk"], first, via="phone")).json()["item"]["price"]
        assert (got["id"], got["state"], got["answered_via"], got["answered_by"]) == (first["id"], "approved", "phone", "desk")
        assert got["answered_at"] and got["set_at"] <= got["answered_at"]
        # The same price again changes nothing; another amount, or another scope, is not approved.
        assert (await _price(c, ticket, h["boss"], "1850.50", note="تغيير الشاشة")).json()["item"]["price"] == got
        for change in ({"amount": "1850.51", "note": "تغيير الشاشة"}, {"amount": "1850.51", "note": "الشاشة والبطارية"}):
            new = (await _price(c, ticket, h["boss"], **change)).json()["item"]["price"]
            assert (new["state"], new["answered_by"], new["amount"]) == ("asked", None, "1850.51")
        # An answer to the price that was on the screen before is refused, whatever it says.
        late = await _answer(c, ticket, h["desk"], first)
        assert late.status_code == 409 and "السعر اتغيّر" in late.json()["detail"]
        detail = await _detail(c, ticket, h["viewer"])
        assert [(p["amount"], p["state"]) for p in detail["prices"]] == [("1850.51", "asked"), ("1850.51", "asked"), ("1850.50", "approved")]
        assert detail["item"]["price"] == detail["prices"][0]
        assert (await c.get("/repairs/tickets", headers=h["viewer"])).json()["items"][0]["price"]["amount"] == "1850.51"


async def test_an_old_note_does_not_stay_beside_a_new_price(shops):  # noqa: F811
    _, h = await _shop(shops)
    async with _client() as c:
        ticket = await _book(c, h["desk"], public_note="تغيير الشاشة 1,850 ج.م")
        kept = (await _price(c, ticket, h["boss"], "2100")).json()["item"]
        assert kept["public_note"] == "تغيير الشاشة 1,850 ج.م", "only when asked"
        for amount in ("2100", "2200"):  # the same price again, then another
            assert (await _price(c, ticket, h["boss"], amount, clear_public_note=True)).json()["item"]["public_note"] is None
            await c.post(f"/repairs/tickets/{ticket['id']}/stage", json={"stage": "received", "public_note": "1,850"}, headers=h["desk"])


async def test_a_customer_may_change_their_mind_and_both_answers_stay_written(shops):  # noqa: F811
    _, h = await _shop(shops)
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        price = (await _price(c, ticket, h["boss"])).json()["item"]["price"]
        no = (await _answer(c, ticket, h["desk"], price, "declined")).json()["item"]["price"]
        assert (await _answer(c, ticket, h["desk"], no, "declined")).json()["item"]["price"] == no
        yes = (await _answer(c, ticket, h["desk"], no, "approved", "phone")).json()["item"]["price"]
        assert (yes["amount"], yes["state"], yes["set_by"]) == ("1850.00", "approved", "boss") and yes["id"] != no["id"]
        assert [p["state"] for p in (await _detail(c, ticket, h["desk"]))["prices"]] == ["approved", "declined"]
        # Declined, the same price given again asks again.
        no = (await _answer(c, ticket, h["desk"], yes, "declined")).json()["item"]["price"]
        assert (await _price(c, ticket, h["boss"])).json()["item"]["price"]["state"] == "asked"


async def test_who_gives_a_price_and_who_writes_the_answer(shops):  # noqa: F811
    from app.platform.permissions.roles import ROLE_LABELS, standard_permissions

    assert {r for r in ROLE_LABELS if "repairs:price" in standard_permissions(r)} == {"admin", "manager"}
    _, h = await _shop(shops)
    _, other = await _shop(shops)
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        assert (await _price(c, ticket, h["desk"])).status_code == 403
        assert (await _price(c, ticket, other["boss"])).status_code == 404
        price = (await _price(c, ticket, h["boss"])).json()["item"]["price"]
        assert (await _answer(c, ticket, h["viewer"], price)).status_code == 403
        assert (await _answer(c, ticket, other["desk"], price)).status_code == 404
        for amount in ("0", "-5", "10.555", "12345678901.00", "x"):
            assert (await _price(c, ticket, h["boss"], amount)).status_code == 422, amount
        # Only the customer answers on the site.
        assert (await _answer(c, ticket, h["desk"], price, via="site")).status_code == 422
        await c.post(f"/repairs/tickets/{ticket['id']}/cancel", json={}, headers=h["desk"])
        assert (await _price(c, ticket, h["boss"], "9")).status_code == 409
        assert (await _answer(c, ticket, h["desk"], price)).status_code == 409


async def test_two_prices_or_answers_at_once_leave_one_that_counts(shops):  # noqa: F811
    t, h = await _shop(shops)
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        assert {r.status_code for r in await asyncio.gather(*(_price(c, ticket, h["boss"], str(a)) for a in (100, 200, 300)))} == {200}
        prices = (await _detail(c, ticket, h["desk"]))["prices"]
        assert sorted(p["amount"] for p in prices) == ["100.00", "200.00", "300.00"]
        # A new price and an approval of the one before it: whichever is first, 999 is never approved.
        await asyncio.gather(_price(c, ticket, h["boss"], "999"), _answer(c, ticket, h["desk"], prices[0]))
        now = (await _detail(c, ticket, h["desk"]))["item"]["price"]
        assert (now["amount"], now["state"]) == ("999.00", "asked")
    from app.db.base import engine

    async with engine.connect() as conn:
        await conn.execute(text(BYPASS))
        numbers = (await conn.execute(text("SELECT number FROM repair_prices WHERE tenant_id = :t ORDER BY 1"), {"t": t})).scalars().all()
    assert numbers == [1, 2, 3, 4]


async def test_the_electronics_stages_follow_the_price(shops):  # noqa: F811
    _, h = await _shop(shops, "electronics")
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        path = f"/repairs/tickets/{ticket['id']}"

        async def stage() -> str:
            return (await _detail(c, ticket, h["desk"]))["item"]["stage"]

        price = (await _price(c, ticket, h["boss"])).json()["item"]["price"]
        assert await stage() == "quote_sent"
        refused = await c.post(f"{path}/stage", json={"stage": "approved"}, headers=h["desk"])
        assert refused.status_code == 409 and "رد العميل" in refused.json()["detail"], "an approval is the customer's answer"
        no = (await _answer(c, ticket, h["desk"], price, "declined")).json()["item"]
        assert no["stage"] == "declined"
        lower = (await _price(c, ticket, h["boss"], "1500")).json()["item"]
        assert (lower["stage"], lower["price"]["state"]) == ("quote_sent", "asked"), "asked again, though two stages back"
        assert (await _answer(c, ticket, h["desk"], lower["price"])).json()["item"]["stage"] == "approved"
        moves = (await c.get(f"{path}/history", headers=h["desk"])).json()["items"]
        assert [m["to"] for m in moves] == ["approved", "quote_sent", "declined", "quote_sent"]
        # Once the work has started the stage says where the device is; the price says it waits.
        assert (await c.post(f"{path}/stage", json={"stage": "repairing"}, headers=h["desk"])).status_code == 200
        more = (await _price(c, ticket, h["boss"], "2000")).json()["item"]
        assert (more["stage"], more["price"]["state"]) == ("repairing", "asked")
        assert (await c.get(f"{path}/messages", headers=h["desk"])).json()["suggested"] == "repair.price"
        assert (await _answer(c, ticket, h["desk"], more["price"])).json()["item"]["stage"] == "repairing"
        # Without a price the stages move by hand, as before.
        plain = await _book(c, h["desk"])
        assert (await c.post(f"/repairs/tickets/{plain['id']}/stage", json={"stage": "approved"}, headers=h["desk"])).status_code == 200


async def test_the_message_asks_for_the_exact_price(shops):  # noqa: F811
    _, h = await _shop(shops)
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        price = (await _price(c, ticket, h["boss"], "1850", note="تغيير الشاشة")).json()["item"]["price"]
        out = (await c.get(f"/repairs/tickets/{ticket['id']}/messages", headers=h["desk"])).json()
        ask = out["items"][0]
        assert (out["suggested"], ask["id"]) == ("repair.price", "repair.price")
        code = ticket["tracking_code"]
        assert ask["text"] == f"أهلاً منى، معاك Repairs. تكلفة إصلاح جهازك لابتوب Dell (كود {code}): 1,850 ج.م. تغيير الشاشة. موافق نبدأ؟ رد علينا هنا."
        assert "costs 1,850 EGP. تغيير الشاشة. Shall we start? Reply here." in ask["text_en"]
        await _answer(c, ticket, h["desk"], price)
        assert "price" not in [i["id"] for i in (await c.get(f"/repairs/tickets/{ticket['id']}/messages", headers=h["desk"])).json()["items"]]


async def test_the_database_refuses_half_an_answer(shops):  # noqa: F811
    t, h = await _shop(shops)
    async with _client() as c:
        ticket = await _book(c, h["desk"])
    row = "INSERT INTO repair_prices (tenant_id, ticket_id, number, amount, currency, decision, decided_at, decided_via) VALUES (:t, :k, 1, {}, 'EGP', {})"
    for amount, answer in (("0", "NULL, NULL, NULL"), ("5", "'approved', NULL, NULL"), ("5", "'approved', now(), 'guess'"), ("5", "NULL, now(), 'phone'")):
        with pytest.raises(Exception, match="ck_repair_prices"):
            await _sql(t, row.format(amount, answer), k=uuid.UUID(ticket["id"]))
