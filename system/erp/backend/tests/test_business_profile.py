"""The shop's details (PLAN E1-07, ERP-GAPS G33): what a shop says of itself, in one place.

They are the settings page "shop", saved with everything else on it (PUT /settings/values). The details documents
print stay in the settings they were in. Each has its own switch for the website, declared by that module
and off until the owner turns it on, so nothing saved for the invoices becomes public by itself, and a
detail emptied is off again.
"""
import base64
import io
import json
import os
import uuid

import pytest
from PIL import Image
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.platform.settings import business_profile
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_c_stock_pur import _client, _env, _exec, _rows, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

FULL = {
    "name": "كمبيوتر النور", "name_en": "Al Nour Computers", "phone": "062 333 4444", "phone2": "19123", "whatsapp": "010 1234 5678",
    "email": "Shop@Example.com", "address": "شارع الجيش، السويس", "address_en": "El Geish St, Suez",
    "map_url": "maps.app.goo.gl/AbC123", "facebook": "https://www.facebook.com/alnour", "instagram": "https://instagram.com/alnour",
    "review_url": "https://g.page/r/CxYz/review", "commercial_register": "12345",
}
GREETINGS = {"greeting_ar": "أهلاً، عايز أسأل عن", "greeting_en": "Hello, I'd like to ask about"}
SWITCHES = {"name", "logo", "phone", "phone2", "whatsapp", "email", "address", "map", "facebook", "instagram", "review",
            "register", "tax_number"}


async def _all(env, sql: str) -> list[tuple]:
    return [tuple(row.values()) for row in await _rows(env, sql, t=env["tenant_id"])]


async def _shop(website: bool = True) -> dict:
    env = await _env()
    await _exec(env, "UPDATE tenants SET active_modules = :m WHERE id = :t",
                m=json.dumps(["core", "inventory", "sales", *(["website"] if website else [])]))
    return env


async def _keep(env, **settings):
    for key, value in settings.items():
        await _exec(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, :k, :v)"
                         " ON CONFLICT (tenant_id, key) DO UPDATE SET value = EXCLUDED.value", i=uuid.uuid4(), k=key, v=value)


async def _pages(c, env, who="manager") -> dict:
    r = await c.get("/settings/pages", headers=env["h"][who])
    assert r.status_code == 200, r.text
    return r.json()


async def _put(c, env, who="manager", site=None, **details):
    values = {**{f"settings.{k}": v for k, v in details.items()}, **{f"website.{k}": v for k, v in (site or {}).items()}}
    return await c.put("/settings/values", json={"values": values}, headers=env["h"][who])


async def _saved(c, env, **more) -> dict:
    r = await _put(c, env, **more)
    assert r.status_code == 200, r.text
    return r.json()["values"]


async def _published(env) -> dict:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        rows = await s.scalar(text("SELECT " + business_profile.ROWS_SQL.format(tenant="CAST(:t AS uuid)")), {"t": env["tenant_id"]})
    current_tenant_id.set(None)
    return business_profile.published(rows, "eg")


async def test_details_already_saved_are_there_and_none_is_public():
    env = await _shop()
    await _keep(env, store_name="محل قديم", store_phone="0100 000 0000", store_address="بيت المالك", tax_number="987654321",
                logo_url="/uploads/x/logo.png")
    async with _client() as c:
        v = (await _pages(c, env))["values"]
    assert (v["settings.name"], v["settings.phone"], v["settings.address"], v["settings.tax_number"], v["settings.logo_url"]) == (
        "محل قديم", "0100 000 0000", "بيت المالك", "987-654-321", "/uploads/x/logo.png")
    assert {n for n in v if n.startswith("website.")} >= {f"website.{k}" for k in (*SWITCHES, *GREETINGS)}
    assert not any(v[f"website.{d}"] for d in SWITCHES)
    assert await _published(env) == {}


async def test_only_what_is_switched_on_reaches_the_site():
    env = await _shop()
    async with _client() as c:
        # Written and shown in one save: a switch finds what was typed with it.
        v = await _saved(c, env, **FULL, site={**GREETINGS, "phone": True, "whatsapp": True, "address": True})
        assert v["settings.email"] == "shop@example.com" and v["settings.map_url"] == "https://maps.app.goo.gl/AbC123"
        assert await _published(env) == {
            "phones": ["062 333 4444"], "address": {"ar": FULL["address"], "en": FULL["address_en"]},
            "whatsapp": {"digits": "201012345678", "number": "010 1234 5678", "greeting": {"ar": GREETINGS["greeting_ar"], "en": GREETINGS["greeting_en"]}}}
        await _saved(c, env, tax_number="123-456-789", site={d: True for d in SWITCHES - {"logo"}})
        full = await _published(env)
        assert set(full) == {"name", "phones", "whatsapp", "email", "address", "map", "facebook", "instagram", "review", "register", "tax_number"}
        assert full["name"] == {"ar": "كمبيوتر النور", "en": "Al Nour Computers"} and full["phones"] == ["062 333 4444", "19123"]
        assert full["tax_number"] == "123-456-789"
        await _saved(c, env, site={"phone": False})
        assert (await _published(env))["phones"] == ["19123"]


