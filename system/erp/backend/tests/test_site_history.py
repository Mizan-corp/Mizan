"""A page's older versions in the section editor (site/history.py): what is listed, what comes back, and the whole site back to
what is published. Real routes on Postgres."""
import copy
import uuid
from types import SimpleNamespace

import pytest

from tests.test_site_document_storage import TITLES, document, fixture, fresh_engine, pytestmark_db, workspace  # noqa: F401


@pytest.fixture
async def site(workspace):  # noqa: F811
    import httpx
    from fastapi import FastAPI

    from app.db.base import get_db
    from app.dependencies import get_current_user
    from app.platform.site.router import router

    app, perms = FastAPI(), {"site.design"}

    async def user():
        return SimpleNamespace(id=None, full_name="Owner", effective_permissions=frozenset(perms))

    async def session():
        yield workspace

    app.dependency_overrides[get_current_user] = user
    app.dependency_overrides[get_db] = session
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        yield SimpleNamespace(client=client, db=workspace, perms=perms)


def asks(tree, words):
    out = copy.deepcopy(tree)
    out["sections"][0]["content"]["items"][0]["q"]["ar"] = words
    return out


def first_question(tree):
    return tree["sections"][0]["content"]["items"][0]["q"]["ar"]


async def page(site, slug="about"):
    made = await site.client.post("/site/pages", json={"slug": slug, "titles": TITLES, "tree": document(fixture("faq", f"s_{slug:0<10}"))})
    assert made.status_code == 201, made.text
    return made.json()


async def write(site, page_id, words):
    now = (await site.client.get(f"/site/pages/{page_id}")).json()
    res = await site.client.put(f"/site/pages/{page_id}/draft", json={"tree": asks(now["draft_tree"], words), "expected_token": now["edit_token"]})
    assert res.status_code == 200, res.text


async def press(site):
    check = (await site.client.get("/site/publish")).json()
    res = await site.client.post("/site/publish", json={"first_shown": [p["id"] for p in check["first_shown"]]})
    assert res.json()["result"] == "published", res.text


async def later(site, minutes):
    """As if everything kept so far had happened this much earlier."""
    from sqlalchemy import text

    for table in ("site_page_revisions", "site_page_draft_snapshots"):
        await site.db.execute(text(f"UPDATE {table} SET created_at = created_at - make_interval(mins => :m)"
                                   " WHERE tenant_id = current_setting('app.tenant_id')::uuid"), {"m": minutes})
    await site.db.commit()


@pytestmark_db
async def test_what_was_published_the_last_minutes_and_a_draft_in_ten_before_them(site):
    pid = (await page(site))["id"]
    assert (await site.client.get(f"/site/pages/{pid}/history")).json() == {"items": []}
    await write(site, pid, "أول سؤال")
    await press(site)
    for n in range(4):  # one sentence, saved at every pause
        await write(site, pid, f"تاني سؤال {n}")

    async def kinds():
        found = (await site.client.get(f"/site/pages/{pid}/history")).json()["items"]
        return found, [(i["kind"], i["live"]) for i in found]
    assert (await kinds())[1] == [("draft", False)] * 4 + [("published", True), ("draft", False)]
    await later(site, 11)
    await write(site, pid, "تالت سؤال")
    items, seen = await kinds()
    assert seen == [("draft", False), ("draft", False), ("published", True)]
    assert set(items[0]) == {"id", "kind", "at", "by", "live"}

    async def words(item):
        res = await site.client.get(f"/site/pages/{pid}/history/{item['id']}")
        assert res.status_code == 200, res.text
        return first_question(res.json()["tree"])
    assert [await words(i) for i in items] == ["تاني سؤال 3", "تاني سؤال 2", "أول سؤال"]


