"""Guides: a draft needs nothing, publishing needs what the website's main language and shop call for, what a guide
leads to is read as it is today, and nobody sees another shop's. Runs on a real, migrated Postgres (DATABASE_URL)."""
import json
import os
import uuid

import pytest
from sqlalchemy import delete, text, update

import main  # noqa: F401  (every model and route)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
TEXT = "<p>لو صوت المروحة عالي، نضّف الفتحات.</p><h3>جرّب ده الأول</h3><ol><li>اقفله</li></ol>"
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201ff89993d1d0000000049454e44ae426082")


@pytest.fixture(autouse=True)
async def cleanup_db_connections(monkeypatch, tmp_path):
    from app.core.config import settings
    from app.db.base import engine
    from app.platform.tenancy.context import current_tenant_id

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    await engine.dispose()
    current_tenant_id.set(None)
    yield
    current_tenant_id.set(None)
    await engine.dispose()


@pytest.fixture
async def shops():
    """Make a workspace with one user per permission list, dropped afterwards. It has one product and one service,
    both on its website, and a product that isn't."""
    from app.activities.general.modules.helpdesk.models import HelpdeskOffering
    from app.activities.general.modules.helpdesk.storefront import provider as services
    from app.activities.general.modules.inventory.models.product import Product
    from app.activities.general.modules.inventory.storefront import cards
    from app.activities.general.modules.inventory.storefront import provider as catalogue
    from app.db.base import AsyncSessionLocal
    from app.platform.auth.models.user import User
    from app.platform.auth.security import create_access_token, hash_password
    from app.platform.permissions.access import set_access
    from app.platform.settings.models import StoreSetting
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    from app.platform.tenancy.models import Tenant

    made = []

    async def make(modules=("core", "website", "inventory", "helpdesk", "guides"), sells=True, **people):
        t = uuid.uuid4()
        made.append(t)
        shop = {"id": t, "headers": {}}
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as s:
            s.add(Tenant(id=t, name="Guides", slug=f"gui-{t.hex[:8]}", status="active", active_modules=list(modules)))
            await s.flush()
            await bind_tenant(s, t)
            for name, perms in (people or {"owner": ["guides:manage"]}).items():
                u = User(id=uuid.uuid4(), tenant_id=t, username=f"{name}_{t.hex[:8]}", full_name=name, role="cashier",
                         password_hash=hash_password("Pass12345!"), permissions=perms, is_active=True)
                s.add(u)
                await s.flush()
                await set_access(s, u, "cashier", perms)
                shop["headers"][name] = {"Authorization": "Bearer " + create_access_token({"sub": str(u.id), "tenant_id": str(t)})}
            if sells:
                shown, hidden = (Product(id=uuid.uuid4(), tenant_id=t, name=n, retail_price=8640, is_active=True)
                                 for n in ("هارد SSD خارجي", "رامة DDR4"))
                service = HelpdeskOffering(id=uuid.uuid4(), tenant_id=t, name="تنظيف داخلي", name_en="Inside cleaning", starting_amount=350, currency="EGP")
                s.add_all([shown, hidden, service])
                await s.flush()
                shop |= {"product": str(shown.id), "hidden": str(hidden.id), "service": str(service.id)}
                for key, value in ((catalogue.SETTING_KEY, {"schema": catalogue.SCHEMA, "products": [str(shown.id)], "categories": []}),
                                   (cards.SETTING_KEY, {"schema": cards.SCHEMA_V5, "products": [str(shown.id)], "show_price": True, "show_image": True,
                                                       "show_description": False, "currency": "EGP"}),
                                   (services.SETTING_KEY, {"schema": services.SCHEMA_V1, "offerings": [str(service.id)], "show_description": False, "show_starting_price": True})):
                    s.add(StoreSetting(tenant_id=t, key=key, value=json.dumps(value)))
            await s.commit()
        current_tenant_id.set(None)
        return shop

    yield make
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await s.execute(delete(Tenant).where(Tenant.id.in_(made)))
        await s.commit()


