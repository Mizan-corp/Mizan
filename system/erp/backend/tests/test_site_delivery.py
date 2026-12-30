"""Delivery zones and pickup (ADR-020 P2-D4), against the database: the owner's API, its refusals,
and the zone and fee an order carries into the Website tab and «اللي وصلك»."""
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.platform.tenancy.context import current_tenant_id
from main import app
from tests.test_product_image_website_card import pytestmark  # noqa: F401
from tests.test_ready_finance import _sql
from tests.test_reporting import _auth
from tests.test_site_order_warehouse import _shop


async def _workspace() -> dict:
    """A shop whose admin holds every site area (test_site_order_warehouse._shop)."""
    env = await _shop()
    return {**env, "h": _auth(env["admin"], env["tenant_id"])}


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_zones_and_pickup_as_the_owner_keeps_them():
    env = await _workspace()
    h = env["h"]
    async with _client() as c:
        empty = (await c.get("/site/delivery", headers=h)).json()
        assert empty == {"zones": [], "pickup": {"enabled": False, "place": "shop", "address": None, "address_en": None, "show_ready": True},
                         "closed_days": []}
        v = (await c.post("/site/delivery/zones", json={"name": "السويس", "name_en": "Suez", "fee": "50",
                                                        "free_above": "1000"}, headers=h)).json()
        v = (await c.post("/site/delivery/zones", json={"name": "الأربعين", "fee": "30", "active": False}, headers=h)).json()
        assert [(z["name"], z["fee"], z["free_above"], z["active"]) for z in v["zones"]] == [
            ("السويس", "50.00", "1000.00", True), ("الأربعين", "30.00", None, False)]
        twice = await c.post("/site/delivery/zones", json={"name": "السويس", "fee": "10"}, headers=h)
        assert twice.status_code == 409 and "السويس" in twice.json()["detail"]
        for bad in ({"name": "x", "fee": "-1"}, {"name": "x", "fee": "1.234"}, {"name": "", "fee": "1"},
                    {"name": "x", "fee": "1", "free_above": "0"}):
            assert (await c.post("/site/delivery/zones", json=bad, headers=h)).status_code == 422, bad
        ids = [z["id"] for z in v["zones"]]
        v = (await c.put("/site/delivery/zones/order", json={"ids": ids[::-1]}, headers=h)).json()
        assert [z["name"] for z in v["zones"]] == ["الأربعين", "السويس"]
        v = (await c.put(f"/site/delivery/zones/{ids[1]}", json={"name": "الأربعين", "fee": "35", "active": True}, headers=h)).json()
        assert v["zones"][0]["fee"] == "35.00" and v["zones"][0]["active"] is True
        no_address = await c.put("/site/delivery/pickup", json={"enabled": True}, headers=h)
        assert no_address.status_code == 422
        v = (await c.put("/site/delivery/pickup", json={"enabled": True, "address": "شارع الجيش"}, headers=h)).json()
        assert v["pickup"] == {"enabled": True, "place": "other", "address": "شارع الجيش", "address_en": None, "show_ready": True}
        v = (await c.delete(f"/site/delivery/zones/{ids[0]}", headers=h)).json()
        assert [z["name"] for z in v["zones"]] == ["الأربعين"]
        assert (await c.delete(f"/site/delivery/zones/{uuid.uuid4()}", headers=h)).status_code == 404
    audits = await _sql(env, "SELECT action_type FROM audit_log WHERE entity_type = 'site_delivery' ORDER BY created_at")
    assert [a.action_type for a in audits] == ["create", "create", "update", "pickup", "delete"]


async def test_checkout_options_offer_only_active_zones_and_pickup_when_on():
    from app.db.base import AsyncSessionLocal
    from app.platform.site.delivery import checkout_options
    from app.platform.tenancy.context import bind_tenant
    env = await _workspace()
    h = env["h"]
    async with _client() as c:
        await c.post("/site/delivery/zones", json={"name": "مقفولة", "fee": "10", "active": False}, headers=h)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        assert await checkout_options(s) is None     # an inactive zone alone is no choice
    async with _client() as c:
        await c.post("/site/delivery/zones", json={"name": "السويس", "fee": "50"}, headers=h)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        options = await checkout_options(s)
    assert [z["name"] for z in options["zones"]] == ["السويس"] and options["pickup"] is None


