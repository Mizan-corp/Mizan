#!/usr/bin/env python3
"""Run the release's migration step on two databases; fail when it fails on either (SYSTEM-REVIEW R2).

    python scripts/check_migrations.py --server postgresql://postgres:postgres@localhost:5433 --base <commit>

The command under test is the one deploy/server/deploy.sh runs in a release:
`python manage.py db migrate --production --yes --no-backup` (app.db.migrate), followed by the
release's site steps: `site upgrade-documents --dry-run`, `site census` and `site upgrade-documents`
(ADR-021 D5, app/platform/site/versions.py). It runs on:

  (a) an empty database, twice: the first run builds it from nothing (as a new install does), the
      second must find nothing pending;
  (b) the previous release's database: <commit> (the pull request's base) builds a database the way
      that release builds a new one (app.onprem.setup.build_schema, its own code from a worktree)
      and, for a release from before v164, boots on it the way production did then (create_all
      over the API's models, after the migrations, so a table no migration creates has no
      row-level security; since v164 a production boot creates no tables); then this checkout's
      migrations are applied on top, with no create_all after them.

  (c) the schema (a) built, the way a new install builds it (the models' tables first), against one
      built the way the server has it (each migration makes its own tables): app.db.schema_diff
      compares tables, columns, types, defaults, NOT NULL, indexes, unique, check and foreign-key
      constraints and row-level security. A difference not in its ALLOWED list fails.

Before the databases it compares the migration files with <commit> (ADR-022 D11). Refused: one already there
that was edited, renamed or deleted (deleting its owner's whole folder is fine); a new one dated before its
owner's newest there, or in the future; and a new entry in the old list, app/db/migrations.py.

Either run failing, a migration failing, a model table or column missing, a schema difference, or a
TenantScoped table without row-level security afterwards (app.db.migrate --check-rls, SYSTEM-REVIEW
R4) fails the check. The Unit tests job (.github/workflows/ci.yml) runs it on every pull request.
The databases are created on --server (dropped first if they exist); the server's own databases are
not touched.
"""
from __future__ import annotations

import argparse
import ast
import asyncio
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system" / "core" / "backend"))

from app.framework.migrations import NAME, owners, read, written_on  # noqa: E402  (standard library only)

APP = "system/core/backend/app"
EMPTY, PREVIOUS, BY_MIGRATIONS = "migrate_check_empty", "migrate_check_previous", "migrate_check_by_migrations"

BUILD_PREVIOUS = """
import asyncio, os, re, sys, uuid
from pathlib import Path
import app
assert os.path.realpath(app.__file__).startswith(os.path.realpath(os.environ["PREVIOUS_ROOT"])), app.__file__
sys.path.insert(0, os.path.join(os.environ["PREVIOUS_ROOT"], "system", "erp", "backend"))
from sqlalchemy import text
from app.onprem.setup import build_schema

# Its production boot came after: create_all over every model the API declares (main), once the
# migrations had run. A table made then never saw v45's row-level security loop, so the tables none
# of its migrations (nor the baseline) creates are left the way such a boot left them.
creates = re.compile(r'CREATE TABLE (?:IF NOT EXISTS )?(?:public\\.)?"?(\\w+)', re.I)

async def build():
    applied = await build_schema(uuid.uuid4(), "previous release")
    print(f"previous release: {len(applied)} migrations applied by its own code")
    import main  # noqa: F401
    from app.db.base import Base, engine
    from app.db.migrations import MIGRATIONS
    if "v164_tenant_scoped_rls" in dict(MIGRATIONS):
        # Its production boot made no tables (app.factory.prepare_tables), and v164 gave RLS to the
        # ones earlier boots had made: the database is what its migrations left.
        await engine.dispose()
        print("previous release's boot: no create_all (v164 and later)")
        return
    made = set(creates.findall((Path(app.__file__).parent / "db" / "baseline_schema.sql").read_text()))
    for _, sql in MIGRATIONS:
        made |= set(creates.findall(sql))
    by_boot = sorted(set(Base.metadata.tables) - made)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for t in by_boot:
            await conn.execute(text(f'ALTER TABLE "{t}" NO FORCE ROW LEVEL SECURITY'))
            await conn.execute(text(f'ALTER TABLE "{t}" DISABLE ROW LEVEL SECURITY'))
            await conn.execute(text(f'DROP POLICY IF EXISTS tenant_isolation ON "{t}"'))
    await engine.dispose()
    print(f"previous release's boot: create_all; the {len(by_boot)} tables no migration creates have no RLS")

asyncio.run(build())
"""


def say(msg: str) -> None:
    print(f"\n== {msg}", flush=True)


