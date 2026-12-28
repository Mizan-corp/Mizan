"""Each module and platform part owns its migrations (ADR-022 D11): their order, and what is refused.

app/framework/migrations.py reads and checks the files; scripts/check_migrations.py compares them with
master. Both run here on small trees made for the test, and the first test on this checkout.
"""
import asyncio
import contextlib
import json
import os
import runpy
import shutil
import subprocess
import sys
import uuid
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@127.0.0.1/x")
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production-32ch")

from app.db import migrate  # noqa: E402
from app.framework import migrations as mm  # noqa: E402

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "scripts"))

import check_migrations  # noqa: E402


@pytest.fixture
def app(tmp_path):
    """An app folder with two platform parts, a connector, and `sales`, which depends on `inventory`."""
    root = tmp_path / check_migrations.APP
    for folder, needs in (("platform/core", None), ("platform/auth", None), ("integrations/fawry", ["sales"]),
                          ("activities/general/modules/inventory", []), ("activities/general/modules/sales", ["inventory"])):
        (root / folder / "migrations").mkdir(parents=True)
        (root / folder / "migrations" / "README.md").write_text("# Migrations\n")
        if needs is not None:
            (root / folder / "manifest.json").write_text(json.dumps({"dependencies": needs}))
    return root


def write(app: Path, owner: str, name: str, sql: str = "SELECT 1;") -> Path:
    folder = next(f for f in mm.owners(app) if f.name == owner)
    path = folder / "migrations" / name
    path.write_text(sql)
    return path


def test_this_checkout_s_migration_files_follow_the_rules():
    assert mm.problems(mm.table_owners()) == []


def test_they_run_by_date_and_number_and_dependencies_only_break_a_tie(app):
    write(app, "sales", "20270102_01_early.sql")
    write(app, "inventory", "20270103_02_second.sql")
    write(app, "inventory", "20270103_01_first.sql")
    for owner in ("fawry", "sales", "inventory", "core"):
        write(app, owner, "20270104_01_same_day.sql")
    assert [mid for mid, _ in mm.module_migrations(app)] == [
        "sales/20270102_01_early.sql",
        "inventory/20270103_01_first.sql", "inventory/20270103_02_second.sql",
        "core/20270104_01_same_day.sql", "inventory/20270104_01_same_day.sql",
        "sales/20270104_01_same_day.sql", "fawry/20270104_01_same_day.sql"]


def test_the_runner_s_list_is_the_history_and_then_the_files(monkeypatch):
    monkeypatch.setattr(mm, "module_migrations", lambda: [("cards/20270101_01_cards.sql", "SELECT 1;")])
    listed = runpy.run_path(str(mm.APP_DIR / "db" / "migrations.py"))["MIGRATIONS"]
    assert listed[-1] == ("cards/20270101_01_cards.sql", "SELECT 1;")
    assert len(listed) > 1 and all(mid.startswith("v") for mid, _ in listed[:-1])


def test_a_migration_in_python_is_one_line_naming_its_owner_s_code(app):
    line = "python:app.activities.general.modules.sales.backfill:run"
    write(app, "sales", "20270101_01_backfill.sql", line + "\n")
    assert mm.module_migrations(app) == [("sales/20270101_01_backfill.sql", line)], "the form the runner knows"
    assert mm.problems({}, app) == []


@pytest.mark.parametrize("name, sql, says", [
    ("cards.sql", "SELECT 1;", "is named <yyyymmdd>_<nn>_<what>.sql"),
    ("20270101_1_cards.sql", "SELECT 1;", "is named <yyyymmdd>_<nn>_<what>.sql"),
    ("20271301_01_cards.sql", "SELECT 1;", "is named <yyyymmdd>_<nn>_<what>.sql"),
    ("20270101_02_cards.py", "async def run(db): ...", "is named <yyyymmdd>_<nn>_<what>.sql"),
    ("20270101_01_again.sql", "SELECT 1;", "has the same date and number"),
    ("20270101_02_other.sql", "ALTER TABLE products ADD COLUMN x int;", "products belongs to inventory"),
    ("20270101_02_other.sql", "-- its own\nCREATE UNIQUE INDEX IF NOT EXISTS ux ON public.products (id);", "products belongs to inventory"),
    ("20270101_02_other.sql", "DROP POLICY IF EXISTS p ON products;", "products belongs to inventory"),
    ("20270101_02_other.sql", "CREATE TRIGGER t BEFORE INSERT OR UPDATE ON products EXECUTE FUNCTION f();", "products belongs to inventory"),
    ("20270101_02_two.sql", "python:app.activities.general.modules.sales.a:run\nSELECT 1;", "is a single line"),
    ("20270101_02_far.sql", "python:app.activities.general.modules.inventory.a:run", "outside its owner's folder"),
])
def test_refused(app, name, sql, says):
    write(app, "sales", "20270101_01_first.sql")
    write(app, "sales", name, sql)
    found = mm.problems({"products": "inventory", "sales": "sales"}, app)
    assert len(found) == 1 and says in found[0] and name in found[0], found


def test_its_own_tables_new_ones_and_reading_another_s_are_fine(app):
    write(app, "sales", "20270101_01_fine.sql", """
        -- ALTER TABLE products is only mentioned here
        CREATE TABLE IF NOT EXISTS sale_notes (id uuid PRIMARY KEY, product_id uuid REFERENCES products(id));
        ALTER TABLE sales ADD COLUMN IF NOT EXISTS note text;
        CREATE INDEX IF NOT EXISTS ix_sales_note ON sales (note);
        UPDATE sales SET note = p.name FROM products p;
    """)
    assert mm.problems({"products": "inventory", "sales": "sales"}, app) == []


