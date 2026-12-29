"""A product picture uploaded from the Inventory screens reaches the public product card.

The card reader (inventory/storefront/cards.py) shows an image only when the product's image_url
matches a product_image file record of the same workspace that belongs to that product, and only
after the owner's display consent turns images on. These tests drive the owner's real path (the
upload route the product screen calls) into the card reader and the card projection, and keep the
refusals: no consent, another workspace's file, a link that no upload recorded.
"""
import json
import os
import uuid
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.storefront import cards
from app.activities.general.modules.inventory.storefront import provider
from app.activities.general.modules.inventory.storefront import rows as shop_rows
from app.db.base import AsyncSessionLocal
from app.framework.files import WorkspaceFile
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.framework.storefront_values import checked_media_url
from app.models.registry import load_all_models
from app.platform.auth.models.user import User
from app.platform.auth.security import create_access_token, hash_password
from app.platform.permissions.access import assign_roles
from app.platform.permissions.roles import standard_permissions
from app.platform.settings.models import StoreSetting
from app.platform.site.storefront.card_projection import project_cards
from app.platform.tenancy.context import bind_tenant, current_tenant_id, install_tenancy_events
from app.platform.tenancy.models import Tenant
from main import app

load_all_models()
install_tenancy_events()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

# A 1x1 PNG: real bytes, so nothing in the path depends on a fake file.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _workspace() -> dict:
    """A workspace with an owner and one product entered by hand (no picture)."""
    t = uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=t, name=f"Pic {t.hex[:6]}", slug=f"pic-{t.hex[:8]}", status="active",
                     active_modules=["inventory", "website"]))
        await s.flush()
        owner = User(id=uuid.uuid4(), tenant_id=t, username=f"own_{t.hex[:8]}", full_name="owner", role="manager",
                     password_hash=hash_password("Pass123!"), is_manager=True,
                     permissions=standard_permissions("manager"), is_active=True)
        product = Product(id=uuid.uuid4(), tenant_id=t, name="ماوس لوجيتك", name_en="Logitech mouse",
                          code=f"P-{t.hex[:6]}", retail_price=Decimal("265"), is_active=True)
        s.add_all([owner, product])
        await s.flush()
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        rid = uuid.uuid4()
        await s.execute(text(
            "INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants) "
            "VALUES (:id, :t, :c, :c, :c, false, false, CAST(:g AS jsonb))"),
            {"id": rid, "t": t, "c": f"manager-{rid.hex[:8]}", "g": json.dumps(standard_permissions("manager"))})
        await assign_roles(s, owner, [rid])
        await s.commit()
    token = create_access_token({"sub": str(owner.id), "role": owner.role, "username": owner.username, "tid": str(t)})
    return {"tenant_id": t, "product": product.id, "h": {"Authorization": "Bearer " + token}}


async def _consent(env, *, show_image: bool) -> None:
    """What the Studio settings panel saves: the product in the site catalogue, and the v4 policy."""
    pid = str(env["product"])
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await s.execute(text("DELETE FROM store_settings WHERE tenant_id = :t AND key IN (:a, :b)"),
                        {"t": env["tenant_id"], "a": provider.SETTING_KEY, "b": cards.SETTING_KEY})
        s.add(StoreSetting(key=provider.SETTING_KEY, value=json.dumps(
            {"schema": provider.SCHEMA, "products": [pid], "categories": []})))
        s.add(StoreSetting(key=cards.SETTING_KEY, value=json.dumps(
            {"schema": cards.SCHEMA_V4, "products": [pid], "show_price": False, "show_image": show_image,
             "show_description": False, "currency": None})))
        await s.commit()


async def _public_cards(env, language="ar"):
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        ctx = SourceContext(env["tenant_id"], language, frozenset({"inventory"}), "public")
        return await cards.read_cards(s, ctx, 6), ctx


async def _upload(env, filename="mouse.png", content_type="image/png"):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post(f"/products/{env['product']}/image", headers=env["h"],
                         files={"file": (filename, PNG, content_type)})
        assert r.status_code == 200, r.text
        detail = (await c.get(f"/products/{env['product']}", headers=env["h"])).json()
    return r.json()["image_url"], detail


def _card_tree():
    return {"id": "n_root0", "type": "section", "settings": {}, "content": {}, "children": [
        {"id": "n_row00", "type": "columns", "settings": {}, "content": {}, "children": [
            {"id": "n_col00", "type": "column", "settings": {}, "content": {}, "children": [
                {"id": "n_image", "type": "image", "settings": {}, "content": {"ar": {"src": "/placeholder.png", "alt": "x"}}},
                {"id": "n_heading", "type": "heading", "settings": {}, "content": {"ar": {"text": "ثابت"}}},
                {"id": "n_price", "type": "text", "settings": {}, "content": {"ar": {"html": "<p>0</p>"}}},
            ]}]}]}


PLAN = {"template_id": "n_col00", "module": "inventory", "source": "website_cards", "limit": 3,
        "targets": {"name": "n_heading", "price": "n_price", "image": "n_image"}}


async def test_an_uploaded_picture_is_linked_to_the_product_and_shows_on_the_public_card():
    env = await _workspace()
    await _consent(env, show_image=True)
    rows, _ = await _public_cards(env)
    assert rows[0]["image"] is None  # entered by hand, no picture yet: nothing to show

    url, detail = await _upload(env)
    assert detail["image_url"] == url
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        record = (await s.execute(select(WorkspaceFile).where(WorkspaceFile.url == url))).scalar_one()
    assert (record.tenant_id, record.kind, record.owner_id, record.content_type) == (
        env["tenant_id"], "product_image", str(env["product"]), "image/png")

    rows, ctx = await _public_cards(env)
    assert rows[0]["image"] == {"schema": "mizan.media.experimental.v0", "src": url, "alt": "ماوس لوجيتك"}
    card = project_cards(_card_tree(), PLAN, rows, ctx)["children"][0]["children"][0]
    image = [n for n in card["children"] if n["type"] == "image"]
    assert len(image) == 1 and image[0]["content"]["ar"]["src"] == url