def _client():
    from httpx import ASGITransport, AsyncClient

    return AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test")


async def _put(c, path: str, body: dict, headers: dict):
    """Save over what is there now."""
    return await c.put(path, json={**body, "version": (await c.get(path, headers=headers)).json()["version"]}, headers=headers)


async def _delete(c, path: str, headers: dict):
    return await c.delete(path, params={"version": (await c.get(path, headers=headers)).json()["version"]}, headers=headers)


def _guide(**more) -> dict:
    return {"title": "اللابتوب بيسخن ليه؟", "body": TEXT, **more}


async def test_a_draft_needs_nothing_and_publishing_says_what_is_missing(shops):
    shop = await shops()
    h, service = shop["headers"]["owner"], {"source": "helpdesk.services", "id": shop["service"]}
    async with _client() as c:
        draft = await c.post("/guides", json={}, headers=h)
        assert draft.status_code == 201, draft.text
        path = f"/guides/{draft.json()['id']}"
        assert draft.json()["published"] is False and draft.json()["address"] is None

        refused = await _put(c, path, {"published": True, "title": "  ", "body": "<p> </p>"}, h)
        assert refused.status_code == 422 and refused.json()["detail"]["missing"] == ["title", "body", "record"]
        assert (await c.get(path, headers=h)).json()["published"] is False

        done = await _put(c, path, _guide(record=service, published=True), h)
        assert done.status_code == 200, done.text
        assert done.json()["published"] and done.json()["photo_url"] is None  # the photo is optional
        assert done.json()["record"] == {"source": "helpdesk.services", "id": shop["service"], "kind": "service", "name": "تنظيف داخلي",
                                         "name_en": "Inside cleaning", "price": "من 350 ج.م", "price_en": "From 350 EGP", "photo": None, "on_site": True}
        # Taken off, it is a draft again; on the website it can't be deleted.
        assert (await _delete(c, path, h)).status_code == 409
        off = (await _put(c, path, _guide(record=service), h)).json()
        assert (off["published"], off["title"]) == (False, "اللابتوب بيسخن ليه؟")
        assert (await _delete(c, path, h)).status_code == 204
        assert (await c.get(path, headers=h)).status_code == 404


async def test_a_save_never_covers_someone_elses_silently(shops):
    shop = await shops(owner=["guides:manage"], mona=["guides:manage"])
    owner, mona = shop["headers"]["owner"], shop["headers"]["mona"]
    async with _client() as c:
        opened = (await c.post("/guides", json={"title": "أول نسخة"}, headers=owner)).json()
        path = f"/guides/{opened['id']}"
        assert (await c.put(path, json={"title": "كلام منى", "version": opened["version"]}, headers=mona)).status_code == 200

        late = await c.put(path, json={"title": "كلام المالك", "version": opened["version"]}, headers=owner)
        said = late.json()["detail"]
        assert late.status_code == 409 and said["changed_by"] == "mona" and said["changed_at"] and said["version"] == opened["version"] + 1
        assert (await c.put(path, json={"title": "من غير رقم"}, headers=owner)).status_code == 409
        assert (await c.delete(path, params={"version": opened["version"]}, headers=owner)).status_code == 409
        assert (await c.get(path, headers=owner)).json()["title"] == "كلام منى"
        # «احفظ بتاعتي»: the same text, with the version the refusal named.
        kept = await c.put(path, json={"title": "كلام المالك", "version": said["version"]}, headers=owner)
        assert (kept.status_code, kept.json()["title"]) == (200, "كلام المالك")