async def test_an_emptied_detail_is_off_and_filling_it_again_doesnt_publish_it():
    env = await _shop()
    async with _client() as c:
        await _saved(c, env, phone="0623334444", site={"phone": True})
        assert (await _published(env))["phones"] == ["0623334444"]
        assert (await _saved(c, env, phone=""))["website.phone"] is False
        await _saved(c, env, phone="01000000000")  # another number, private until shown
        assert await _published(env) == {}
        # The same when the general settings emptied it.
        await _saved(c, env, site={"phone": True})
        for value in ("", "01111111111"):
            assert (await c.put("/settings", json={"store_phone": value}, headers=env["h"]["manager"])).status_code == 200
        assert await _published(env) == {}
        # A detail that holds nothing can't be switched on ahead of time, nor while it is being emptied.
        for r in (await _put(c, env, site={"email": True}), await _put(c, env, phone="", site={"phone": True})):
            assert r.status_code == 422 and [*r.json()["problems"].values()] == [{"ar": "اكتبه الأول.", "en": "Write it first."}]
        assert (await _pages(c, env))["values"]["settings.phone"] == "01111111111"  # all or none


async def test_a_shop_without_the_website_has_no_switches():
    env = await _shop(website=False)
    async with _client() as c:
        got = await _pages(c, env)
        assert not [n for n in got["values"] if n.startswith("website.")]
        assert not any("beside" in s for s in got["sections"])
        await _saved(c, env, phone="0623334444")
        assert (await _put(c, env, site={"phone": True})).status_code == 403


async def test_the_same_details_are_what_documents_print():
    env = await _shop()
    async with _client() as c:
        await _saved(c, env, **{**FULL, "phone": "0623334444"})
        s = (await c.get("/settings", headers=env["h"]["manager"])).json()
        # The general settings can't write past the profile's checks.
        assert (await c.put("/settings", json={"business_profile": "{}"}, headers=env["h"]["manager"])).status_code == 422
    assert (s["store_name"], s["store_phone"], s["store_address"], s["company_name_en"]) == (
        "كمبيوتر النور", "0623334444", "شارع الجيش، السويس", "Al Nour Computers")


@pytest.mark.parametrize("kept, shown, after", [
    # (papers' own, Arabic, English) as they are kept; the two fields; and as they are kept once the Arabic is changed.
    (("محل النور", "", ""), ("محل النور", ""), ("الجديد", "الجديد", "")),
    (("Al Nour", "محل النور", ""), ("محل النور", "Al Nour"), ("الجديد", "الجديد", "Al Nour")),
    (("محل", "محل النور", "Al Nour"), ("محل النور", "Al Nour"), ("الجديد", "الجديد", "Al Nour")),
])
async def test_three_old_names_are_two_and_none_is_lost(kept, shown, after):
    from app.platform.settings.shop_name import shop_of

    env = await _shop()
    await _keep(env, store_name=kept[0], company_name_ar=kept[1], company_name_en=kept[2])

    async def printed() -> tuple[str, str]:
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            return (await shop_of(s, "ar"))["name"], (await shop_of(s, "en"))["name"]

    async with _client() as c:
        v = (await _pages(c, env))["values"]
        assert (v["settings.name"], v["settings.name_en"]) == shown
        assert await printed() == (shown[0], shown[1] or shown[0])  # what the fields say is what prints
        await _saved(c, env, name="الجديد")
        s = (await c.get("/settings", headers=env["h"]["manager"])).json()
        assert (s["store_name"], s["company_name_ar"], s["company_name_en"]) == after
        assert await printed() == ("الجديد", after[2] or "الجديد")
        # A shop has a name. One that never wrote it goes by its workspace's.
        assert "settings.name" in (await _put(c, env, name=" ")).json()["problems"]
        fresh = await _shop()
        assert (await _pages(c, fresh))["values"]["settings.name"] == (await _all(fresh, "SELECT name FROM tenants WHERE id = :t"))[0][0]


