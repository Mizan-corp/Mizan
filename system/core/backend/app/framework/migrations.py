"""Each module's and platform part's own migrations (ADR-022 D11).

A migration is a file in its owner's folder, `migrations/<yyyymmdd>_<nn>_<what>.sql`, recorded in
schema_migrations as `<owner>/<file name>`; the owner is the folder's name. app/db/migrations.py adds them
after its own list, which is history and takes no new entry, so MIGRATIONS stays the whole ordered list.

They run by date and number, and only on a tie a dependency's before its dependants': a new install then
runs them in the order the shops that were there already did.

One that needs Python is a file holding a single line, `python:<module>:<function>`, naming a function in
its owner's folder (`async def fn(db)`). There are no .py migrations: the on-site server ships compiled code
without its .py files, and would never find one.

What is refused is in `problems` (a test, and the runner before it starts) and, against master, in
scripts/check_migrations.py. Standard library only, but for `table_owners`: manage.py reads MIGRATIONS
without the backend's packages.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
NAME = re.compile(r"(\d{8})_(\d{2})_[a-z0-9_]+\.sql")
PYTHON = re.compile(r"python:(app\.[\w.]+):\w+")
CORE = "core"  # platform/core: the owner of what belongs to no module and no other platform part

_COMMENTS = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
_TABLE = r'(?:IF (?:NOT )?EXISTS )?(?:ONLY )?(?:public\.)?"?(\w+)'
_TOUCHES = re.compile(
    rf"\b(?:CREATE (?:UNLOGGED )?TABLE|ALTER TABLE|DROP TABLE) {_TABLE}"
    rf'|\bCREATE (?:UNIQUE )?INDEX (?:CONCURRENTLY )?(?:IF NOT EXISTS )?(?:"?\w+"? )?ON {_TABLE}'
    rf'|\b(?:CREATE|ALTER|DROP) POLICY (?:IF EXISTS )?"?\w+"? ON {_TABLE}'
    rf"|\bCREATE (?:OR REPLACE )?(?:CONSTRAINT )?TRIGGER \w+ [^;]*? ON {_TABLE}", re.I)


@dataclass(frozen=True)
class Migration:
    owner: str
    path: Path
    sql: str

    @property
    def id(self) -> str:
        return f"{self.owner}/{self.path.name}"

    @property
    def when(self) -> tuple[str, str]:
        """(date, number), as written: both have a fixed width, so they sort as text."""
        return self.path.name[:8], self.path.name[9:11]


def owners(app: Path = APP_DIR) -> list[Path]:
    """Every folder that may hold a `migrations/`: the platform's parts, the connectors and the modules."""
    return [d for pattern in ("platform/*", "integrations/*", "activities/*/modules/*") for d in sorted(app.glob(pattern))
            if d.is_dir() and not d.name.startswith(("_", "."))]


def _files(folder: Path) -> list[Path]:
    root = folder / "migrations"
    if not root.is_dir():
        return []
    return sorted(f for f in root.iterdir() if f.name not in ("README.md", "__pycache__") and not f.name.startswith("."))


def read(app: Path = APP_DIR) -> list[Migration]:
    """The migrations whose name has the right form, in no particular order."""
    return [Migration(folder.name, f, f.read_text(encoding="utf-8").strip())
            for folder in owners(app) for f in _files(folder) if NAME.fullmatch(f.name)]


def _depths(app: Path) -> dict[str, int]:
    """How far each owner is from depending on nothing. The platform's parts are under every module."""
    folders = {d.name: d for d in owners(app)}
    depths: dict[str, int] = {}

    def depth(owner: str, above: tuple[str, ...] = ()) -> int:
        folder = folders.get(owner)
        if folder is None or owner in above:  # an unknown dependency or a circle: the registry's tests report both
            return 0
        if owner not in depths:
            manifest = folder / "manifest.json"
            needs = json.loads(manifest.read_text(encoding="utf-8")).get("dependencies", []) if manifest.is_file() else []
            least = 0 if folder.parent == app / "platform" else 1
            depths[owner] = max([least, *(depth(n, (*above, owner)) + 1 for n in needs)])
        return depths[owner]

    for name in folders:
        depth(name)
    return depths


def module_migrations(app: Path = APP_DIR) -> list[tuple[str, str]]:
    """Every owner's migrations as (id, SQL), in the order they run."""
    found = read(app)
    if not found:
        return []
    depths = _depths(app)
    return [(m.id, m.sql) for m in sorted(found, key=lambda m: (*m.when, depths[m.owner], m.owner))]


def written_on(name: str) -> date | None:
    """The date in a migration's file name, or None when it isn't one."""
    try:
        return datetime.strptime(name[:8], "%Y%m%d").date()
    except ValueError:
        return None


def owner_of(dotted: str) -> str:
    """The owner of the code in a Python module of the app: `app.activities.general.modules.sales.models`
    is of `sales`, `app.platform.auth.models` of `auth`, and anything of the framework of `core`."""
    parts = dotted.split(".")
    if parts[1:2] == ["activities"] and parts[3:4] == ["modules"] and len(parts) > 4:
        return parts[4]
    if parts[1:2] in (["platform"], ["integrations"]) and len(parts) > 2:
        return parts[2]
    return CORE


@lru_cache(maxsize=1)
def table_owners() -> dict[str, str]:
    """Table → its owner, from the models."""
    from app.db.base import Base
    from app.models.registry import load_all_models

    load_all_models()
    return {m.local_table.name: owner_of(m.class_.__module__) for m in Base.registry.mappers}


def tables_touched(sql: str) -> set[str]:
    """The tables a migration creates, alters or drops, or gives an index, a policy or a trigger."""
    plain = " ".join(_COMMENTS.sub(" ", sql).split())
    return {name.lower() for found in _TOUCHES.findall(plain) for name in found if name}


def problems(tables: dict[str, str], app: Path = APP_DIR) -> list[str]:
    """What is wrong with the migration files of this checkout; `tables` is `table_owners()`."""
    out, seen_owners = [], {}
    for folder in owners(app):
        at = folder.relative_to(app).as_posix()
        files = _files(folder)
        if not files:
            continue
        if folder.name in seen_owners:
            out.append(f"{at}: {seen_owners[folder.name]} has the same name, and both have migrations")
        seen_owners[folder.name] = at
        numbers: dict[str, str] = {}
        for f in files:
            if not NAME.fullmatch(f.name) or written_on(f.name) is None:
                out.append(f"{at}/migrations/{f.name}: a migration is named <yyyymmdd>_<nn>_<what>.sql, e.g. 20270115_01_cards.sql")
            elif f.name[:11] in numbers:
                out.append(f"{at}/migrations/{f.name}: {numbers[f.name[:11]]} has the same date and number")
            else:
                numbers[f.name[:11]] = f.name
    for m in read(app):
        where = f"{m.path.relative_to(app).as_posix()}"
        if re.search(r"^\s*python:", m.sql, re.M):
            named = PYTHON.fullmatch(m.sql)
            package = ".".join(("app", *m.path.parents[1].relative_to(app).parts)) + "."
            if not named:
                out.append(f"{where}: a migration in Python is a single line, python:<module>:<function>")
            elif not named[1].startswith(package):
                out.append(f"{where}: {named[1]} is outside its owner's folder ({package[:-1]})")
            continue
        for table in sorted(tables_touched(m.sql)):
            if tables.get(table, m.owner) != m.owner:
                out.append(f"{where}: {table} belongs to {tables[table]}, whose own migrations change it")
    return out