async def test_the_address_is_made_once_and_two_guides_never_share_one(shops):
    from app.db.base import AsyncSessionLocal

    shop = await shops()
    h, record = shop["headers"]["owner"], {"source": "inventory.products", "id": shop["product"]}

    async def slug(guide_id):
        async with AsyncSessionLocal() as s:
            await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            return await s.scalar(text("SELECT slug FROM guides WHERE id = :i"), {"i": guide_id})

    async with _client() as c:
        first = (await c.post("/guides", json=_guide(record=record, published=True), headers=h)).json()["id"]
        second = (await c.post("/guides", json=_guide(record=record, published=True), headers=h)).json()["id"]
        assert (await slug(first), await slug(second)) == ("اللابتوب-بيسخن-ليه", "اللابتوب-بيسخن-ليه-2")
        renamed = await _put(c, f"/guides/{first}", _guide(title="عنوان جديد", record=record, published=True), h)
        assert renamed.json()["title"] == "عنوان جديد" and await slug(first) == "اللابتوب-بيسخن-ليه"


async def test_what_it_leads_to_is_read_as_it_is_today(shops):
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.context import bind_tenant

    shop = await shops()
    h, record = shop["headers"]["owner"], {"source": "inventory.products", "id": shop["product"]}
    async with _client() as c:
        found = (await c.get("/guides/records", params={"source": "inventory.products"}, headers=h)).json()["items"]
        assert [(r["name"], r["price"], r["price_en"]) for r in found] == [("هارد SSD خارجي", "8,640 ج.م", "8,640 EGP")]
        assert (await c.get("/guides/records", params={"source": "inventory.products", "q": "رامة"}, headers=h)).json()["items"] == []
        hidden = {**record, "id": shop["hidden"]}
        assert (await c.post("/guides", json=_guide(record=hidden), headers=h)).status_code == 422

        path = f"/guides/{(await c.post('/guides', json=_guide(record=record, published=True), headers=h)).json()['id']}"
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, shop["id"])
            await s.execute(text("UPDATE products SET retail_price = 9000 WHERE id = :p"), {"p": shop["product"]})
            await s.commit()
        assert (await c.get(path, headers=h)).json()["record"]["price"] == "9,000 ج.م"
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, shop["id"])
            await s.execute(text("UPDATE products SET is_active = false WHERE id = :p"), {"p": shop["product"]})
            await s.commit()
        # It left the website: the guide stays, says so, and still saves.
        left = (await c.get(path, headers=h)).json()
        assert left["published"] and left["record"]["on_site"] is False and left["record"]["name"] == "هارد SSD خارجي"
        assert (await _put(c, path, _guide(title="تاني", record=record, published=True), h)).status_code == 200


async def test_what_it_led_to_is_kept_after_the_shop_deletes_it_or_turns_its_module_off(shops):
    from app.activities.general.modules.helpdesk.models import HelpdeskOffering
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.context import bind_tenant
    from app.platform.tenancy.models import Tenant

    shop = await shops()
    h, record = shop["headers"]["owner"], {"source": "helpdesk.services", "id": shop["service"]}

    async def change(what):
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, shop["id"])
            await s.execute(what)
            await s.commit()

    async with _client() as c:
        for bad in ("كلام", "' OR 1=1", str(uuid.uuid4())):
            assert (await c.post("/guides", json=_guide(record={**record, "id": bad}), headers=h)).status_code == 422
        path = f"/guides/{(await c.post('/guides', json=_guide(record=record, published=True), headers=h)).json()['id']}"
        gone = {**record, "kind": "service", "name": "", "name_en": "", "price": None, "price_en": None, "photo": None, "on_site": False}
        for what in (update(Tenant).where(Tenant.id == shop["id"]).values(active_modules=["core", "website", "inventory", "guides"]),
                     delete(HelpdeskOffering).where(HelpdeskOffering.id == uuid.UUID(shop["service"]))):
            await change(what)
            kept = await _put(c, path, _guide(title="لسه بيتعدّل", record=record, published=True), h)
            assert kept.status_code == 200 and kept.json()["published"] and kept.json()["record"] == gone


async def test_a_shop_with_nothing_to_lead_to_publishes_with_a_title_and_a_text(shops):
    shop = await shops(modules=("core", "website", "guides"), sells=False)
    h = shop["headers"]["owner"]
    async with _client() as c:
        assert (await c.post("/guides", json=_guide(published=True), headers=h)).status_code == 201
        assert (await c.get("/guides/site", headers=h)).json() == {"languages": ["ar"], "sources": []}
        assert (await c.get("/guides", headers=h)).json()["counts"] == {"all": 1, "published": 1, "drafts": 0}