@pytest.mark.parametrize("field, value, ar, en", [
    ("phone", "اتصل بينا", "رقم التليفون", "phone number"),
    ("phone2", "12", "رقم التليفون", "phone number"),
    ("whatsapp", "0623334444", "موبايل", "mobile"),
    ("email", "shop@", "الإيميل", "email"),
    ("map_url", "https://evil.example/maps", "خرائط جوجل", "Google Maps"),
    ("facebook", "https://instagram.com/x", "فيسبوك", "Facebook"),
    ("instagram", "javascript:alert(1)", "إنستجرام", "Instagram"),
    ("review_url", "https://example.com/review", "جوجل", "Google"),
    ("address", "ا" * 301, "300", "300"),
])
async def test_a_wrong_detail_is_refused_by_name_and_nothing_is_saved(field, value, ar, en):
    env = await _shop()
    async with _client() as c:
        r = await _put(c, env, **{"name": "محل", field: value})
        assert r.status_code == 422 and set(r.json()["problems"]) == {f"settings.{field}"}, r.text
        assert ar in r.json()["problems"][f"settings.{field}"]["ar"] and en in r.json()["problems"][f"settings.{field}"]["en"]
        assert (await _pages(c, env))["values"]["settings.name"] != "محل"


def _image(kind="PNG", size=(300, 200)) -> str:
    out = io.BytesIO()
    Image.new("RGB", size, "#651E2C").save(out, kind)
    return f"data:image/{kind.lower()};base64,{base64.b64encode(out.getvalue()).decode()}"


async def test_the_logo_is_saved_with_the_page_and_the_site_shows_it_when_asked(monkeypatch, tmp_path):
    from app.framework import files

    monkeypatch.setattr(files, "backend", lambda: files._DB())
    env = await _shop()
    async with _client() as c:
        v = await _saved(c, env, logo_url=_image(), name="محل النور", site={"logo": True})
        url = v["settings.logo_url"]
        assert url.startswith("/uploads/") and v["website.logo"] is True and (await _published(env))["logo"] == url
        kept = dict(await _all(env, "SELECT key, value FROM store_settings WHERE tenant_id = :t AND key LIKE 'logo%'"))
        assert kept["logo_url"] == url and kept["logo_icon_192"] and kept["logo_icon_512"]
        # The log says where it is, not the picture itself.
        logged = await _all(env, "SELECT details FROM audit_log WHERE tenant_id = :t AND entity_type = 'settings'")
        assert logged and not any("base64" in row[0] for row in logged)
        # Not a picture, one of another kind, or an address: refused, and the one there stays.
        for wrong in ("data:image/png;base64," + base64.b64encode(b"nothing").decode(), _image("GIF"), "https://evil.example/x.png", "/uploads/y.png"):
            r = await _put(c, env, logo_url=wrong)
            assert r.status_code == 422 and set(r.json()["problems"]) == {"settings.logo_url"}, wrong[:40]
        assert (await _pages(c, env))["values"]["settings.logo_url"] == url
        gone = await _saved(c, env, logo_url="")
        assert gone["settings.logo_url"] == "" and gone["website.logo"] is False and await _published(env) == {}


async def test_a_site_in_the_systems_look_wears_the_logo_by_itself():
    env = await _shop()
    await _keep(env, logo_url="/uploads/x/logo.png")
    await _exec(env, "INSERT INTO site_settings (id, tenant_id, value) VALUES (:i, :t, CAST(:v AS jsonb))",
                i=uuid.uuid4(), v=json.dumps({"follow_workspace": True}))
    async with _client() as c:
        assert (await _pages(c, env))["values"]["website.logo"] is True
        r = await _put(c, env, site={"logo": False})
        assert r.status_code == 422 and "الاستوديو" in r.json()["problems"]["website.logo"]["ar"]


async def test_what_is_missing_is_named_and_an_answer_ends_it():
    env = await _shop()
    async with _client() as c:
        async def missing() -> list[str]:
            return next(k for k in (await _pages(c, env))["checks"] if k["page"] == "shop")["missing"]

        assert await missing() == ["settings.phone", "settings.address"]
        assert (await c.put("/settings/none", json={"page": "shop", "none": True}, headers=env["h"]["manager"])).status_code == 200
        assert await missing() == ["settings.phone"]
        await _saved(c, env, phone="0623334444")
        assert await missing() == []


async def test_only_who_runs_the_workspace_reads_and_writes_it():
    env, other = await _shop(), await _shop()
    async with _client() as c:
        for who in ("cashier", "storekeeper"):
            assert not [n for n in (await _pages(c, env, who))["values"] if n.startswith(("settings.", "website."))]
            assert (await _put(c, env, who, name="x")).status_code == 403
        await _saved(c, env, **FULL, site={d: True for d in SWITCHES - {"logo", "tax_number"}})
        assert (await _pages(c, other))["values"]["settings.phone"] == ""
    assert await _published(other) == {}


async def test_a_damaged_record_publishes_nothing():
    env = await _shop()
    await _keep(env, store_phone="0623334444")
    for value in ("not json", json.dumps([1]), json.dumps({"show": "yes"}), json.dumps({"show": {"phone": "yes"}})):
        await _keep(env, business_profile=value)
        assert await _published(env) == {}, value
