"""Which pages of a site made of sections visitors may open (ADR-021 D7; PLAN M1-31): «انشر» shows every published page,
a page the owner hid stays hidden through it, and an address changes only while nobody has it. Needs the database."""
import uuid

import pytest
from sqlalchemy import text
from tests.test_site_document_storage import TITLES, document, fixture, fresh_engine, pytestmark_db, workspace  # noqa: F401


async def rows(db):
    return {r.page_path: (r.enabled, r.allow_connected_data, r.approved_sources) for r in await db.execute(text(
        "SELECT page_path, enabled, allow_connected_data, approved_sources FROM site_activation"
        " WHERE tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"))}


@pytest.fixture
async def shop(workspace, monkeypatch):  # noqa: F811
    from app.core.config import settings
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.context import bound_tenant_id

    monkeypatch.setattr(settings, "PUBLIC_SITE_HOST", "{slug}.example.test")
    async with AsyncSessionLocal() as other:
        await other.execute(text("UPDATE tenants SET slug = :s WHERE id = :t"), {"s": "p" + uuid.uuid4().hex[:12], "t": bound_tenant_id()})
        await other.commit()
    return workspace


@pytestmark_db
async def test_publishing_shows_every_page_but_the_ones_the_owner_hid(shop):
    from fastapi import HTTPException

    from app.platform.site import page_access, service

    db = shop
    await service.create_page(db, slug=None, titles={}, kind="site")
    reads = {**fixture("rich-text", "s_accessrich1"), "data": {"rows": {"source": "inventory.products", "mode": "query"}}}
    assert page_access.sources([document(reads), None, {"type": "section"}]) == ["inventory.products"]
    ids = {}
    for slug in ("first", "about", "secret"):
        ids[slug] = (await service.create_page(db, slug=slug, titles=TITLES, tree=document(fixture("faq", f"s_{slug}00000")))).id
    # Hidden before it was ever published, and still hidden after.
    assert await page_access.set_hidden(db, ids["secret"], True) is True
    assert (await service.publish_site(db, None, "Owner"))["result"] == "published"
    assert await rows(db) == {"first": (True, True, []), "about": (True, True, []), "secret": (False, True, [])}
    assert await page_access.shown(db) == {"first": True, "about": True, "secret": False}

    assert await page_access.set_hidden(db, ids["secret"], False) is False
    assert await page_access.set_hidden(db, ids["about"], True) is True
    await service.save_draft(db, ids["about"], tree=document(fixture("faq", "s_about00000"), fixture("faq", "s_about00001")))
    await service.publish_site(db, None, "Owner")
    assert await page_access.shown(db) == {"first": True, "about": False, "secret": True}

    await service.set_home_page(db, ids["first"])
    with pytest.raises(HTTPException) as refused:
        await page_access.set_hidden(db, ids["first"], True)
    assert refused.value.status_code == 409
    await db.rollback()
    assert (await page_access.shown(db))["first"] is True


