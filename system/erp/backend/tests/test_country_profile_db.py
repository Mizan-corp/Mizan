"""The workspace's country (E1-03, ADR-021 D14) against the database: every workspace has one (Egypt
by default), the ERP reads its profile, and a delivery zone can be one of its governorates by id."""
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.base import engine
from app.db.migrations import MIGRATIONS, split_statements
from app.platform.tenancy.context import current_tenant_id
from main import app
from tests.test_product_image_website_card import pytestmark  # noqa: F401
from tests.test_ready_finance import _sql
from tests.test_reporting import _auth
from tests.test_site_order_warehouse import _shop

MIGRATION = "v157_workspace_country"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _workspace() -> dict:
    env = await _shop()
    return {**env, "h": _auth(env["admin"], env["tenant_id"])}


async def test_a_workspace_is_in_egypt_unless_it_says_otherwise():
    env = await _workspace()
    rows = await _sql(env, "SELECT country FROM tenants WHERE id = :t", t=env["tenant_id"])
    assert [r.country for r in rows] == ["eg"]
    with pytest.raises(IntegrityError):
        async with engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await conn.execute(text("UPDATE tenants SET country = 'EG' WHERE id = :t"), {"t": env["tenant_id"]})


async def test_the_erp_reads_the_workspace_profile():
    env = await _workspace()
    async with _client() as c:
        got = (await c.get("/settings/country", headers=env["h"])).json()
        assert got["code"] == "eg" and got["currency"]["code"] == "EGP"
        assert len(got["regions"]) == 27 and {"id": "EG-SUZ", "ar": "السويس", "en": "Suez"} in got["regions"]
        assert got["phone"]["country_code"] == "20"
        assert (await c.get("/settings/workspace-profile", headers=env["h"])).json()["country"] == "eg"
        assert (await c.get("/settings/country")).status_code in (401, 403)


async def test_a_delivery_zone_can_be_a_governorate():
    env = await _workspace()
    h = env["h"]
    async with _client() as c:
        v = (await c.post("/site/delivery/zones", json={"region": "EG-SUZ", "fee": "50"}, headers=h)).json()
        assert [(z["region"], z["name"], z["name_en"]) for z in v["zones"]] == [("EG-SUZ", "السويس", "Suez")]
        # The owner's own names win; the zone still says which governorate it is.
        v = (await c.post("/site/delivery/zones", json={"region": "EG-C", "name": "مدينة نصر", "fee": "40"},
                          headers=h)).json()
        assert (v["zones"][1]["region"], v["zones"][1]["name"], v["zones"][1]["name_en"]) == ("EG-C", "مدينة نصر", "Cairo")
        # A zone that is no governorate keeps working as before.
        v = (await c.post("/site/delivery/zones", json={"name": "الأربعين", "fee": "30"}, headers=h)).json()
        assert v["zones"][2]["region"] is None
        zid = v["zones"][0]["id"]
        v = (await c.put(f"/site/delivery/zones/{zid}", json={"region": "EG-IS", "fee": "55"}, headers=h)).json()
        assert (v["zones"][0]["region"], v["zones"][0]["name"]) == ("EG-IS", "الإسماعيلية")
        unknown = await c.post("/site/delivery/zones", json={"region": "EG-XX", "fee": "1"}, headers=h)
        assert unknown.status_code == 422 and "المحافظة" in unknown.json()["detail"]
        assert (await c.post("/site/delivery/zones", json={"fee": "1"}, headers=h)).status_code == 422


async def test_the_migration_is_additive_and_runs_twice():
    schema = f"e1_country_{uuid.uuid4().hex[:8]}"
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
            await conn.execute(text(f"SET LOCAL search_path TO {schema}, public"))
            await conn.execute(text("CREATE TABLE tenants (id uuid PRIMARY KEY, name text NOT NULL)"))
            await conn.execute(text("CREATE TABLE site_delivery_zones (id uuid PRIMARY KEY, name varchar(128) NOT NULL)"))
            await conn.execute(text("INSERT INTO tenants VALUES (gen_random_uuid(), 'old')"))
            for _ in range(2):
                for stmt in split_statements(dict(MIGRATIONS)[MIGRATION]):
                    if stmt.strip():
                        await conn.exec_driver_sql(stmt)
            assert (await conn.execute(text("SELECT country FROM tenants"))).scalars().all() == ["eg"]
            cols = (await conn.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_schema = :s AND table_name = 'site_delivery_zones'"),
                {"s": schema})).scalars().all()
            assert "region" in cols
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