def test_the_owner_of_a_table_is_the_folder_its_model_is_in():
    owners = mm.table_owners()
    assert owners["products"] == "inventory" and owners["sales"] == "sales" and owners["users"] == "auth"
    assert mm.owner_of("app.framework.files") == mm.owner_of("app.models.schema_migration") == "core"


def test_the_runner_refuses_before_it_touches_the_database(monkeypatch):
    monkeypatch.setattr(migrate, "problems", lambda tables: ["sales/migrations/x.sql: wrong"])
    with pytest.raises(migrate.MigrationsRefused, match="nothing was run"):
        asyncio.run(migrate.apply_migrations(None))


def database(monkeypatch, *, unknown: list[str], pending: list[str]):
    """A database with these records and these migrations still to run."""
    async def status(conn, migrations=None):
        return {"unknown": unknown, "pending": pending, "applied": 187}

    monkeypatch.setattr(migrate, "status", status)


@pytest.mark.parametrize("unknown", ["v250_from_another_branch", "sales/20990101_01_newer.sql", "core/20990101_01_newer.sql"])
def test_a_database_another_version_changed_is_refused_when_there_is_something_to_run(monkeypatch, unknown):
    database(monkeypatch, unknown=[unknown], pending=["v190_sales_rounding"])
    with pytest.raises(migrate.UnknownState) as e:
        asyncio.run(migrate.refuse_unknown_state(None))
    assert str(e.value).startswith("refused, and nothing was run") and unknown in str(e.value) and "What to do" in str(e.value)


@pytest.mark.parametrize("unknown, pending", [
    (["v250_newer", "sales/20990101_01_newer.sql"], []),  # a release going back to older code
    (["a_module_that_left/20260101_01_its_table.sql"], ["v190_sales_rounding"]),
    (["v66_role_layouts"], ["v190_sales_rounding"]),
    ([], ["v190_sales_rounding"]),
])
def test_going_back_a_removed_module_and_a_retired_id_are_not(monkeypatch, unknown, pending):
    database(monkeypatch, unknown=unknown, pending=pending)
    asyncio.run(migrate.refuse_unknown_state(None))


def test_a_shop_is_told_who_to_contact_before_anything_is_touched(monkeypatch, capsys):
    """The updater puts the old version back on any failure and shows the first 300 characters of the reason."""
    from app.onprem import setup

    @contextlib.asynccontextmanager
    async def connection():
        yield None

    engine = SimpleNamespace(connect=connection)  # it may read; the first write, engine.begin(), isn't there
    database(monkeypatch, unknown=["sales/20990101_01_newer.sql"], pending=["v190_sales_rounding"])
    monkeypatch.setattr(setup, "engine", engine)

    async def run(*_, **__):
        await setup.build_schema(uuid.uuid4(), "Shop")

    monkeypatch.setattr(setup, "run", run)
    assert setup.main(["--licence", "x", "--admin-password", "12345678"]) == 1
    said = json.loads(capsys.readouterr().out.splitlines()[-1])
    shown = f"Migrations failed: {said['error']}"[:300]
    assert "Nothing was changed" in shown and "support@allmizan.live" in shown and shown.endswith("sales/20990101_01_newer.sql (1)")


@pytest.fixture
def repo(app, tmp_path):
    """The app folder in a git repository whose first commit is what master has."""
    (app / "db").mkdir()
    (app / "db" / "migrations.py").write_text('MIGRATIONS = [("v1_first", "SELECT 1")]\n')
    write(app, "sales", "20270110_01_first.sql")
    write(app, "sales", "20270110_02_second.sql")
    write(app, "inventory", "20270105_01_stock.sql")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "master"]):
        subprocess.run([*git, *cmd], cwd=tmp_path, check=True)
    return lambda: check_migrations.history_problems("HEAD", tmp_path, today=date(2027, 1, 15))


def test_against_master_new_files_are_welcome(app, repo):
    write(app, "sales", "20270112_01_new.sql")
    write(app, "inventory", "20270106_01_waited_in_a_branch.sql")  # older than sales's, newer than its own
    write(app, "auth", "20270115_01_today.sql")
    assert repo() == []


def test_against_master_a_merged_file_can_t_change(app, repo):
    write(app, "sales", "20270110_01_first.sql", "SELECT 2;")
    second = app / "activities/general/modules/sales/migrations/20270110_02_second.sql"
    second.rename(second.with_name("20270110_02_renamed.sql"))
    edited, gone, dated = repo()
    assert edited.startswith("sales/20270110_01_first.sql: edited")
    assert gone.startswith("sales/20270110_02_second.sql: deleted or renamed")
    assert dated.startswith("sales/20270110_02_renamed.sql: dated before")


def test_against_master_dates_and_the_old_list(app, repo):
    write(app, "sales", "20270109_01_late.sql")
    write(app, "sales", "20270116_01_tomorrow.sql")
    (app / "db" / "migrations.py").write_text('MIGRATIONS = [("v1_first", "SELECT 1")]\nMIGRATIONS.append(("v2_more", "SELECT 1"))\n')
    late, tomorrow, old = repo()
    assert "dated before sales's newest (20270110_02)" in late
    assert "dated in the future" in tomorrow
    assert old.startswith("v2_more:") and "takes no new entry" in old


def test_against_master_the_old_list_loses_nothing(app, repo):
    (app / "db" / "migrations.py").write_text("MIGRATIONS = []\n")
    assert repo() == [f"v1_first: taken out of {check_migrations.APP}/db/migrations.py; databases have it already"]


def test_a_removed_module_takes_its_files_with_it(app, repo):
    shutil.rmtree(app / "activities/general/modules/sales")
    assert repo() == []
    assert [mid for mid, _ in mm.module_migrations(app)] == ["inventory/20270105_01_stock.sql"]