async def recreate(server: str, *names: str) -> None:
    import asyncpg

    conn = await asyncpg.connect(f"{server}/postgres")
    try:
        for name in names:
            await conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            await conn.execute(f'CREATE DATABASE "{name}"')
    finally:
        await conn.close()


def release_migrate(url: str) -> subprocess.CompletedProcess:
    """deploy/server/deploy.sh's migration step, against `url`."""
    cmd = [sys.executable, "manage.py", "db", "migrate", "--production", "--yes", "--no-backup"]
    r = subprocess.run(cmd, cwd=ROOT, env={**os.environ, "MIZAN_PROD_DATABASE_URL": url},
                       capture_output=True, text=True, check=False)
    sys.stdout.write(r.stdout + r.stderr)
    sys.stdout.flush()
    return r


def rls_check(url: str) -> subprocess.CompletedProcess:
    """This checkout's check that every TenantScoped table has row-level security, against `url`."""
    r = subprocess.run([sys.executable, "-m", "app.db.migrate", "--check-rls"], cwd=ROOT / "system" / "core" / "backend",
                       env={**os.environ, "DATABASE_URL": url.replace("postgresql://", "postgresql+asyncpg://", 1),
                            "SECRET_KEY": os.environ.get("SECRET_KEY", "migration-check-" + "x" * 32),
                            "MIZAN_DB_APP_ROLE": ""},
                       capture_output=True, text=True, check=False)
    sys.stdout.write(r.stdout + r.stderr)
    sys.stdout.flush()
    return r


def release_site(url: str) -> bool:
    """deploy/server/deploy.sh's site steps (ADR-021 D5) against `url`, in its order: check, census,
    then the upgrade it writes once the release serves."""
    for args in (["upgrade-documents", "--dry-run"], ["census"], ["upgrade-documents"]):
        r = subprocess.run([sys.executable, "manage.py", "site", *args, "--production"], cwd=ROOT,
                           env={**os.environ, "MIZAN_PROD_DATABASE_URL": url}, capture_output=True, text=True,
                           check=False)
        sys.stdout.write(r.stdout + r.stderr)
        sys.stdout.flush()
        if r.returncode != 0:
            return False
    return True


def resolve_base(base: str) -> str:
    """The commit to build the previous release from; fetched when the checkout is shallow."""
    if not base or set(base) == {"0"}:
        base = "origin/master"
        subprocess.run(["git", "fetch", "--no-tags", "--depth=1", "origin", "master:refs/remotes/origin/master"],
                       cwd=ROOT, check=True)
    elif subprocess.run(["git", "cat-file", "-e", f"{base}^{{commit}}"], cwd=ROOT, capture_output=True).returncode:
        subprocess.run(["git", "fetch", "--no-tags", "--depth=1", "origin", base], cwd=ROOT, check=True)
    return subprocess.run(["git", "rev-parse", base], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def _old_entries(source: str) -> list[str]:
    """The ids written in app/db/migrations.py."""
    return [node.elts[0].value for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Tuple) and len(node.elts) == 2 and isinstance(node.elts[0], ast.Constant)
            and re.match(r"v\d", str(node.elts[0].value))]