@pytestmark_db
async def test_the_owner_is_told_which_pages_go_public_and_a_hidden_unfinished_one_stops_nothing(shop):
    from fastapi import HTTPException

    from app.platform.site import page_access, service

    async def first():
        return [d["slug"] for d in (await service.publish_check(db))["first_shown"]]

    db = shop
    await service.create_page(db, slug=None, titles={}, kind="site")
    ids = {slug: (await service.create_page(db, slug=slug, titles=TITLES, tree=document(*sections))).id
           for slug, sections in (("home", [fixture("faq", "s_home00000")]), ("offers", []))}
    unfinished = fixture("faq", "s_drafty00000")
    unfinished["content"]["items"] = [{**i, "q": {}} for i in unfinished["content"]["items"]]
    draft = (await service.create_page(db, slug="drafty", titles=TITLES, tree=document(unfinished))).id
    assert await first() == ["home", "offers", "drafty"]
    with pytest.raises(HTTPException) as refused:
        await service.publish_site(db, None, "Owner")
    assert refused.value.status_code == 422

    await page_access.set_hidden(db, draft, True)
    asked = await service.publish_check(db)
    assert [(d["slug"], d["empty"]) for d in asked["first_shown"]] == [("home", False), ("offers", True)]
    assert {p["level"] for p in asked["problems"] if p["document"]["slug"] == "drafty"} == {"can_wait"}
    # A page the list didn't name: nothing goes out.
    with pytest.raises(HTTPException) as refused:
        await service.publish_site(db, None, "Owner", expected={ids["home"]})
    assert refused.value.status_code == 409
    assert (await service.get_page(db, ids["home"])).published_tree is None
    assert (await service.publish_site(db, None, "Owner", expected=set(ids.values())))["result"] == "published"
    assert (await service.get_page(db, draft)).published_tree is None
    assert await page_access.shown(db) == {"home": True, "offers": True, "drafty": False}

    await service.save_draft(db, ids["offers"], tree=document(fixture("faq", "s_offers00000"), fixture("faq", "s_offers00001")))
    assert await first() == []  # people open it already
    await page_access.set_hidden(db, draft, False)
    assert await first() == ["drafty"]


@pytestmark_db
async def test_an_address_changes_only_before_the_page_is_published(shop):
    from fastapi import HTTPException

    from app.platform.site import page_access, service

    db = shop
    await service.create_page(db, slug=None, titles={}, kind="site")
    page_id = (await service.create_page(db, slug="page-2", titles=TITLES, tree=document(fixture("faq", "s_address0000")))).id
    await service.create_page(db, slug="taken", titles=TITLES, tree=document(fixture("faq", "s_address0001")))
    await page_access.set_hidden(db, page_id, True)
    assert await page_access.set_address(db, page_id, "offers") == "offers"
    assert await page_access.shown(db) == {"offers": False}
    for address, status in (("taken", 409), ("en", 422), ("With Space", 422)):
        with pytest.raises(HTTPException) as refused:
            await page_access.set_address(db, page_id, address)
        assert refused.value.status_code == status, address
        await db.rollback()
    await service.publish_site(db, None, "Owner")
    with pytest.raises(HTTPException) as refused:
        await page_access.set_address(db, page_id, "later")
    assert refused.value.status_code == 409


@pytestmark_db
async def test_the_list_says_what_each_page_is(shop):
    from types import SimpleNamespace

    import httpx
    from fastapi import FastAPI

    from app.db.base import get_db
    from app.dependencies import get_current_user
    from app.platform.site import service
    from app.platform.site.router import router

    db = shop
    app = FastAPI()
    perms = {"site.design"}

    async def user():
        return SimpleNamespace(id=None, full_name="Owner", effective_permissions=frozenset(perms))

    async def session():
        yield db

    app.dependency_overrides[get_current_user] = user
    app.dependency_overrides[get_db] = session
    app.include_router(router)
    page_id = (await service.create_page(db, slug="cart", titles=TITLES, tree=document(fixture("faq", "s_listed00000")))).id
    older = (await service.create_page(db, slug="older", titles=TITLES)).id
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        assert (await client.put(f"/site/pages/{page_id}/hidden", json={"hidden": True})).json() == {"hidden": True}
        items = {p["slug"]: (p["place"], p["hidden"]) for p in (await client.get("/site/pages")).json()["items"]}
        assert items == {"cart": ("cart", True), "older": ("page", False)}
        assert (await client.put(f"/site/pages/{older}/hidden", json={"hidden": True})).status_code == 409
        assert (await client.put(f"/site/pages/{page_id}/address", json={"slug": "basket"})).json() == {"slug": "basket"}
        perms.clear()
        assert (await client.put(f"/site/pages/{page_id}/hidden", json={"hidden": False})).status_code == 403
        assert (await client.put(f"/site/pages/{page_id}/address", json={"slug": "x"})).status_code == 403
