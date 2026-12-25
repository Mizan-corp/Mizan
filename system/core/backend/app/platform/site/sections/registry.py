"""The section registry: every section type, read from its folder (ADR-021 D3).

Platform types live in `site/sections/<type>/`; a module's types in
`<module folder>/site/sections/<type>/` and are offered only while that module is active in the
workspace. A folder holds `section.py` (SECTION = SectionType(...)), one `<variant>.html` Jinja
template per current variant, optional `section.css` and `<variant>.css`, `presets/*.json` and
`fixtures/v<version>.json`. A type that fails its declaration checks is left out and reported in
`errors`, the way the module registry reports a broken manifest; the tests fail on any entry.
"""
from __future__ import annotations

import importlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .declare import SectionType, declaration_problems

SECTIONS_DIR = Path(__file__).resolve().parent


@dataclass
class Registry:
    types: dict[str, SectionType] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def available(self, active_modules: Iterable[str] | None = ()) -> dict[str, SectionType]:
        """The types a workspace may use: the platform's, and those of its active modules."""
        active = set(active_modules or ())
        return {k: t for k, t in self.types.items() if t.module is None or t.module in active}


def _folders() -> list[tuple[str | None, str, Path]]:
    """(module id or None, dotted package, folder) of every type folder, platform first."""
    found = [(None, f"{__package__}.{d.name}", d) for d in sorted(SECTIONS_DIR.iterdir())
             if d.is_dir() and (d / "section.py").exists()]
    from app.framework.loader import APP_DIR, module_dirs

    for module_id, folder in sorted(module_dirs().items()):
        root = folder / "site" / "sections"
        if not root.is_dir():
            continue
        for d in sorted(root.iterdir()):
            if d.is_dir() and (d / "section.py").exists():
                found.append((module_id, "app." + ".".join(d.relative_to(APP_DIR).parts), d))
    return found


def _json_files(folder: Path) -> list[tuple[str, dict]]:
    if not folder.is_dir():
        return []
    return [(f.stem, json.loads(f.read_text(encoding="utf-8"))) for f in sorted(folder.glob("*.json"))]


def load(folders: list[tuple[str | None, str, Path]] | None = None) -> Registry:
    reg = Registry()
    for module_id, dotted, folder in (folders if folders is not None else _folders()):
        try:
            t = importlib.import_module(f"{dotted}.section").SECTION
        except Exception as err:  # one broken type must not hide the others
            reg.errors.append(f"{dotted}: cannot load section.py ({type(err).__name__}: {err})")
            continue
        problems = declaration_problems(t, folder.name)
        if not problems and t.id in reg.types:
            problems = [f"section type {t.id!r}: declared twice ({dotted})"]
        try:
            presets = _json_files(folder / "presets")
            fixtures = {}
            for stem, data in _json_files(folder / "fixtures"):
                if not (stem.startswith("v") and stem[1:].isdigit()):
                    problems.append(f"{dotted}: fixture {stem}.json must be named v<version>.json")
                else:
                    fixtures[int(stem[1:])] = data
        except (OSError, ValueError) as err:
            problems.append(f"{dotted}: cannot read presets or fixtures ({err})")
            presets, fixtures = [], {}
        if not problems:
            # The assembler draws every current variant; a missing template is a broken type.
            problems += [f"{dotted}: variant {v.id!r} has no template {v.id}.html"
                         for v in t.live_variants if not (folder / f"{v.id}.html").is_file()]
        if problems:
            reg.errors += problems
            continue
        t.module = module_id
        t.presets = [{"id": stem, **data} for stem, data in presets]
        t.fixtures = fixtures
        t.folder = folder
        reg.types[t.id] = t
    return reg


@lru_cache(maxsize=1)
def registry() -> Registry:
    """Read once per process; section types change only with a release."""
    return load()
