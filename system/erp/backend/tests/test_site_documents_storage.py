"""Schema-2 documents through the page storage (ADR-021 D2, D6; PLAN M1-02): pages, templates and
groups saved, checked and published by the same draft, publish and revision machinery as schema-1
pages. Needs the database (DATABASE_URL), like test_site_storage.py."""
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
        db.add(Tenant(id=tid, name=f"docs-{tid.hex[:8]}", sector="retail", scale="small"))
        await db.commit()
        await bind_tenant(db, tid)
        try:
            yield db
        finally:
            await db.rollback()
            await unbind_tenant(db)


def problem_paths(exc) -> list[str]:
    return [p["path"] for p in exc.value.detail["problems"]]


@pytestmark_db
async def test_a_schema2_page_saves_clean_and_publishes_with_a_revision(workspace):
    from app.platform.site import service

    db = workspace
    faq = fixture("faq", "s_faqstore001")
    faq["content"]["lead"]["ar"] = '<p onclick="x()">اسأل<script>alert(1)</script></p>'
    page = await service.create_page(db, slug="questions", titles=TITLES, tree=document(faq))
    assert page.kind == "page" and page.template is None
    assert page.draft_tree["sections"][0]["content"]["lead"]["ar"] == "<p>اسأل</p>"

    await service.publish(db, page.id, None)
    page = await service.get_page(db, page.id)
    assert page.status == "published" and page.published_tree == page.draft_tree
    assert [r.number for r in await service.list_revisions(db, page.id)] == [1]

    # A draft that loses its English questions saves, but cannot publish on an Arabic and
    # English page; the problems name the fields.
    broken = copy.deepcopy(page.draft_tree)
    for item in broken["sections"][0]["content"]["items"]:
        item["q"].pop("en")
    await service.save_draft(db, page.id, tree=broken)
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        await service.publish(db, page.id, None)
    assert exc.value.status_code == 422
    assert "sections.0.content.items.0.q.en" in problem_paths(exc)
    assert {p["level"] for p in exc.value.detail["problems"]} == {"must"}
    assert (await service.get_page(db, page.id)).published_tree["sections"][0]["content"]["items"][0]["q"]["en"]

    # An Arabic-only page publishes the same draft.
    await service.save_draft(db, page.id, tree=broken, titles={"ar": "الأسئلة"})
    await service.publish(db, page.id, None)
    assert [r.number for r in await service.list_revisions(db, page.id)] == [2, 1]


@pytestmark_db
async def test_a_wrong_shape_is_refused_at_save_with_its_paths(workspace):
    from fastapi import HTTPException

    from app.platform.site import service

    db = workspace
    page = await service.create_page(db, slug="text", titles=TITLES, tree=document(fixture("rich-text", "s_richstore01")))
    bad = copy.deepcopy(page.draft_tree)
    bad["sections"][0]["settings"]["surface"] = "#ff0000"
    bad["sections"][0]["variant"] = "grid"
    with pytest.raises(HTTPException) as exc:
        await service.save_draft(db, page.id, tree=bad)
    assert exc.value.status_code == 422
    assert set(problem_paths(exc)) == {"sections.0.settings.surface", "sections.0.variant"}
    assert (await service.get_page(db, page.id)).draft_tree["sections"][0]["variant"] == "prose"


@pytestmark_db
async def test_section_ids_are_unique_across_the_site(workspace):
    from fastapi import HTTPException

    from app.platform.site import service

    db = workspace
    first = await service.create_page(db, slug="one", titles=TITLES, tree=document(fixture("faq", "s_shared00001")))
    await service.publish(db, first.id, None)
    await service.save_draft(db, first.id, tree=document())  # the id stays in the published tree
    second = await service.create_page(db, slug="two", titles=TITLES)
    with pytest.raises(HTTPException) as exc:
        await service.save_draft(db, second.id, tree=document(fixture("faq", "s_shared00001")))
    assert problem_paths(exc) == ["sections.0.id"]
    await service.save_draft(db, second.id, tree=document(fixture("faq", "s_shared00002")))
    # Saving a page again with its own ids is never a clash.
    await service.save_draft(db, second.id, tree=document(fixture("faq", "s_shared00002")))


@pytestmark_db
async def test_templates_and_groups(workspace):
    from fastapi import HTTPException

    from app.platform.site import service

    db = workspace
    header = await service.create_page(db, slug=None, titles={"ar": "الهيدر"}, kind="group", template="header")
    assert header.slug is None and header.kind == "group"
    header_id = header.id  # the refused create below rolls the session back and expires it
    with pytest.raises(HTTPException) as exc:  # one header per site
        await service.create_page(db, slug=None, titles={"ar": "هيدر تاني"}, kind="group", template="header")
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException) as exc:  # a group accepts only its own section types
        await service.save_draft(db, header_id, tree=document(fixture("faq", "s_groupfaq001"), kind="group", template="header"))
    assert problem_paths(exc) == ["sections.0.type"]
    with pytest.raises(HTTPException):  # a group's draft is always schema 2
        await service.save_draft(db, header_id, tree={"id": "n_root", "type": "section", "children": []})
    with pytest.raises(HTTPException) as exc:  # a group has no address
        await service.create_page(db, slug="footer", titles={"ar": "الفوتر"}, kind="group", template="footer")
    with pytest.raises(HTTPException) as exc:  # no core type registered for the product page yet
        await service.create_page(db, slug=None, titles={"ar": "المنتج"}, kind="template", template="product",
                                  tree=document(kind="template", template="product"))
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException):
        await service.create_page(db, slug=None, titles={"ar": "x"}, kind="template", template="home")

    await service.save_draft(db, header_id, tree=document(kind="group", template="header"))
    await service.publish(db, header_id, None)
    with pytest.raises(HTTPException) as exc:  # only a page can be the home
        await service.set_home_page(db, header_id)
    assert exc.value.status_code == 409
    assert [p.template for p in await service.list_pages(db, "group")] == ["header"]
    assert header_id not in {p.id for p in await service.list_pages(db)}


