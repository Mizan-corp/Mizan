"""Finding a customer or a supplier of a shop with more of them than one page holds (GET /customers, GET /suppliers): by any word
of the name, written either way, by the number however it is spaced, and, once chosen at a till, by `ids`."""
import os

import pytest

from app.platform.tenancy.context import current_tenant_id
from tests.test_ready_sales_pos import _client, _env, _sql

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


async def test_a_supplier_is_found_the_same_way():
    """The purchase order's form chose from the first 500, so a shop with more couldn't order from the rest."""
    env, other = await _env(), await _env()
    async with _client() as c:
        async def add(name, phone=None, who=env):
            r = await c.post("/suppliers", json={"name": name, "phone": phone}, headers=who["h"]["manager"])
            assert r.status_code == 201, r.text
            return r.json()["id"]

        async def found(typed, **asked):
            r = await c.get("/suppliers", params={"search": typed, **asked}, headers=env["h"]["manager"])
            assert r.status_code == 200, r.text
            return [x["id"] for x in r.json()["items"]]

        cables, paper = await add("شركة النور للكابلات", "+20 100 555 0177"), await add("الأمانة لتجارة الورق 100%")
        await add("شركة النور للكابلات", "01005550177", other)
        for typed in ("النور", "كابلات شركه", "01005550177", "٠١٠٠٥٥٥٠١٧٧", "0100 555"):
            assert await found(typed) == [cables], typed
        assert await found("الامانه 100%", page_size=9) == [paper] and await found("النور الورق") == []
        cards = await c.get("/suppliers/summary", params={"search": "الامانة"}, headers=env["h"]["manager"])
        assert cards.json()["total"] == 1, "the list's cards count what it shows"
        assert (await c.get("/purchases/suppliers/export", params={"search": "الامانة"}, headers=env["h"]["manager"])).status_code == 200


async def test_the_last_of_510_suppliers_is_found():
    """Past the 500 the form was given, a supplier typed as a new one got a second account."""
    env = await _env()
    await _sql(env, "INSERT INTO suppliers (id, tenant_id, name) SELECT gen_random_uuid(), :t, CASE WHEN n = 510 THEN 'يوسف أحمد للورق' "
                    "ELSE 'مورد ' || lpad(n::text, 3, '0') END FROM generate_series(1, 510) n", t=env["tid"])
    async with _client() as c:
        async def names(**asked):
            r = await c.get("/suppliers", params=asked, headers=env["h"]["manager"])
            assert r.status_code == 200, r.text
            return [s["name"] for s in r.json()["items"]], r.json()["total"]

        first, total = await names(page_size=500)
        assert total == 510 and "يوسف أحمد للورق" not in first
        for typed in ("يوسف أحمد للورق", "يوسف احمد للورق", "احمد"):
            assert await names(search=typed, page_size=9) == (["يوسف أحمد للورق"], 1), typed