async def test_a_replaced_picture_still_passes_and_the_old_record_is_gone():
    env = await _workspace()
    await _consent(env, show_image=True)
    first, _ = await _upload(env)
    second, _ = await _upload(env, "other.webp", "image/webp")
    assert first != second
    rows, _ = await _public_cards(env)
    assert rows[0]["image"]["src"] == second
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        urls = (await s.execute(select(WorkspaceFile.url).where(WorkspaceFile.owner_id == str(env["product"])))).scalars().all()
    assert urls == [second]


@pytest.mark.parametrize("filename,content_type", [
    ("IMG_2041.JPG", "image/jpeg"),
    ("saved-from-the-web.jfif", "image/jpeg"),
    ("camera", "image/jpeg"),
    ("photo.png", "image/webp"),
])
async def test_the_stored_address_always_carries_an_image_extension_the_card_accepts(filename, content_type):
    # A phone or a browser names files as it likes. The card only serves product images whose address
    # ends in an image extension, so the stored address follows the file's type, not its name.
    env = await _workspace()
    await _consent(env, show_image=True)
    url, _ = await _upload(env, filename, content_type)
    assert checked_media_url(url, env["tenant_id"]) == url
    rows, _ = await _public_cards(env)
    assert rows[0]["image"]["src"] == url


async def test_without_image_consent_the_uploaded_picture_stays_off_the_site():
    env = await _workspace()
    await _consent(env, show_image=False)
    await _upload(env)
    rows, _ = await _public_cards(env)
    assert rows[0]["image"] is None


async def test_a_file_of_another_workspace_or_an_unrecorded_link_never_shows():
    env = await _workspace()
    other = await _workspace()
    await _consent(env, show_image=True)
    foreign, _ = await _upload(other)
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        product = await s.get(Product, env["product"])
        product.image_url = foreign
        await s.commit()
    with pytest.raises(SourceUnavailable):
        await _public_cards(env)

    unrecorded = f"/uploads/t/{env['tenant_id']}/product_image/{env['product']}-0123456789ab.png"
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        product = await s.get(Product, env["product"])
        product.image_url = unrecorded
        await s.commit()
    with pytest.raises(SourceUnavailable):
        await _public_cards(env)


async def test_removing_the_picture_takes_it_off_the_card():
    env = await _workspace()
    await _consent(env, show_image=True)
    await _upload(env)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.delete(f"/products/{env['product']}/image", headers=env["h"])).status_code == 204
    rows, _ = await _public_cards(env)
    assert rows[0]["image"] is None


async def test_a_categorys_own_photo_comes_before_its_products_and_only_while_the_site_shows_it():
    env = await _workspace()
    pid = str(env["product"])

    async def shown(published, url=""):
        """What the categories section reads, and whether a visitor may open `url`."""
        current_tenant_id.set(env["tenant_id"])
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            await s.execute(text("DELETE FROM store_settings WHERE tenant_id = :t AND key IN (:a, :b)"),
                            {"t": env["tenant_id"], "a": provider.SETTING_KEY, "b": cards.SETTING_KEY})
            s.add(StoreSetting(key=provider.SETTING_KEY, value=json.dumps(
                {"schema": provider.SCHEMA, "products": [pid], "categories": published})))
            s.add(StoreSetting(key=cards.SETTING_KEY, value=json.dumps(
                {"schema": cards.SCHEMA_V4, "products": [pid], "show_price": False, "show_image": True,
                 "show_description": False, "currency": None})))
            await s.flush()
            ctx = SourceContext(env["tenant_id"], "ar", frozenset({"inventory"}), "public")
            photos = await shop_rows.read_category_photos(s, ctx, 6)
            allowed = await shop_rows.category_photo_shown(s, ctx, f"category-{cid}", url)
            await s.rollback()
        return [r["image"] and r["image"]["src"] for r in photos], allowed

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=env["h"]) as c:
        cid = (await c.post("/categories", json={"name": "ماوسات"})).json()["id"]
        current_tenant_id.set(env["tenant_id"])
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            (await s.get(Product, env["product"])).category_id = uuid.UUID(cid)
            await s.commit()
        assert await shown([cid]) == ([None], False)
        products, _ = await _upload(env)
        assert await shown([cid]) == ([products], False)

        r = await c.post(f"/categories/{cid}/image", files={"file": ("cat.png", PNG, "image/png")})
        assert r.status_code == 200, r.text
        own = r.json()["image_url"]
        assert (await c.put(f"/categories/{cid}", json={"name": "فأرات"})).json()["image_url"] == own  # an edit keeps it
        assert await shown([cid], own) == ([own], True)
        assert await shown([], own) == ([], False)
        assert (await c.post(f"/categories/{cid}/image", files={"file": ("a.pdf", PNG, "application/pdf")})).status_code == 400

        assert (await c.delete(f"/categories/{cid}/image")).status_code == 204
        assert await shown([cid], own) == ([products], False)
        assert (await c.post(f"/categories/{uuid.uuid4()}/image", files={"file": ("cat.png", PNG, "image/png")})).status_code == 404
