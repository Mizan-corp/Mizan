"""GET /site/records: what an owner chooses from for a section or a link, or that its module keeps it off the site."""
from tests.test_site_document_storage import fresh_engine, pytestmark_db, workspace  # noqa: F401


@pytestmark_db
async def test_records_need_the_site_permission_and_an_offered_source(workspace):  # noqa: F811
    from types import SimpleNamespace

    import httpx
    from fastapi import FastAPI

    from app.db.base import get_db
    from app.dependencies import get_current_user
    from app.platform.site.router import router

    app = FastAPI()
    perms = {"site.design"}

    async def user():
        return SimpleNamespace(id=None, full_name="Owner", effective_permissions=frozenset(perms))

    async def session():
        yield workspace

    app.dependency_overrides[get_current_user] = user
    app.dependency_overrides[get_db] = session
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        async def ask(**what):
            return await client.get("/site/records", params=what)

        assert (await ask(source="inventory.products")).json() == {"offered": True, "items": []}  # a shop with no products yet
        assert (await ask(source="nobody.things")).json() == {"offered": False, "items": []}
        assert (await ask(source="products")).status_code == 422
        perms.clear()
        assert (await ask(source="inventory.products")).status_code == 403