async def test_the_order_carries_its_zone_into_the_website_tab_and_today():
    env = await _workspace()
    h = env["h"]
    oid = uuid.uuid4()
    await _sql(env, """INSERT INTO storefront_orders (id, tenant_id, order_number, customer_name, customer_phone, delivery_type,
                       zone_id, zone_name, subtotal, delivery_fee, discount_amount, total_amount, status, payment_method, payment_status)
                       VALUES (:id, :t, 'ORD-202612-1234', 'منى', '01001234567', 'delivery', :z, 'السويس', 200, 50, 0, 250,
                               'pending', 'cod', 'unpaid')""", id=oid, t=env["tenant_id"], z=uuid.uuid4())
    async with _client() as c:
        orders = (await c.get("/site/orders", headers=h)).json()["items"]
    # Exact decimal text (sf5 follow-up 2), as the zones' own fees.
    assert (orders[0]["zone_name"], orders[0]["delivery_fee"], orders[0]["total_amount"]) == ("السويس", "50.00", "250.00")


async def test_a_zone_keeps_its_delivery_days_and_the_order_its_english_name():
    # sf2 trial: delivery time per zone; an English confirmation named the zone in Arabic.
    from app.db.base import AsyncSessionLocal
    from app.platform.site.delivery import checkout_options, delivery_charge
    from app.platform.tenancy.context import bind_tenant
    from decimal import Decimal
    env = await _workspace()
    h = env["h"]
    async with _client() as c:
        v = (await c.post("/site/delivery/zones", json={"name": "داخل السويس", "name_en": "Inside Suez", "fee": "50",
                                                        "days_min": 1, "days_max": 2}, headers=h)).json()
        assert (v["zones"][0]["days_min"], v["zones"][0]["days_max"]) == (1, 2)
        zid = v["zones"][0]["id"]
        v = (await c.put(f"/site/delivery/zones/{zid}", json={"name": "داخل السويس", "name_en": "Inside Suez",
                                                              "fee": "50", "days_max": 3}, headers=h)).json()
        assert (v["zones"][0]["days_min"], v["zones"][0]["days_max"]) == (3, 3)
        bad = await c.put(f"/site/delivery/zones/{zid}", json={"name": "x", "days_min": 4, "days_max": 2}, headers=h)
        assert bad.status_code == 422
        assert (await c.post("/site/delivery/zones", json={"name": "y", "days_min": 99}, headers=h)).status_code == 422
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        options = await checkout_options(s)
    charge = delivery_charge(options, "zone:" + zid, Decimal("265"))
    assert (charge["zone_name"], charge["zone_name_en"], charge["fee"]) == ("داخل السويس", "Inside Suez", Decimal("50.00"))


async def test_the_shops_warranty_and_returns_lines():
    # sf2 trial gap c: one line each, both languages, empty is none; site.settings only.
    env = await _workspace()
    h = env["h"]
    async with _client() as c:
        assert (await c.get("/site/delivery/promises", headers=h)).json() == {
            "warranty": None, "warranty_en": None, "returns": None, "returns_en": None}
        v = (await c.put("/site/delivery/promises", json={"warranty": " ضمان سنة من الوكيل ", "warranty_en": "",
                                                          "returns": "استرجاع خلال 14 يوم"}, headers=h)).json()
        assert v == {"warranty": "ضمان سنة من الوكيل", "warranty_en": None, "returns": "استرجاع خلال 14 يوم",
                     "returns_en": None}
        assert (await c.put("/site/delivery/promises", json={"warranty": "x" * 161}, headers=h)).status_code == 422
        assert (await c.get("/site/delivery/promises")).status_code in (401, 403)


