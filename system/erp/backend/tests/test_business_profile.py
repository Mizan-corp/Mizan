"""The business profile (PLAN E1-07, ERP-GAPS G33): what a shop says of itself, in one place.

Name, logo, phones, WhatsApp and its greeting, email, address and map, Facebook, Instagram, the review
link, the commercial register and the tax number. The details documents already print stay in the
settings they were in. Each detail has its own "show on the site", off until the owner turns it on, so
nothing saved for the invoices becomes public by itself, and a detail emptied is off again.
"""
import json
import os
import uuid

import pytest
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.platform.settings import business_profile
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_c_stock_pur import _client, _env, _exec, _rows, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

FULL = {
    "name": "كمبيوتر النور", "name_ar": "", "name_en": "Al Nour Computers", "phone": "062 333 4444", "phone2": "19123",
    "whatsapp": "010 1234 5678", "greeting_ar": "أهلاً، عايز أسأل عن", "greeting_en": "Hello, I'd like to ask about",
    "email": "Shop@Example.com", "address": "شارع الجيش، السويس", "address_en": "El Geish St, Suez",
    "map_url": "maps.app.goo.gl/AbC123", "facebook": "https://www.facebook.com/alnour", "instagram": "https://instagram.com/alnour",
    "review_url": "https://g.page/r/CxYz/review", "commercial_register": "12345", "tax_number": "123-456-789",
}
DETAILS = {"name", "logo", "phone", "phone2", "whatsapp", "email", "address", "map", "facebook", "instagram", "review",
           "register", "tax_number"}


async def _get(c, env, who="manager"):
    r = await c.get("/settings/business-profile", headers=env["h"][who])
    assert r.status_code == 200, r.text
    return r.json()


async def _put(c, env, who="manager", lang="ar", **body):
    return await c.put(f"/settings/business-profile?lang={lang}", json=body, headers=env["h"][who])


async def _published(env) -> dict:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        rows = await s.scalar(text("SELECT " + business_profile.ROWS_SQL.format(tenant="CAST(:t AS uuid)")), {"t": env["tenant_id"]})
    current_tenant_id.set(None)
    return business_profile.published(rows, "eg")


async def test_details_already_saved_are_there_and_none_is_public():
    env = await _env()
    for key, value in (("store_name", "محل قديم"), ("store_phone", "0100 000 0000"), ("store_address", "بيت المالك"),
                       ("tax_number", "987654321"), ("logo_url", "/uploads/x/logo.png")):
        await _exec(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, :k, :v)", i=uuid.uuid4(), k=key, v=value)
    async with _client() as c:
        got = await _get(c, env)
    v = got["values"]
    assert (v["name"], v["phone"], v["address"], v["tax_number"], v["logo_url"]) == (
        "محل قديم", "0100 000 0000", "بيت المالك", "987-654-321", "/uploads/x/logo.png")
    assert set(got["show"]) == DETAILS and not any(got["show"].values())
    assert await _published(env) == {}


async def test_only_the_details_switched_on_are_published_each_by_itself():
    env = await _env()
    async with _client() as c:
        r = await _put(c, env, values=FULL)
        assert r.status_code == 200, r.text
        assert await _published(env) == {}  # saving publishes nothing
        r = await _put(c, env, show={"phone": True, "whatsapp": True})
        assert r.status_code == 200 and [k for k, on in r.json()["show"].items() if on] == ["phone", "whatsapp"]
        assert await _published(env) == {
            "phones": ["062 333 4444"],
            "whatsapp": {"digits": "201012345678", "number": "010 1234 5678",
                         "greeting": {"ar": "أهلاً، عايز أسأل عن", "en": "Hello, I'd like to ask about"}}}
        await _put(c, env, show={"phone": False, "whatsapp": False, "address": True, "map": True, "tax_number": True, "register": True,
                                 "review": True, "name": True, "phone2": True, "email": True, "facebook": True, "instagram": True})
    assert await _published(env) == {
        "name": {"ar": "كمبيوتر النور", "en": "Al Nour Computers"}, "phones": ["19123"], "email": "shop@example.com",
        "address": {"ar": "شارع الجيش، السويس", "en": "El Geish St, Suez"}, "map": "https://maps.app.goo.gl/AbC123",
        "facebook": "https://www.facebook.com/alnour", "instagram": "https://instagram.com/alnour",
        "review": "https://g.page/r/CxYz/review", "register": "12345", "tax_number": "123-456-789"}


