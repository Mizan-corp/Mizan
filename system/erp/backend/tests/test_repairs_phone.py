"""A ticket's phone is one somebody can call, and the customer's name and number can be put right (tester, 28 December: a
ticket took "abc" as a phone, and nothing on it corrected that). Runs on a real, migrated Postgres (DATABASE_URL)."""
import os

import pytest
from sqlalchemy import text

from app.platform.messaging.consent import key
from app.platform.settings.countries.phone import callable_number
from tests.test_repairs_customer import _book
from tests.test_repairs_module import _client, cleanup_db_connections, shops  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
DESK = ["repairs:view", "repairs:manage"]


@pytest.mark.parametrize("typed, kept", [
    ("01012345678", "01012345678"), ("٠١٠ ١٢٣٤ ٥٦٧٨", "01012345678"), ("+20 101 234 5678", "01012345678"),
    ("1012345678", "01012345678"), ("(02) 2735-1234", "0227351234"), ("27351234", "27351234"),
    ("0133251234", "0133251234"), ("0190000003", "0190000003"),  # the screen asks about these two
    ("+20 2 27351234", "+20227351234"), ("+49 151 12345678", "+4915112345678"), ("0049 151 12345678", "+4915112345678"),
    ("abc", None), ("01012345678 abc", None), ("", None), ("12345", None), ("0101234567", None), ("010123456789", None),
    ("+20101234567", None), ("+1234", None), ("1" * 16, None), (None, None),
])
def test_a_phone_is_one_somebody_can_call(typed, kept):
    assert callable_number(typed) == kept


def test_whatsapp_opens_mobiles_and_numbers_from_abroad_and_not_a_landline():
    assert [key(n, None) for n in ("01012345678", "+4915112345678", "0227351234")] == ["+201012345678", "+4915112345678", None]


async def _rows(tenant, sql: str, **values):
    from app.db.base import engine

    async with engine.begin() as conn:
        await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        return (await conn.execute(text(sql), {"t": tenant, **values})).all()


async def test_a_ticket_refuses_a_phone_nobody_can_call_and_keeps_one_shape(shops):  # noqa: F811
    _, h = await shops(["core", "repairs"], desk=DESK)
    async with _client() as c:
        r = await c.post("/repairs/tickets", headers=h["desk"], json={"customer_name": "منى", "customer_phone": "abc", "device_label": "iPhone 13"})
        assert r.status_code == 422 and "01012345678" in r.json()["detail"], r.text
        assert (await _book(c, h["desk"], customer_phone="+20 101 234 5678"))["customer_phone"] == "01012345678"
        page = (await c.get("/repairs/tickets", headers=h["desk"])).json()
        assert len(page["items"]) == 1
        wrong = page["phone"].pop("wrong")
        assert page["phone"] == {"cc": "20", "trunk": "0", "length": 10, "starts": ["10", "11", "12", "15"]}
        assert "01012345678" in wrong["ar"] and "01012345678" in wrong["en"]


async def test_the_customers_name_and_number_are_put_right_at_any_stage(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK, viewer=["repairs:view"])
    _, other = await shops(["core", "repairs"], desk=DESK)
    async with _client() as c:
        # The stranger 01099999999 was written for this customer, who agreed to messages; the stranger said no elsewhere.
        theirs = await _book(c, h["desk"], customer_phone="01099999999", messages_ok=False)
        ticket = await _book(c, h["desk"], customer_phone="01099999999", messages_ok=True)
        await _rows(t, "UPDATE repair_tickets SET stage = 'delivered' WHERE id = :i RETURNING id", i=ticket["id"])
        path = f"/repairs/tickets/{ticket['id']}"
        right = {"customer_name": " منى سالم ", "customer_phone": "0101 234 5678"}
        for headers, status in ((h["viewer"], 403), (other["desk"], 404)):
            assert (await c.post(f"{path}/customer", json=right, headers=headers)).status_code == status
        for wrong in ({"customer_phone": "abc"}, {"customer_name": "  "}):
            assert (await c.post(f"{path}/customer", json={**right, **wrong}, headers=h["desk"])).status_code == 422
        for _ in range(2):  # sent twice changes nothing more
            r = await c.post(f"{path}/customer", json=right, headers=h["desk"])
            assert r.status_code == 200, r.text
        item = (await c.get(path, headers=h["desk"])).json()["item"]
        assert (item["customer_name"], item["customer_phone"], item["stage"]) == ("منى سالم", "01012345678", "delivered")

        said = (await c.get(f"{path}/messages", headers=h["desk"])).json()
        assert said["whatsapp"] == "201012345678" and said["consent"]["agreed"] is True, "their yes goes with them"
        stranger = (await c.get(f"/repairs/tickets/{theirs['id']}/messages", headers=h["desk"])).json()
        assert stranger["consent"]["agreed"] is False, "and the stranger's no stands"
    logged = await _rows(t, "SELECT details FROM audit_log WHERE tenant_id = :t AND entity_type = 'repair_ticket' AND entity_id = :i", i=ticket["id"])
    assert len(logged) == 1 and "01099999999" in str(logged[0][0]) and "01012345678" in str(logged[0][0])