@pytestmark_db
async def test_an_older_version_comes_back_as_a_draft_and_what_it_replaces_is_kept(site):
    pid = (await page(site))["id"]
    await write(site, pid, "القديم")
    await press(site)
    await write(site, pid, "الجديد")
    await press(site)
    await write(site, pid, "لسه بكتبه")
    published = [i for i in (await site.client.get(f"/site/pages/{pid}/history")).json()["items"] if i["kind"] == "published"]
    assert [i["live"] for i in published] == [True, False]
    old = (await site.client.get(f"/site/pages/{pid}/history/{published[1]['id']}")).json()["tree"]
    assert (await site.client.post(f"/site/pages/{pid}/history")).status_code == 204
    now = (await site.client.get(f"/site/pages/{pid}")).json()
    assert (await site.client.put(f"/site/pages/{pid}/draft", json={"tree": old, "expected_token": now["edit_token"]})).status_code == 200
    now = (await site.client.get(f"/site/pages/{pid}")).json()
    assert (first_question(now["draft_tree"]), first_question(now["published_tree"])) == ("القديم", "الجديد")
    newest = (await site.client.get(f"/site/pages/{pid}/history")).json()["items"][0]
    kept = (await site.client.get(f"/site/pages/{pid}/history/{newest['id']}")).json()["tree"]
    assert (newest["kind"], first_question(kept)) == ("draft", "لسه بكتبه")


@pytestmark_db
async def test_only_this_pages_versions_and_only_for_who_may_change_the_site(site):
    from sqlalchemy import text

    pid, other = (await page(site))["id"], (await page(site, "other"))["id"]
    await press(site)
    version = (await site.client.get(f"/site/pages/{pid}/history")).json()["items"][0]["id"]
    assert (await site.client.get(f"/site/pages/{other}/history/{version}")).status_code == 404
    assert (await site.client.get(f"/site/pages/{pid}/history/{uuid.uuid4()}")).status_code == 404
    # A version from before the site was made of sections: this editor can't draw it.
    await site.db.execute(text("UPDATE site_page_revisions SET tree = '{\"type\": \"section\", \"children\": []}'"
                               " WHERE tenant_id = current_setting('app.tenant_id')::uuid AND page_id = :p"), {"p": pid})
    await site.db.commit()
    assert (await site.client.get(f"/site/pages/{pid}/history")).json() == {"items": []}
    assert (await site.client.get(f"/site/pages/{pid}/history/{version}")).status_code == 404
    site.perms.clear()
    for method, path in (("GET", f"/site/pages/{other}/history"), ("POST", f"/site/pages/{other}/history"),
                         ("GET", f"/site/pages/{other}/history/{version}"), ("POST", "/site/drafts/discard")):
        assert (await site.client.request(method, path)).status_code == 403, path


@pytestmark_db
async def test_the_whole_site_back_to_what_is_published(site):
    changed, same = (await page(site))["id"], (await page(site, "same"))["id"]
    await write(site, changed, "المنشور")
    await press(site)
    draft_only = (await page(site, "new"))["id"]
    await write(site, changed, "تعديل")
    await write(site, draft_only, "صفحة جديدة")
    await site.client.put(f"/site/pages/{changed}/titles", json={"titles": {"ar": "اسم تاني"}})
    assert (await site.client.post("/site/drafts/discard")).json() == {"documents": [changed]}
    now = (await site.client.get(f"/site/pages/{changed}")).json()
    assert (first_question(now["draft_tree"]), now["titles"]) == ("المنشور", TITLES)
    assert first_question((await site.client.get(f"/site/pages/{draft_only}")).json()["draft_tree"]) == "صفحة جديدة"
    assert (await site.client.post("/site/drafts/discard")).json() == {"documents": []}
    kept = (await site.client.get(f"/site/pages/{changed}/history")).json()["items"][0]
    assert first_question((await site.client.get(f"/site/pages/{changed}/history/{kept['id']}")).json()["tree"]) == "تعديل"
    assert (await site.client.get(f"/site/pages/{same}")).json()["status"] == "published"