async def test_pickup_readiness_and_the_days_with_no_delivery(monkeypatch):
    # sf6 trial: «اعرض مدة التجهيز للاستلام» (on unless turned off), and the weekdays the delivery
    # dates skip. The dates count from today on the platform clock (Africa/Cairo).
    from datetime import datetime
    from app.db.base import AsyncSessionLocal
    from app.platform.site.delivery import checkout_options, zone_days_text
    from app.platform.tenancy import clock
    from app.platform.tenancy.context import bind_tenant
    env = await _workspace()
    h = env["h"]
    async with _client() as c:
        v = (await c.put("/site/delivery/pickup", json={"enabled": True, "address": "شارع الجيش", "show_ready": False},
                         headers=h)).json()
        assert v["pickup"]["show_ready"] is False
        v = (await c.put("/site/delivery/pickup", json={"enabled": True, "address": "شارع الجيش"}, headers=h)).json()
        assert v["pickup"]["show_ready"] is True
        v = (await c.put("/site/delivery/calendar", json={"closed_days": ["fri", "sat", "fri"]}, headers=h)).json()
        assert v["closed_days"] == ["fri", "sat"]
        for bad in ({"closed_days": ["friday"]}, {"closed_days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}):
            assert (await c.put("/site/delivery/calendar", json=bad, headers=h)).status_code == 422, bad
        await c.post("/site/delivery/zones", json={"name": "السويس", "fee": "50", "days_min": 1, "days_max": 2}, headers=h)
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 24, 23, 30, tzinfo=clock.TZ))  # Thursday night
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        options = await checkout_options(s)
    zone = options["zones"][0]
    assert zone["calendar"] == {"today": "2026-12-24", "closed": ["fri", "sat"]}
    # 1–2 days from Thursday, Friday and Saturday closed: Sunday and Monday.
    assert zone_days_text(zone, "ar") == "يصلك بين الأحد، 27 ديسمبر والاثنين، 28 ديسمبر"
    async with _client() as c:
        assert (await c.put("/site/delivery/calendar", json={"closed_days": []}, headers=h)).json()["closed_days"] == []


async def _settings(c, h, **values) -> dict:
    """The settings page «الموقع والتوصيل», after saving `values` on it."""
    if values:
        r = await c.put("/settings/values", json={"values": {f"website.{k}": v for k, v in values.items()}}, headers=h)
        if r.status_code != 200:
            return r.json()["problems"]
    return (await c.get("/settings/pages", headers=h)).json()


async def test_the_settings_page_keeps_what_the_studio_keeps():
    env = await _workspace()
    h = env["h"]
    async with _client() as c:
        page = await _settings(c, h)
        v = page["values"]
        assert (v["website.pickup"], v["website.pickup_place"], v["website.pickup_ready"], v["website.closed_days"], v["website.warranty"]) == (
            False, "shop", True, "", "")
        assert page["now"]["delivery"]["en"] == "No delivery areas · No collection from the shop"
        await c.post("/site/delivery/zones", json={"name": "السويس", "fee": "50", "free_above": "1000", "days_min": 1, "days_max": 2}, headers=h)
        await c.put("/site/delivery/pickup", json={"enabled": True, "address": "شارع الجيش", "show_ready": False}, headers=h)
        await c.put("/site/delivery/calendar", json={"closed_days": ["sat", "fri"]}, headers=h)
        await c.put("/site/delivery/promises", json={"warranty": "سنة", "returns": "خلال أسبوع"}, headers=h)
        page = await _settings(c, h)
        v = page["values"]
        assert (v["website.pickup"], v["website.pickup_place"], v["website.pickup_address"], v["website.pickup_ready"]) == (True, "other", "شارع الجيش", False)
        assert (v["website.closed_days"], v["website.warranty"], v["website.returns"]) == ("sat,fri", "سنة", "خلال أسبوع")
        assert page["now"]["delivery"]["ar"] == "منطقة توصيل واحدة · استلام من المحل"
        # Saved here, it is what the Studio and the site read; what wasn't sent stays.
        await _settings(c, h, closed_days="fri", warranty="سنتين", pickup_ready=True)
        got = (await c.get("/site/delivery", headers=h)).json()
        assert got["closed_days"] == ["fri"] and got["pickup"] == {"enabled": True, "place": "other", "address": "شارع الجيش", "address_en": None, "show_ready": True}
        assert (await c.get("/site/delivery/promises", headers=h)).json() == {"warranty": "سنتين", "warranty_en": None, "returns": "خلال أسبوع", "returns_en": None}
        for bad in ({"closed_days": "friday"}, {"closed_days": "sat,sun,mon,tue,wed,thu,fri"}, {"closed_days": "fri,fri"}, {"warranty": "x" * 161}):
            assert list(await _settings(c, h, **bad)) == [f"website.{k}" for k in bad], bad