async def test_the_list_filters_searches_and_puts_the_newest_change_first(shops):
    shop = await shops()
    h, record = shop["headers"]["owner"], {"source": "helpdesk.services", "id": shop["service"]}
    async with _client() as c:
        old = (await c.post("/guides", json=_guide(record=record, published=True), headers=h)).json()["id"]
        new = (await c.post("/guides", json={"title": "وقع مية على اللابتوب"}, headers=h)).json()["id"]

        async def ids(**params):
            return [g["id"] for g in (await c.get("/guides", params=params, headers=h)).json()["items"]]

        assert await ids() == [new, old]
        assert (await ids(show="published"), await ids(show="drafts")) == ([old], [new])
        assert await ids(q="مية اللابتوب") == [new]
        await _put(c, f"/guides/{old}", _guide(record=record, published=True), h)
        assert await ids() == [old, new]


async def test_the_text_is_cut_down_to_what_the_website_draws(shops):
    shop = await shops()
    async with _client() as c:
        made = await c.post("/guides", json={"body": TEXT + '<script>x()</script><p onclick="x()">تمام</p>'}, headers=shop["headers"]["owner"])
        assert "script" not in made.json()["body"] and "onclick" not in made.json()["body"] and "<h3>" in made.json()["body"]
        assert (await c.post("/guides", json={"body": "ا" * 20_001}, headers=shop["headers"]["owner"])).status_code == 422


async def test_a_photo_waits_for_its_guide_and_goes_with_it(shops):
    from app.db.base import AsyncSessionLocal

    a, b = await shops(), await shops()
    h = a["headers"]["owner"]

    async def kept():
        async with AsyncSessionLocal() as s:
            await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            return (await s.execute(text("SELECT url FROM workspace_files WHERE tenant_id = :t AND kind = 'record_photo'"), {"t": a["id"]})).scalars().all()

    async with _client() as c:
        async def photo(name="x.png"):
            sent = await c.post("/guides/photos", files={"file": (name, PNG, "image/png")}, headers=h)
            assert sent.status_code == 201, sent.text
            return sent.json()["url"]

        one, two = await photo(), await photo()
        made = (await c.post("/guides", json={"photo_url": one}, headers=h)).json()
        assert made["photo_url"] == one
        # Another shop can't take it, nor an address nobody uploaded.
        assert (await c.post("/guides", json={"photo_url": two}, headers=b["headers"]["owner"])).status_code == 422
        assert (await c.post("/guides", json={"photo_url": "https://example.com/x.png"}, headers=h)).status_code == 422
        await _put(c, f"/guides/{made['id']}", {"photo_url": two}, h)
        assert await kept() == [two]
        await _delete(c, f"/guides/{made['id']}", h)
        assert await kept() == []
        assert (await c.post("/guides/photos", files={"file": ("x.svg", b"<svg/>", "image/svg+xml")}, headers=h)).status_code == 422


async def test_only_who_may_write_and_only_in_their_own_shop(shops):
    a = await shops(owner=["guides:manage"], seller=["sales", "site.design"])
    b, off = await shops(), await shops(modules=("core", "website"), owner=["guides:manage"])
    async with _client() as c:
        guide = (await c.post("/guides", json=_guide(), headers=a["headers"]["owner"])).json()["id"]
        assert (await c.get("/guides", headers=b["headers"]["owner"])).json()["items"] == []
        for method, path, body in (("GET", "/guides", None), ("GET", f"/guides/{guide}", None), ("PUT", f"/guides/{guide}", {}),
                                   ("DELETE", f"/guides/{guide}?version=1", None)):
            if path != "/guides":
                assert (await c.request(method, path, json=body, headers=b["headers"]["owner"])).status_code == 404, (method, path)
            for who in (a["headers"]["seller"], off["headers"]["owner"]):
                assert (await c.request(method, path, json=body, headers=who)).status_code == 403, (method, path)
