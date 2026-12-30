"""The site document and the one «انشر» press (ADR-021 D7; PLAN M1-03): the site document drafted
and published like the pages, one per site; every changed document published in one transaction
with one revision each and one audit row, or nothing when anything is missing; revisions kept to
the retention cap. Needs the database (DATABASE_URL), like test_site_storage.py."""
import copy
import json
import os
import uuid

import main  # noqa: F401
import pytest

pytestmark_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
TITLES = {"ar": "الأسئلة", "en": "Questions"}


def fixture(type_id, sid):
    from app.platform.site.sections import registry

    t = registry().types[type_id]
    out = copy.deepcopy(t.fixtures[t.version])
    out["id"] = sid
    out.pop("languages", None)  # in every language of the site
    return out


def document(*sections, kind="page", template=None):
    return {"schema": 2, "kind": kind, "template": template, "sections": list(sections)}


@pytest.fixture
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()


@pytest.fixture
async def workspace(fresh_engine):
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.context import bind_tenant, unbind_tenant
    from app.platform.tenancy.models import Tenant

    tid = uuid.uuid4()
    async with AsyncSessionLocal() as db:
        db.add(Tenant(id=tid, name="متجر التجربة", sector="retail", scale="small"))
        await db.commit()
        await bind_tenant(db, tid)
        try:
            yield db
        finally:
            await db.rollback()
            await unbind_tenant(db)


async def audit_rows(db, action):
    from sqlalchemy import text

    return (await db.execute(text("SELECT details FROM audit_log WHERE entity_type = 'site_publish' AND action_type = :a"
                                  " AND tenant_id = current_setting('app.tenant_id')::uuid"), {"a": action})).all()


@pytestmark_db
async def test_the_site_document_is_drafted_and_published_like_a_page(workspace):
    from fastapi import HTTPException

    from app.platform.site import service

    db = workspace
    site = await service.create_page(db, slug=None, titles={}, kind="site")
    assert (site.kind, site.slug, site.template, site.titles) == ("site", None, None, {})
    doc, site_id = site.draft_tree, site.id  # the refused create below expires the session
    assert doc["identity"]["name"] == {"ar": "متجر التجربة"} and doc["search_engines"] is False
    assert doc["languages"] == {"list": ["ar", "en"], "default": "ar"}
    with pytest.raises(HTTPException) as exc:  # one per site
        await service.create_page(db, slug=None, titles={}, kind="site")
    assert exc.value.status_code == 409

    bad = copy.deepcopy(doc)
    bad["theme"]["id"] = "neon"
    bad["analytics"] = {"ga4": "UA-1"}
    with pytest.raises(HTTPException) as exc:
        await service.save_draft(db, site_id, tree=bad)
    assert exc.value.status_code == 422
    assert {p["path"] for p in exc.value.detail["problems"]} == {"theme.id", "analytics.ga4"}

    doc["theme"]["id"] = "tech"
    await service.save_draft(db, site_id, tree=doc)
    assert await service.site_languages(db) is None  # nothing live yet
    await service.publish(db, site_id, None)
    site = await service.get_page(db, site_id)
    assert site.published_tree["theme"]["id"] == "tech" and site.status == "published"
    assert await service.site_languages(db) == ("ar", "en")

    # History: every publish is a revision, every save keeps the state it replaced.
    doc["search_engines"] = True
    await service.save_draft(db, site_id, tree=doc)
    assert len(await service.list_draft_snapshots(db, site_id)) == 2
    first = (await service.list_revisions(db, site_id))[-1]
    await service.rollback(db, site_id, first.id)
    assert (await service.get_page(db, site_id)).draft_tree["search_engines"] is False

    with pytest.raises(HTTPException) as exc:
        await service.archive(db, site_id)
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException):
        await service.set_home_page(db, site_id)
    with pytest.raises(HTTPException):
        await service.create_page(db, slug="site", titles={}, kind="site")
    assert [p.id for p in await service.list_pages(db, "site")] == [site_id]
    assert site_id not in {p.id for p in await service.list_pages(db)}


@pytestmark_db
async def test_a_schema2_page_is_checked_in_the_sites_languages(workspace):
    from fastapi import HTTPException

    from app.platform.site import service

    db = workspace
    faq = fixture("faq", "s_langfaq0001")
    for item in faq["content"]["items"]:
        item["q"].pop("en")
    page = await service.create_page(db, slug="faq", titles={"ar": "الأسئلة"}, tree=document(faq))
    site = await service.create_page(db, slug=None, titles={}, kind="site")
    await service.publish(db, site.id, None)
    # The page's titles are Arabic only, but the site is Arabic and English.
    with pytest.raises(HTTPException) as exc:
        await service.publish(db, page.id, None)
    assert "sections.0.content.items.0.q.en" in {p["path"] for p in exc.value.detail["problems"]}
    arabic = copy.deepcopy(site.draft_tree)
    arabic["languages"] = {"list": ["ar"], "default": "ar"}
    await service.save_draft(db, site.id, tree=arabic)
    await service.publish(db, site.id, None)
    await service.publish(db, page.id, None)


