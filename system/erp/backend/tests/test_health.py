"""/health is readiness: 503 unless the database answers, carries every migration this code has and
the workspace role is usable (app/db/readiness.py).

It used to answer 200 with {"status": "degraded"} when the database was down, so the release gate
(deploy/server/deploy.sh curls it with -f) would have moved traffic to a slot that could not serve.

Requires a migrated database (the compose stack or the CI service, `python manage.py db migrate`);
there is no in-memory fallback because the models use PostgreSQL-specific types.
"""
import asyncio
import os

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from main import app

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set"
)

DEAD_PASSWORD = "never-in-the-answer-7f3a"


async def get_health():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        return await c.get("/health")


@pytest.fixture(autouse=True)
async def fresh_engine(monkeypatch):
    """The shared engine's pool would hand over connections opened on an earlier test's event loop."""
    from app.db import base

    engine = create_async_engine(base.engine.url, poolclass=NullPool)
    monkeypatch.setattr(base, "engine", engine)
    monkeypatch.setattr(base, "AsyncSessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    yield engine
    await engine.dispose()


async def test_ready_answers_200_ok():
    r = await get_health()
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["migrations"] == "current"
    assert body["app_role"] == "usable"
    assert '"status":"ok"' in r.text  # what deploy/uptime/worker.js looks for


async def test_database_down_is_503(monkeypatch):
    from app.db import base

    dead = create_async_engine(f"postgresql+asyncpg://mizan:{DEAD_PASSWORD}@127.0.0.1:1/mizan", poolclass=NullPool)
    monkeypatch.setattr(base, "engine", dead)
    monkeypatch.setattr(base, "AsyncSessionLocal", async_sessionmaker(dead, expire_on_commit=False))
    r = await get_health()
    assert r.status_code == 503, r.text
    assert r.json()["status"] != "ok"
    assert r.json()["not_ready"] == ["database"]
    assert DEAD_PASSWORD not in r.text and "127.0.0.1" not in r.text and "mizan" not in r.text


async def test_database_behind_the_code_is_503(monkeypatch):
    from app.db import migrations

    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, ("v9999_health_probe_never_applied", "SELECT 1")])
    r = await get_health()
    assert r.status_code == 503, r.text
    body = r.json()
    assert body["status"] != "ok"
    assert body["not_ready"] == ["migrations"]
    assert body["migrations"] == "behind"
    assert body["pending_count"] == 1
    assert body["pending"] == ["v9999_health_probe_never_applied"]


async def test_database_ahead_of_the_code_is_ready(monkeypatch):
    """The old slot while a release migrates for the new code: the database has migrations this
    code does not know. That slot keeps serving until the edge moves."""
    from app.db import migrations

    monkeypatch.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:-3])
    r = await get_health()
    assert r.status_code == 200, r.text
    assert r.json()["migrations"] == "current"


async def test_missing_app_role_is_503(monkeypatch):
    from app.platform.tenancy import context

    monkeypatch.setattr(context, "APP_ROLE", "mizan_health_probe_missing_role")
    r = await get_health()
    assert r.status_code == 503, r.text
    assert r.json()["not_ready"] == ["app_role"]
    assert r.json()["app_role"] == "missing"


async def test_app_role_turned_off_is_not_a_fault(monkeypatch):
    """MIZAN_DB_APP_ROLE="" turns the role off on purpose (context.restrict_to_app_role does nothing)."""
    from app.platform.tenancy import context

    monkeypatch.setattr(context, "APP_ROLE", "")
    r = await get_health()
    assert r.status_code == 200, r.text
    assert r.json()["app_role"] == "off"


async def test_several_problems_are_all_named(monkeypatch):
    from app.db import migrations
    from app.platform.tenancy import context

    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, ("v9999_health_probe_never_applied", "SELECT 1")])
    monkeypatch.setattr(context, "APP_ROLE", "mizan_health_probe_missing_role")
    r = await get_health()
    assert r.status_code == 503
    assert r.json()["not_ready"] == ["migrations", "app_role"]


async def test_a_hanging_database_is_503_within_the_bound(monkeypatch):
    """A database that accepts the connection and never answers (seen with a paused container):
    the answer still comes within the bound, and polling again does not open another connection."""
    from app.db import readiness

    started = 0

    async def hang():
        nonlocal started
        started += 1
        await asyncio.sleep(30)

    monkeypatch.setattr(readiness, "_probe", hang)
    monkeypatch.setattr(readiness, "_inflight", None)
    monkeypatch.setattr(readiness, "TIMEOUT_SECONDS", 0.2)
    try:
        for _ in range(3):
            r = await asyncio.wait_for(get_health(), 2)
            assert r.status_code == 503
            assert r.json() == {"status": "not_ready", "not_ready": ["database"], "database": "timeout"}
        assert started == 1
    finally:
        readiness._inflight.cancel()


async def test_the_check_only_reads(fresh_engine):
    """Polled every few seconds by the release and the uptime monitor: never a write."""
    seen: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement.strip().split()[0].upper())

    event.listen(fresh_engine.sync_engine, "before_cursor_execute", record)
    try:
        r = await get_health()
    finally:
        event.remove(fresh_engine.sync_engine, "before_cursor_execute", record)
    assert r.status_code == 200, r.text
    assert "SELECT" in seen and set(seen) <= {"SELECT", "SHOW"}, seen
