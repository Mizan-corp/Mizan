"""Who the shop has already, asked before a customer is added at the till (GET /customers/known), and the customers a till
found past its list (GET /customers?ids=)."""
import os

import pytest

from app.platform.tenancy.context import current_tenant_id
from tests.test_ready_sales_pos import _client, _env

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def test_a_customer_is_known_by_the_number_however_it_is_written():
    env, other = await _env(), await _env()
    async with _client() as c:
        async def known(who=env, **asked):
            r = await c.get("/customers/known", params=asked, headers=who["h"]["manager"])
            assert r.status_code == 200, r.text
            return r.json()

        async def add(name, phone=None, who=env):
            r = await c.post("/customers", json={"name": name, "phone": phone}, headers=who["h"]["manager"])
            assert r.status_code == 200, r.text
            return r.json()["id"]

        ali = await add("أحمد  علي", "+20 100 555 0177")
        desk, shop = await add("مكتب", "03 487 6543"), await add("مكتبة النور")
        await add("جار", "01005550177", other)

        for typed in ("01005550177", "٠١٠٠ ٥٥٥ ٠١٧٧", "00201005550177", "010-0555-0177"):
            got = await known(phone=typed, name="أي حد")
            assert (got["phone"], [x["id"] for x in got["customers"]]) == ("01005550177", [ali]), typed
        assert [x["id"] for x in (await known(phone="034876543"))["customers"]] == [desk], "a landline is shorter"
        assert (await known(phone="01005550178", name="أحمد علي"))["customers"] == [], "another number is another person"

        short = await known(phone="0100555")
        assert short["phone"] is None and short["customers"] == [] and set(short["wrong"]) == {"ar", "en"}

        # With no number the name is asked about, whole, and written either way.
        assert [x["id"] for x in (await known(name=" احمد على "))["customers"]] == [ali]
        assert [x["id"] for x in (await known(name="مكتبه النور"))["customers"]] == [shop]
        assert (await known(name="أحمد"))["customers"] == [] and (await known())["customers"] == []

        # One that was stopped is still the one: a second record would hide what he owes.
        r = await c.post(f"/customers/{ali}/deactivate", headers=env["h"]["manager"])
        assert r.status_code == 200, r.text
        assert [(x["id"], x["is_active"]) for x in (await known(phone="01005550177"))["customers"]] == [(ali, False)]

        got = await c.get("/customers", params={"ids": [desk, shop]}, headers=env["h"]["cashier"])
        assert sorted(x["id"] for x in got.json()) == sorted([desk, shop])


async def test_only_who_may_add_customers_asks():
    env = await _env()
    async with _client() as c:
        assert (await c.get("/customers/known", params={"name": "x"})).status_code == 401
        r = await c.get("/customers/known", params={"name": "x"}, headers=env["h"]["cashier"])
        may = (await c.post("/customers", json={"name": "x"}, headers=env["h"]["cashier"])).status_code
        assert r.status_code == may
