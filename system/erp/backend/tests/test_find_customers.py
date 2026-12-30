"""Finding a customer of a shop with more of them than one page holds (GET /customers): by any word of the name, written
either way, by the number however it is spaced, and, once chosen at a till, by `ids`."""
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


async def test_a_customer_past_the_first_page_is_found():
    env, other = await _env(), await _env()
    async with _client() as c:
        async def add(name, phone=None, who=env):
            r = await c.post("/customers", json={"name": name, "phone": phone}, headers=who["h"]["manager"])
            assert r.status_code == 200, r.text
            return r.json()["id"]

        async def found(**asked):
            r = await c.get("/customers", params=asked, headers=env["h"]["cashier"])
            assert r.status_code == 200, r.text
            return [x["id"] for x in r.json()]

        ali, shop, plain = await add("أحمد علي حسن", "+20 100 555 0177"), await add("مكتبة النور 100%"), await add("بلال", "0225550177")
        theirs = await add("أحمد علي حسن", "01005550177", other)

        for typed in ("احمد", "أحمد حسن", "حسن على", "01005550177", "٠١٠٠٥٥٥٠١٧٧", "0100 555", "+201005550177", "010-0555"):
            assert await found(search=typed) == [ali], typed
        assert await found(search="مكتبه 100%") == [shop] and await found(search="أحمد بلال") == []
        assert set(await found(search="5550177")) == {ali, plain}, "part of two numbers"
        # Whatever part of a number found it before, as it was written, still does.
        two = await add("شركة رقمين", "02-2555 0199 / 0122.333 (7) x12")
        for phone, who in (("+20 100 555 0177", ali), ("02-2555 0199 / 0122.333 (7) x12", two)):
            for i in range(0, len(phone), 2):
                for j in range(i + 1, min(i + 10, len(phone)) + 1, 3):
                    if phone[i:j].strip(" +-./()"):
                        assert who in await found(search=phone[i:j]), phone[i:j]
        assert await found(search="-") == [], "a mark alone is no number"
        assert ali in await found(search="  "), "nothing typed is the whole list"

        assert set(await found(ids=[ali, shop, theirs])) == {ali, shop}, "another shop's customer is nobody here"
        assert (await c.get("/customers", params={"ids": [ali] * 51}, headers=env["h"]["cashier"])).status_code == 422

        export = await c.get("/customers/summary", params={"search": "احمد"}, headers=env["h"]["manager"])
        assert export.json()["total"] == 1, "the list's cards count what it shows"