def history_problems(base: str, root: Path = ROOT, today: date | None = None) -> list[str]:
    """What the migration files of `root` break against the commit `base` (ADR-022 D11)."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", check=True).stdout

    today = today or (datetime.now(UTC) + timedelta(hours=14)).date()  # the latest date anywhere
    there: dict[str, str] = {}  # id → its content's hash, at the base
    for line in git("ls-tree", "-r", base, "--", APP).splitlines():
        meta, _, path = line.partition("\t")
        *_, owner, folder, name = path.split("/")
        if folder == "migrations" and NAME.fullmatch(name):
            there[f"{owner}/{name}"] = meta.split()[2]
    newest: dict[str, str] = {}
    for mid in there:
        owner, _, name = mid.partition("/")
        newest[owner] = max(newest.get(owner, ""), name[:11])

    out, here = [], {m.id: m for m in read(root / APP)}
    kept = {folder.name for folder in owners(root / APP)}
    for mid, blob in sorted(there.items()):
        if mid not in here:
            if mid.partition("/")[0] in kept:
                out.append(f"{mid}: deleted or renamed; databases have it already")
        else:
            data = here[mid].path.read_bytes()
            if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != blob:  # noqa: S324 (git's own hash)
                out.append(f"{mid}: edited; databases that ran it won't run it again: write a new one")
    for mid, m in sorted(here.items()):
        if mid in there:
            continue
        if m.path.name[:11] <= newest.get(m.owner, ""):
            out.append(f"{mid}: dated before {m.owner}'s newest ({newest[m.owner]}): give it today's date")
        if (day := written_on(m.path.name)) and day > today:
            out.append(f"{mid}: dated in the future: every later one of {m.owner} would need a false date too")
    old = f"{APP}/db/migrations.py"
    before, now = _old_entries(git("show", f"{base}:{old}")), _old_entries((root / old).read_text(encoding="utf-8"))
    out += [f"{mid}: taken out of {old}; databases have it already" for mid in before if mid not in now]
    out += [f"{mid}: {old} takes no new entry; write <owner's folder>/migrations/<yyyymmdd>_<nn>_<what>.sql"
            for mid in now if mid not in before]
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    p.add_argument("--server", required=True, help="postgresql://user:password@host:port (no database)")
    p.add_argument("--base", default="", help="the previous release's commit (default: origin/master)")
    args = p.parse_args()
    server = args.server.rstrip("/")
    base = resolve_base(args.base)
    say(f"the migration files against {base[:12]}")
    failures = history_problems(base)
    print("\n".join(failures) or "no file on it was changed, and every new one is dated after its owner's newest", flush=True)
    asyncio.run(recreate(server, EMPTY, PREVIOUS, BY_MIGRATIONS))

    say(f"(a) an empty database: {EMPTY}")
    if release_migrate(f"{server}/{EMPTY}").returncode != 0:
        failures.append("(a) the release migration failed on an empty database")
    else:
        if not release_site(f"{server}/{EMPTY}"):
            failures.append("(a) the release's site documents steps failed on an empty database")
        again = release_migrate(f"{server}/{EMPTY}")
        if again.returncode != 0 or "Nothing pending" not in again.stdout:
            failures.append("(a) a second run did not find the database up to date")
        if rls_check(f"{server}/{EMPTY}").returncode != 0:
            failures.append("(a) TenantScoped tables without row-level security on a new database")

        say(f"(c) the same schema built migration by migration: {BY_MIGRATIONS}")
        diff = subprocess.run(
            [sys.executable, "-m", "app.db.schema_diff", "--models", f"{server}/{EMPTY}",
             "--migrations", f"{server}/{BY_MIGRATIONS}"],
            cwd=ROOT / "system" / "core" / "backend", text=True, check=False,
            env={**os.environ, "SECRET_KEY": os.environ.get("SECRET_KEY", "migration-check-" + "x" * 32),
                 "MIZAN_DB_APP_ROLE": "",
                 "DATABASE_URL": f"{server}/{BY_MIGRATIONS}".replace("postgresql://", "postgresql+asyncpg://", 1)})
        if diff.returncode != 0:
            failures.append("(c) the migrations and the models build different schemas (above)")

    say(f"(b) the previous release's database: {PREVIOUS}, built by {base[:12]}")
    with tempfile.TemporaryDirectory(prefix="mizan-previous-") as tmp:
        previous = Path(tmp) / "previous"
        subprocess.run(["git", "worktree", "add", "--detach", str(previous), base], cwd=ROOT, check=True,
                       capture_output=True)
        try:
            build = subprocess.run(
                [sys.executable, "-c", BUILD_PREVIOUS], cwd=previous, text=True, check=False,
                env={**os.environ, "PREVIOUS_ROOT": str(previous),
                     "PYTHONPATH": str(previous / "system" / "core" / "backend"),
                     "DATABASE_URL": f"{server}/{PREVIOUS}".replace("postgresql://", "postgresql+asyncpg://", 1),
                     "SECRET_KEY": os.environ.get("SECRET_KEY", "migration-check-" + "x" * 32),
                     "MIZAN_DB_APP_ROLE": ""})
            if build.returncode != 0:
                failures.append(f"(b) {base[:12]} could not build its own database (exit {build.returncode})")
            elif release_migrate(f"{server}/{PREVIOUS}").returncode != 0:
                failures.append("(b) the release migration failed on the previous release's database")
            elif rls_check(f"{server}/{PREVIOUS}").returncode != 0:
                failures.append("(b) TenantScoped tables without row-level security after the upgrade")
            elif not release_site(f"{server}/{PREVIOUS}"):
                failures.append("(b) the release's site documents steps failed on the previous release's database")
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", str(previous)], cwd=ROOT, check=False)

    print(flush=True)
    for f in failures:
        print(f"✘ {f}", file=sys.stderr)
    if not failures:
        print("✔ The release migration and its site steps run cleanly on an empty database and on the previous "
              "release's, the migrations build the schema the models do, and every TenantScoped table has "
              "row-level security.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