async def test_collecting_at_the_shop_follows_the_shops_address():
    env = await _workspace()
    h = env["h"]
    await _sql(env, "DELETE FROM store_settings WHERE tenant_id = :t AND key IN ('store_address', 'business_profile')", t=env["tenant_id"])
    async with _client() as c:
        # No address to give the customer, wherever it is meant to be.
        assert "بيانات المحل" in (await _settings(c, h, pickup=True))["website.pickup_place"]["ar"]
        assert (await _settings(c, h, pickup=True, pickup_place="other"))["website.pickup_address"]["en"] == "Write the address customers collect from."
        assert (await c.get("/site/delivery", headers=h)).json()["pickup"]["enabled"] is False
        await c.put("/settings/values", json={"values": {"settings.address": "شارع الجيش", "settings.address_en": "El Geish St"}}, headers=h)
        await _settings(c, h, pickup=True)
        pickup = (await c.get("/site/delivery", headers=h)).json()["pickup"]
        assert (pickup["place"], pickup["address"], pickup["address_en"]) == ("shop", "شارع الجيش", "El Geish St")
        await c.put("/settings/values", json={"values": {"settings.address": "شارع النيل"}}, headers=h)
        pickup = (await c.get("/site/delivery", headers=h)).json()["pickup"]
        assert pickup["address"] == "شارع النيل"
        # The Studio sends back the address it was shown: still the shop's. Another one is another place.
        assert (await c.put("/site/delivery/pickup", json=pickup, headers=h)).json()["pickup"]["place"] == "shop"
        other = (await c.put("/site/delivery/pickup", json={**pickup, "address": "المخزن"}, headers=h)).json()["pickup"]
        assert (other["place"], other["address"]) == ("other", "المخزن")


async def test_the_customers_choices_are_shown_before_saving():
    env = await _workspace()
    h = env["h"]

    async def shown(c, lang="ar", **values):
        r = await c.post("/settings/preview", headers=h, json={"section": "delivery/zones", "lang": lang, "values": {f"website.{k}": v for k, v in values.items()}})
        assert r.status_code == 200, r.text
        return r.json()["html"]

    async with _client() as c:
        assert "التوصيل بنتفق عليه بعد الطلب." in await shown(c)
        await c.post("/site/delivery/zones", json={"name": "<السويس>", "name_en": "Suez", "fee": "50", "free_above": "1000", "days_min": 1, "days_max": 2}, headers=h)
        await c.post("/site/delivery/zones", json={"name": "الغردقة", "fee": "80", "active": False}, headers=h)
        ar = await shown(c, pickup=True, pickup_place="other", pickup_address="شارع الجيش")
        assert "&lt;السويس&gt;" in ar and "50 ج.م" in ar and "مجاني من 1,000 ج.م" in ar and "شارع الجيش" in ar
        assert "الغردقة" not in ar and "<script" not in ar
        en = await shown(c, "en", pickup=True, pickup_place="other", pickup_address="Geish St")
        assert "Suez" in en and "EGP 50" in en and "Collect from the shop" in en and "Free" in en
        assert (await c.get("/site/delivery", headers=h)).json()["pickup"]["enabled"] is False