@pytestmark_db
async def test_a_schema2_page_is_made_public_without_business_data(workspace, monkeypatch):
    """The page assembler serves sections (PLAN M1-04): a page built from them can be made
    public. A page that reads ERP records cannot in synthetic scope, and connected data for
    sections waits for the site-level approvals (PLAN M1-31)."""
    from fastapi import HTTPException
    from sqlalchemy import text

    from app.core.config import settings
    from app.platform.site import service

    monkeypatch.setattr(settings, "PUBLIC_SITE_HOST", "sites-docs.example")
    db = workspace
    slug = f"faq-{uuid.uuid4().hex[:8]}"
    page = await service.create_page(db, slug=slug, titles=TITLES, tree=document(fixture("faq", "s_publicfaq01")))
    page_id = page.id
    await service.publish(db, page_id, None)
    out = await service.set_public_access(db, page_id, enabled=True, commit=False)
    assert out["enabled"] and out["url"].endswith(f"/{slug}")
    with pytest.raises(HTTPException) as exc:
        await service.set_connected_data_access(db, page_id, enabled=True, commit=False,
                                                audience_version=service.AUDIENCE_POLICY_CONNECTED)
    assert exc.value.status_code == 409

    bound = document(dict(fixture("faq", "s_publicfaq01"), data={"items": {"source": "inventory.products", "mode": "query"}}))
    await db.execute(text("UPDATE site_pages SET published_tree = CAST(:t AS jsonb) WHERE id = :id"),
                     {"t": json.dumps(bound), "id": page_id})
    db.expire_all()
    with pytest.raises(HTTPException) as exc:
        await service.set_public_access(db, page_id, enabled=True, commit=False)
    assert exc.value.status_code == 409 and "business data" in exc.value.detail

    footer = await service.create_page(db, slug=None, titles={"ar": "الفوتر"}, kind="group", template="footer")
    footer_id = footer.id
    await service.save_draft(db, footer_id, tree=document(kind="group", template="footer"))
    await service.publish(db, footer_id, None)
    with pytest.raises(HTTPException) as exc:
        await service.set_public_access(db, footer_id, enabled=True, commit=False)
    assert exc.value.status_code == 409


@pytestmark_db
async def test_schema1_pages_are_unchanged(workspace):
    from app.platform.site import service

    def tree():
        heading = {"id": "n_hd01", "type": "heading", "settings": {"desktop": {"level": 1}},
                   "content": {"ar": {"text": "مرحبا"}, "en": {"text": "Hello"}}}
        column = {"id": "n_cl01", "type": "column", "settings": {}, "content": {}, "children": [heading]}
        row = {"id": "n_rw01", "type": "columns", "settings": {}, "content": {}, "children": [column]}
        return {"id": "n_root", "type": "section", "settings": {}, "content": {}, "children": [row]}

    db = workspace
    page = await service.create_page(db, slug="legacy", titles=TITLES, tree=tree())
    await service.publish(db, page.id, None)
    page = await service.get_page(db, page.id)
    assert page.kind == "page" and page.published_tree["type"] == "section"
    assert page.published_tree == tree()


@pytestmark_db
async def test_the_page_routes_accept_the_three_kinds(workspace):
    from types import SimpleNamespace

    import httpx
    from fastapi import FastAPI

    from app.db.base import get_db
    from app.dependencies import get_current_user
    from app.platform.site.router import pages_router

    db = workspace
    app = FastAPI()

    async def user():
        return SimpleNamespace(id=uuid.uuid4(), effective_permissions=frozenset({"site.design"}))

    async def session():
        yield db

    app.dependency_overrides[get_current_user] = user
    app.dependency_overrides[get_db] = session
    app.include_router(pages_router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        res = await client.post("/site/pages", json={"kind": "group", "template": "footer", "titles": {"ar": "الفوتر"}})
        assert res.status_code == 201, res.text
        footer = res.json()
        assert (footer["kind"], footer["template"], footer["slug"]) == ("group", "footer", None)
        listed = (await client.get("/site/pages", params={"kind": "group"})).json()["items"]
        assert [p["template"] for p in listed] == ["footer"]
        assert (await client.get("/site/pages")).json()["items"] == []
        res = await client.put(f"/site/pages/{footer['id']}/draft",
                               json={"tree": document(fixture("faq", "s_routefaq001"), kind="group", template="footer")})
        assert res.status_code == 422
        assert res.json()["detail"]["problems"][0]["path"] == "sections.0.type"
        res = await client.post("/site/pages", json={"kind": "template", "template": "home", "titles": {"ar": "x"}})
        assert res.status_code == 422
        res = await client.post("/site/pages", json={"slug": "faq", "titles": TITLES,
                                                     "tree": document(fixture("faq", "s_routefaq002"))})
        assert res.status_code == 201 and res.json()["card_language_gaps"] == []
