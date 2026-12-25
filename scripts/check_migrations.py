#!/usr/bin/env python3
"""Run the release's migration step on two databases; fail when it fails on either (SYSTEM-REVIEW R2).

    python scripts/check_migrations.py --server postgresql://postgres:postgres@localhost:5433 --base <commit>

The command under test is the one deploy/server/deploy.sh runs in a release:
`python manage.py db migrate --production --yes --no-backup` (app.db.migrate). It runs on:

  (a) an empty database, twice: the first run builds it from nothing (as a new install does), the
      second must find nothing pending;
  (b) the previous release's database: <commit> (the pull request's base) builds a database the way
      that release builds a new one (app.onprem.setup.build_schema, its own code from a worktree),
      then this checkout's migrations are applied on top.

  (c) the schema (a) built, the way a new install builds it (the models' tables first), against one
      built the way the server has it (each migration makes its own tables): app.db.schema_diff
      compares tables, columns, types, defaults, NOT NULL, indexes, unique, check and foreign-key
      constraints and row-level security. A difference not in its ALLOWED list fails.

Either run failing, a migration failing, a model column missing or a schema difference fails the
check. The Unit tests job (.github/workflows/ci.yml) runs it on every pull request. The databases
are created on --server (dropped first if they exist); the server's own databases are not touched.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EMPTY, PREVIOUS, BY_MIGRATIONS = "migrate_check_empty", "migrate_check_previous", "migrate_check_by_migrations"

BUILD_PREVIOUS = """
import asyncio, os, uuid
import app
assert os.path.realpath(app.__file__).startswith(os.path.realpath(os.environ["PREVIOUS_ROOT"])), app.__file__
from app.onprem.setup import build_schema
applied = asyncio.run(build_schema(uuid.uuid4(), "previous release"))
print(f"previous release: {len(applied)} migrations applied by its own code")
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


def resolve_base(base: str) -> str:
    """The commit to build the previous release from; fetched when the checkout is shallow."""
    if not base or set(base) == {"0"}:
        base = "origin/master"
        subprocess.run(["git", "fetch", "--no-tags", "--depth=1", "origin", "master:refs/remotes/origin/master"],
                       cwd=ROOT, check=True)
    elif subprocess.run(["git", "cat-file", "-e", f"{base}^{{commit}}"], cwd=ROOT, capture_output=True).returncode:
        subprocess.run(["git", "fetch", "--no-tags", "--depth=1", "origin", base], cwd=ROOT, check=True)
    return subprocess.run(["git", "rev-parse", base], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    p.add_argument("--server", required=True, help="postgresql://user:password@host:port (no database)")
    p.add_argument("--base", default="", help="the previous release's commit (default: origin/master)")
    args = p.parse_args()
    server = args.server.rstrip("/")
    asyncio.run(recreate(server, EMPTY, PREVIOUS, BY_MIGRATIONS))
    failures = []

    say(f"(a) an empty database: {EMPTY}")
    if release_migrate(f"{server}/{EMPTY}").returncode != 0:
        failures.append("(a) the release migration failed on an empty database")
    else:
        again = release_migrate(f"{server}/{EMPTY}")
        if again.returncode != 0 or "Nothing pending" not in again.stdout:
            failures.append("(a) a second run did not find the database up to date")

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

    base = resolve_base(args.base)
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
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", str(previous)], cwd=ROOT, check=False)

    print(flush=True)
    for f in failures:
        print(f"✘ {f}", file=sys.stderr)
    if not failures:
        print("✔ The release migration runs cleanly on an empty database and on the previous release's, "
              "and the migrations build the schema the models do.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
