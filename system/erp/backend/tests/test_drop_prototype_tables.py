"""v176 drops the removed prototypes' tables (ADR-023) only when all of them are empty. The cloud's
release stops on a row; an on-site update keeps the tables, says so in its log and goes on."""
import os

import pytest
from sqlalchemy import text

from app.core.config import settings
from app.db.base import Base
from app.db.drop_prototype_tables import TABLES, Refused, migrate
from app.db.migrations import MIGRATIONS
from main import app  # noqa: F401  (registers every model)

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
MADE = ("travel_packages", "travel_bookings", "helpdesk_execution_revisions")


def test_no_table_the_app_uses_is_on_the_list():
    assert len(TABLES) == len(set(TABLES)) == 131
    assert not set(TABLES) & set(Base.metadata.tables)
    by_v164 = dict(MIGRATIONS)["v164_tenant_scoped_rls"]
    assert not [t for t in TABLES if f"'{t}'" not in by_v164], "every one is a workspace table v164 named"


@pytest.fixture
async def db():
    """A session in a transaction that is rolled back, with three of the tables made again."""
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.db.base import engine

    await engine.dispose()
    async with engine.connect() as conn:
        tx = await conn.begin()
        await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        for t in MADE:
            await conn.execute(text(f"CREATE TABLE IF NOT EXISTS {t} (id text)"))
        yield AsyncSession(bind=conn, expire_on_commit=False)
        await tx.rollback()
    await engine.dispose()


async def _present(db) -> set[str]:
    return set((await db.execute(text("SELECT t FROM unnest(CAST(:n AS text[])) t WHERE to_regclass('public.' || t) IS NOT NULL"),
                                 {"n": list(TABLES)})).scalars())


async def _add_a_row(db) -> None:
    await db.execute(text("ALTER TABLE travel_bookings DROP CONSTRAINT IF EXISTS travel_bookings_tenant_id_fkey"))
    await db.execute(text("DROP TABLE travel_bookings"))
    await db.execute(text("CREATE TABLE travel_bookings (id text)"))
    await db.execute(text("INSERT INTO travel_bookings VALUES ('a real booking')"))


@pytest.mark.parametrize("mode", ["cloud", "desktop", "lan"])
@needs_db
async def test_empty_tables_are_dropped_everywhere(db, mode, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "MIZAN_MODE", mode)
    monkeypatch.setattr(settings, "MIZAN_DATA_DIR", str(tmp_path / "mizan"))
    assert set(MADE) <= await _present(db)
    await migrate(db)
    assert await _present(db) == set()
    assert not (tmp_path / "logs" / "update.log").exists()
    await migrate(db)  # nothing left: passes over it


@needs_db
async def test_a_row_stops_the_release_in_the_cloud_and_nothing_is_dropped(db, monkeypatch):
    monkeypatch.setattr(settings, "MIZAN_MODE", "cloud")
    await _add_a_row(db)
    before = await _present(db)
    with pytest.raises(Refused, match=r"travel_bookings \(1\)"):
        await migrate(db)
    assert await _present(db) == before


@pytest.mark.parametrize("mode", ["desktop", "lan"])
@needs_db
async def test_a_row_on_site_keeps_the_tables_and_the_update_goes_on(db, mode, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "MIZAN_MODE", mode)
    monkeypatch.setattr(settings, "MIZAN_DATA_DIR", str(tmp_path / "mizan"))
    await _add_a_row(db)
    before = await _present(db)
    await migrate(db)  # no exception: the updater would put the old version back
    assert await _present(db) == before
    assert await db.scalar(text("SELECT id FROM travel_bookings")) == "a real booking"
    line = (tmp_path / "logs" / "update.log").read_text(encoding="utf-8")
    assert "Kept the tables of removed modules" in line and "travel_bookings (1)" in line


@needs_db
async def test_something_that_depends_on_a_table_is_a_refusal_too(db, monkeypatch, tmp_path):
    await db.execute(text("CREATE VIEW someones_report AS SELECT * FROM travel_packages"))
    monkeypatch.setattr(settings, "MIZAN_MODE", "cloud")
    with pytest.raises(Refused, match="depend"):
        await migrate(db)
    monkeypatch.setattr(settings, "MIZAN_MODE", "desktop")
    monkeypatch.setattr(settings, "MIZAN_DATA_DIR", str(tmp_path / "mizan"))
    await migrate(db)
    assert "travel_packages" in await _present(db)
    assert "depend" in (tmp_path / "logs" / "update.log").read_text(encoding="utf-8")


@needs_db
async def test_counts_that_row_level_security_could_hide_are_not_trusted(db, monkeypatch):
    monkeypatch.setattr(settings, "MIZAN_MODE", "cloud")
    await db.execute(text("ALTER TABLE travel_packages ENABLE ROW LEVEL SECURITY"))
    await db.execute(text("ALTER TABLE travel_packages FORCE ROW LEVEL SECURITY"))
    for t in await _present(db):
        await db.execute(text(f'ALTER TABLE "{t}" OWNER TO mizan_app'))
    await db.execute(text("SET LOCAL ROLE mizan_app"))
    with pytest.raises(Refused, match="can't be trusted"):
        await migrate(db)