async def test_an_emptied_detail_is_off_and_filling_it_again_doesnt_publish_it():
    env = await _env()
    async with _client() as c:
        await _put(c, env, values={"phone": "0623334444"}, show={"phone": True})
        assert (await _published(env))["phones"] == ["0623334444"]
        r = await _put(c, env, values={"phone": ""})
        assert r.json()["show"]["phone"] is False
        await _put(c, env, values={"phone": "01000000000"})  # another number, private until shown
        assert await _published(env) == {}
        # The same when the general settings emptied it.
        await _put(c, env, show={"phone": True})
        for value in ("", "01111111111"):
            assert (await c.put("/settings", json={"store_phone": value}, headers=env["h"]["manager"])).status_code == 200
        assert await _published(env) == {}
        # A detail that holds nothing can't be switched on ahead of time.
        assert (await _put(c, env, show={"email": True})).json()["show"]["email"] is False


async def test_the_same_details_are_what_documents_print():
    env = await _env()
    async with _client() as c:
        await _put(c, env, values={**FULL, "phone": "0623334444"})
        s = (await c.get("/settings", headers=env["h"]["manager"])).json()
        vat = (await c.get("/settings/vat", headers=env["h"]["manager"])).json()
        # The general settings can't write past the profile's checks.
        assert (await c.put("/settings", json={"business_profile": "{}"}, headers=env["h"]["manager"])).status_code == 422
    assert (s["store_name"], s["store_phone"], s["store_address"], s["company_name_en"]) == (
        "كمبيوتر النور", "0623334444", "شارع الجيش، السويس", "Al Nour Computers")
    assert vat["tax_number"] == "123456789"


@pytest.mark.parametrize("field, value, ar, en", [
    ("phone", "اتصل بينا", "رقم التليفون", "phone number"),
    ("whatsapp", "0623334444", "موبايل", "mobile"),
    ("email", "shop@", "البريد", "email"),
    ("map_url", "https://evil.example/maps", "خرائط جوجل", "Google Maps"),
    ("facebook", "https://instagram.com/x", "فيسبوك", "Facebook"),
    ("instagram", "javascript:alert(1)", "إنستجرام", "Instagram"),
    ("review_url", "https://example.com/review", "جوجل", "Google"),
    ("tax_number", "12", "9 أرقام", "9 digits"),
    ("greeting_ar", "ا" * 301, "300", "300"),
    ("nickname", "x", "nickname", "nickname"),
])
async def test_a_wrong_detail_is_refused_in_the_screens_language(field, value, ar, en):
    env = await _env()
    async with _client() as c:
        for lang, words in (("ar", ar), ("en", en)):
            r = await _put(c, env, lang=lang, values={"name": "محل", field: value})
            assert r.status_code == 422 and words in r.json()["detail"], r.text
        assert (await _get(c, env))["values"]["name"] == ""  # nothing of it was saved


async def test_a_vat_registered_shop_keeps_its_tax_number():
    env = await _env()
    async with _client() as c:
        await c.put("/settings", json={"tax_number": "123456789", "vat_registered": "true"}, headers=env["h"]["manager"])
        assert (await _put(c, env, values={"tax_number": ""})).status_code == 422
        assert (await _get(c, env))["values"]["tax_number"] == "123-456-789"


async def test_only_who_runs_the_workspace_reads_and_writes_it():
    env, other = await _env(), await _env()
    async with _client() as c:
        for who in ("cashier", "storekeeper"):
            assert (await c.get("/settings/business-profile", headers=env["h"][who])).status_code == 403
            assert (await _put(c, env, who, values={"name": "x"})).status_code == 403
        await _put(c, env, values=FULL, show={k: True for k in DETAILS})
        assert (await _get(c, other))["values"]["name"] == ""
    assert await _published(other) == {}


async def test_a_damaged_record_publishes_nothing():
    env = await _env()
    await _exec(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, 'store_phone', '0623334444')", i=uuid.uuid4())
    for value in ("not json", json.dumps([1]), json.dumps({"show": "yes"}), json.dumps({"show": {"phone": "yes"}})):
        await _exec(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, 'business_profile', :v)"
                         " ON CONFLICT (tenant_id, key) DO UPDATE SET value = EXCLUDED.value", i=uuid.uuid4(), v=value)
        assert await _published(env) == {}, value
