"""A shop site's host, called from a shop page's origin (E1-11): CORS gives no answer, and the
site's search-engine rule (public_robots.SiteRobots) still marks every answer noindex, the
refused preflight included. SiteRobots is the website API's outermost middleware."""
import httpx
import pytest

from app.core.config import settings

PATTERN = "{slug}-c.allmizan.live"  # inside the APIs' CORS_ORIGIN_REGEX default
SITE_HOST = "shop-one-c.allmizan.live"
SHOP = f"https://{SITE_HOST}"


@pytest.fixture()
async def site_hosts():
    from app.db.base import engine

    # A page that isn't there asks the database whether the shop has moved: no connection of another test's loop.
    await engine.dispose()
    saved = settings.PUBLIC_SITE_HOST
    settings.PUBLIC_SITE_HOST = PATTERN
    yield
    settings.PUBLIC_SITE_HOST = saved
    await engine.dispose()


def client() -> httpx.AsyncClient:
    import main

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url=SHOP)


async def test_a_refused_preflight_on_a_site_host_still_says_noindex(site_hosts):
    async with client() as c:
        res = await c.options("/signup", headers={"host": SITE_HOST, "origin": SHOP,
                                                  "access-control-request-method": "POST"})
    assert res.status_code == 400
    assert "access-control-allow-origin" not in res.headers
    assert res.headers["x-robots-tag"] == "noindex, nofollow"


async def test_a_site_hosts_answer_to_its_own_origin_has_no_cors_and_says_noindex(site_hosts):
    async with client() as c:
        res = await c.get("/nothing-here", headers={"host": SITE_HOST, "origin": SHOP})
    assert "access-control-allow-origin" not in res.headers
    assert "access-control-allow-credentials" not in res.headers
    assert res.headers["x-robots-tag"] == "noindex, nofollow"
