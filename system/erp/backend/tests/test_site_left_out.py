"""Services the shop has and its site doesn't show (site/records.py, helpdesk/storefront/left_out.py): the list before «انشر»
says how many, one press puts them there, and nothing goes there by itself. Real routes on Postgres."""
import json
from types import SimpleNamespace

import pytest

from tests.test_site_document_storage import document, fixture, fresh_engine, pytestmark_db, workspace  # noqa: F401

SOURCE = "helpdesk.service_prices"


@pytest.fixture
async def shop(workspace):  # noqa: F811
    import httpx
    from fastapi import FastAPI
    from sqlalchemy import text

    from app.db.base import get_db
    from app.dependencies import get_current_user
    from app.platform.site.router import router

    db, perms = workspace, {"site.design", "helpdesk:manage"}

    async def user():
        return SimpleNamespace(id=None, full_name="Owner", effective_permissions=frozenset(perms))

    async def session():
        yield db

    async def sql(query, **values):
        out = await db.execute(text(query), values)
        await db.commit()
        return out

    async def service(name):
        await sql("INSERT INTO helpdesk_offerings (tenant_id, name, starting_amount, currency)"
                  " VALUES (current_setting('app.tenant_id')::uuid, :n, 100, 'EGP')", n=name)

    async def setting(key, value):
        await sql("DELETE FROM store_settings WHERE key = :k AND tenant_id = current_setting('app.tenant_id')::uuid", k=key)
        await sql("INSERT INTO store_settings (tenant_id, key, value) VALUES (current_setting('app.tenant_id')::uuid, :k, :v)", k=key, v=json.dumps(value))

    async def chosen():
        raw = (await sql("SELECT value FROM store_settings WHERE key = 'helpdesk_website_publication_v0'"
                         " AND tenant_id = current_setting('app.tenant_id')::uuid")).scalar()
        return raw and json.loads(raw)

    await sql("UPDATE tenants SET active_modules = '[\"inventory\", \"helpdesk\", \"website\"]' WHERE id = current_setting('app.tenant_id')::uuid")
    await setting("mod_settings_helpdesk", {"service_catalog": True})
    app = FastAPI()
    app.dependency_overrides[get_current_user] = user
    app.dependency_overrides[get_db] = session
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        async def left():
            return (await client.get("/site/publish")).json()["left_out"]
        yield SimpleNamespace(client=client, perms=perms, sql=sql, service=service, setting=setting, chosen=chosen, left=left)


@pytestmark_db
async def test_one_press_puts_them_there_and_never_by_themselves(shop):
    await shop.service("صيانة")
    assert await shop.left() == []  # no section of the site shows services
    made = await shop.client.post("/site/pages", json={"slug": "home", "titles": {"ar": "الرئيسية", "en": "Home"},
                                                       "tree": document(fixture("bento", "s_services01"))})
    assert made.status_code == 201, made.text
    [line] = await shop.left()
    assert (line["source"], line["can"], line["live"], line["line"]["ar"]) == (SOURCE, True, False, "خدمات مش ظاهرة في الموقع: 1")
    assert await shop.chosen() is None  # the list wrote nothing

    # Never asked: the press carries the wording he read; without it nothing is written.
    assert (await shop.client.post("/site/records/show", json={"source": SOURCE})).status_code == 409
    assert await shop.chosen() is None
    done = await shop.client.post("/site/records/show", json={"source": SOURCE, "agree": line["agree"]})
    assert (done.status_code, done.json()) == (200, {"shown": 1})
    assert await shop.left() == []

    # He keeps prices off the site; a service added later waits for the next press, and prices stay off.
    kept = await shop.chosen()
    await shop.setting("helpdesk_website_publication_v0", {**kept, "show_starting_price": False})
    await shop.service("تركيب")
    [line] = await shop.left()
    assert line["agree"] is None and "التانية ظاهرة" in line["detail"]["ar"]
    assert (await shop.chosen())["offerings"] == kept["offerings"]
    assert (await shop.client.post("/site/records/show", json={"source": SOURCE})).json() == {"shown": 2}
    now = await shop.chosen()
    assert (len(now["offerings"]), now["show_starting_price"], now["show_description"]) == (2, False, True)


@pytestmark_db
async def test_who_may_and_when_there_is_nothing_to_say(shop):
    await shop.service("صيانة")
    await shop.client.post("/site/pages", json={"slug": "home", "titles": {"ar": "الرئيسية", "en": "Home"}, "tree": document(fixture("bento", "s_services01"))})
    shop.perms.discard("helpdesk:manage")
    [line] = await shop.left()
    assert line["can"] is False
    ask = {"source": SOURCE, "agree": line["agree"]}
    assert (await shop.client.post("/site/records/show", json=ask)).status_code == 403
    shop.perms.add("helpdesk:manage")
    assert (await shop.client.post("/site/records/show", json={**ask, "source": "inventory.products"})).status_code == 404  # products have their own switch
    await shop.setting("mod_settings_helpdesk", {"service_catalog": False})
    assert await shop.left() == []
    assert (await shop.client.post("/site/records/show", json=ask)).status_code == 409
    await shop.setting("mod_settings_helpdesk", {"service_catalog": True})
    await shop.sql("UPDATE tenants SET active_modules = '[\"inventory\", \"website\"]' WHERE id = current_setting('app.tenant_id')::uuid")
    assert await shop.left() == []
    assert (await shop.client.post("/site/records/show", json=ask)).status_code == 404
    assert await shop.chosen() is None