@pytestmark_db
async def test_one_press_publishes_every_changed_document_or_nothing(workspace):
    from fastapi import HTTPException

    from app.platform.site import service

    db = workspace
    site = await service.create_page(db, slug=None, titles={}, kind="site")
    named = copy.deepcopy(site.draft_tree)
    faq = await service.create_page(db, slug="faq", titles=TITLES, tree=document(fixture("faq", "s_pressfaq001")))
    text_page = await service.create_page(db, slug="about", titles=TITLES,
                                          tree=document(fixture("rich-text", "s_pressrich01")))
    header = await service.create_page(db, slug=None, titles={"ar": "الهيدر"}, kind="group", template="header",
                                       tree=document(kind="group", template="header"))
    legacy = await service.create_page(db, slug="legacy", titles=TITLES)  # schema 1, no draft yet
    # A refused press rolls the session back and expires every object: keep plain ids.
    site_id, faq_id, legacy_id = site.id, faq.id, legacy.id
    ids = (site.id, faq.id, text_page.id, header.id)

    # The site gains French in its draft: the press checks every page in French too, and
    # refuses with every problem, naming its document. Nothing is published.
    french = copy.deepcopy(named)
    french["languages"]["list"].append("fr")
    await service.save_draft(db, site_id, tree=french)
    asked = await service.publish_check(db)
    assert {d["slug"] or d["kind"] for d in asked["documents"]} == {"site", "faq", "about", "group"}
    assert asked["problems"][0]["level"] == "must" and asked["search_engines"] is False
    assert [p["level"] == "can_wait" for p in asked["problems"]] == sorted(p["level"] == "can_wait" for p in asked["problems"])
    assert (await service.get_page(db, faq_id)).published_tree is None  # asking publishes nothing
    with pytest.raises(HTTPException) as exc:
        await service.publish_site(db, None, "Owner")
    assert exc.value.status_code == 422
    where = {(p["document"]["slug"], p["path"]) for p in exc.value.detail["problems"]}
    assert ("faq", "sections.0.content.items.0.q.fr") in where
    assert ("about", "sections.0.content.body.fr") in where
    for page_id in ids:
        assert (await service.get_page(db, page_id)).published_tree is None
    assert await audit_rows(db, "publish") == []

    await service.save_draft(db, site_id, tree=named)
    result = await service.publish_site(db, None, "Owner")
    assert result["result"] == "published"
    # What can wait is published and listed: the site has no English name yet.
    assert [(p["document"]["kind"], p["path"]) for p in result["can_wait"]] == [("site", "identity.name.en")]
    assert {(d["kind"], d["slug"] or d["template"]) for d in result["documents"]} == {
        ("site", None), ("page", "faq"), ("page", "about"), ("group", "header")}
    assert {d["revision"] for d in result["documents"]} == {1}
    for page_id in ids:
        page = await service.get_page(db, page_id)
        assert page.published_tree == page.draft_tree and page.status == "published"
    assert (await service.get_page(db, legacy_id)).published_tree is None
    rows = await audit_rows(db, "publish")
    details = rows[0][0] if isinstance(rows[0][0], dict) else json.loads(rows[0][0])
    assert len(rows) == 1 and len(details["documents"]) == 4

    # A second press has nothing to do; a change to one document publishes that one only.
    assert (await service.publish_site(db, None, "Owner"))["result"] == "nothing_to_publish"
    changed = document(fixture("faq", "s_pressfaq001"), fixture("faq", "s_pressfaq002"))
    await service.save_draft(db, faq_id, tree=changed)
    result = await service.publish_site(db, None, "Owner")
    assert [(d["slug"], d["revision"]) for d in result["documents"]] == [("faq", 2)]
    assert len(await audit_rows(db, "publish")) == 2


@pytestmark_db
async def test_revisions_are_kept_to_the_retention_cap(workspace):
    from app.platform.site import service

    db = workspace
    page = await service.create_page(db, slug="often", titles=TITLES, tree=document(fixture("faq", "s_oftenfaq001")))
    for n in range(service.MAX_REVISIONS + 3):
        tree = copy.deepcopy(page.draft_tree)
        tree["sections"][0]["content"]["items"][0]["q"]["ar"] = f"سؤال {n}"
        page = await service.save_draft(db, page.id, tree=tree)
        await service.publish(db, page.id, None)
    numbers = [r.number for r in await service.list_revisions(db, page.id)]
    assert len(numbers) == service.MAX_REVISIONS
    assert numbers[0] == service.MAX_REVISIONS + 3 and numbers[-1] == 4


@pytestmark_db
async def test_the_press_route(workspace):
    from types import SimpleNamespace

    import httpx
    from fastapi import FastAPI

    from app.db.base import get_db
    from app.dependencies import get_current_user
    from app.platform.site.router import router

    db = workspace
    app = FastAPI()
    perms = {"site.design"}

    async def user():
        return SimpleNamespace(id=None, full_name="Owner", effective_permissions=frozenset(perms))

    async def session():
        yield db

    app.dependency_overrides[get_current_user] = user
    app.dependency_overrides[get_db] = session
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        res = await client.post("/site/pages", json={"kind": "site"})
        assert res.status_code == 201, res.text
        assert (res.json()["kind"], res.json()["slug"]) == ("site", None)
        assert [p["kind"] for p in (await client.get("/site/pages", params={"kind": "site"})).json()["items"]] == ["site"]
        res = await client.post("/site/publish")
        assert res.status_code == 200 and res.json()["result"] == "published", res.text
        assert (await client.post("/site/publish")).json()["result"] == "nothing_to_publish"
        assert (await client.get("/site/publish")).json() == {"documents": [], "first_shown": [], "problems": [], "search_engines": False,
                                                                "left_out": []}
        perms.clear()
        assert (await client.get("/site/publish")).status_code == 403
        assert (await client.post("/site/publish")).status_code == 403
