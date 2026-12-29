"""The files a public page loads from its own host under /_m/ (ADR-021 D10, PLAN M1-13).

- **The runtime's modules** (system/site-runtime, TypeScript built into ES modules):
  `/_m/<hash>/<module>.js`, the hash taken from the runtime's sources (`src/`, `package.json`,
  `tsconfig.json`, `build.mjs`), which decide the built bytes. A page loads `core.js`; core loads
  the other modules the page names in `data-mz-runtime`.
- **The page styles**: `/_m/<hash>/base.css` from `sections/_base.css`, and one file per section
  type from its `section.css` and its variants' files, each hash taken from the file's own bytes.

An address never changes what it holds, so browsers and Cloudflare keep the files for a year.
nginx serves them in production from the layout `publish` writes into the web image
(deploy/server/Dockerfile.web, storefront-hosts.sh). The website API serves them in development,
and serves the styles whenever nginx does not hold them, as while a release swaps the images
(website_api/routers/public_runtime.py).

Standard library only: the web image runs this file on its own to lay the files out
(`python runtime_files.py publish <out>`).
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import sys
from functools import lru_cache
from pathlib import Path

PREFIX = "/_m/"
_HERE = Path(__file__).resolve().parent
APP_DIR = _HERE.parents[1]
BASE_CSS = [_HERE / "sections" / name for name in ("_base.css", "_overlay.css", "_forms.css", "_motion.css", "_nav.css")]
# What decides the built modules' bytes, besides everything under src/.
_BUILD_INPUTS = ("build.mjs", "package.json", "tsconfig.json")

log = logging.getLogger(__name__)


def runtime_dir() -> Path:
    """system/site-runtime: MIZAN_SITE_RUNTIME where the kernel is copied apart from it (the API
    images), else beside the kernel in the repo."""
    configured = os.environ.get("MIZAN_SITE_RUNTIME")
    if configured:
        return Path(configured)
    parents = _HERE.parents  # site, platform, app, backend, core, system
    return parents[4] / "site-runtime" if len(parents) > 4 else _HERE / "site-runtime"


def _digest(parts: list[tuple[str, bytes]]) -> str:
    h = hashlib.sha256()
    for name, data in parts:
        h.update(name.encode() + b"\0" + data + b"\0")
    return h.hexdigest()[:16]


@lru_cache(maxsize=1)
def runtime() -> tuple[str, tuple[str, ...]] | None:
    """(hash, module names) of the runtime's sources: one module per file in src/modules/. None
    when the sources are not here; pages then load no script and still work."""
    root = runtime_dir()
    modules = tuple(sorted(p.stem for p in (root / "src" / "modules").glob("*.ts")))
    if not modules:
        log.warning("no public runtime sources in %s: pages are served without the runtime", root)
        return None
    files = [root / name for name in _BUILD_INPUTS] + [p for p in (root / "src").rglob("*") if p.is_file()]
    parts = sorted((p.relative_to(root).as_posix(), p.read_bytes()) for p in files if p.is_file())
    return _digest(parts), modules


def module_url(name: str) -> str | None:
    found = runtime()
    return f"{PREFIX}{found[0]}/{name}.js" if found and name in found[1] else None


# Only some visitors get it (core decides in the browser), so no page fetches it ahead.
_NOT_AHEAD = {"smooth-scroll"}


def scripts(wanted=()) -> str:
    """The tags that start the runtime: core as a module script, and a preload for each other
    module the page names that the runtime holds (core imports them). Empty without a runtime."""
    core = module_url("core")
    if core is None:
        return ""
    tags = [f'<script type="module" src="{core}"></script>']
    for name in sorted(set(wanted) - {"core"} - _NOT_AHEAD):
        url = module_url(name)
        if url:
            tags.append(f'<link rel="modulepreload" href="{url}">')
    return "\n".join(tags) + "\n"


def _type_folders() -> list[Path]:
    """Every section type's folder: the platform's and the modules' (`<folder>/site/sections/`). Told by its
    variants' templates, which every type has: an on-site server holds no .py files (framework/loader.code_in)."""
    return sorted({p.parent for p in APP_DIR.glob("**/site/sections/*/*.html") if not p.parent.name.startswith("_")},
                  key=lambda p: p.name)


@lru_cache(maxsize=1)
def stylesheets() -> dict[str, tuple[str, bytes]]:
    """name -> (hash, bytes): `base`, `theme-<id>` for each site theme (themes.py), and each section
    type by its folder's name (the type's own `section.css`, then its variants' files)."""
    from app.platform.site import themes  # absolute: the web image runs this file on its own

    out: dict[str, tuple[str, bytes]] = {}

    def put(name: str, text: str) -> None:
        data = (text.strip() + "\n").encode()
        out[name] = (_digest([(f"{name}.css", data)]), data)

    def add(name: str, files: list[Path]) -> None:
        texts = [t for t in (f.read_text(encoding="utf-8").strip() for f in files if f.is_file()) if t]
        if texts:
            put(name, "\n".join(texts))

    add("base", BASE_CSS)
    for theme_id, theme in themes.themes().items():
        put(f"theme-{theme_id}", themes.stylesheet(theme))
    for folder in _type_folders():
        own = folder / "section.css"
        add(folder.name, [own] + sorted(p for p in folder.glob("*.css") if p != own))
    return out


def stylesheet_url(name: str) -> str | None:
    found = stylesheets().get(name)
    return f"{PREFIX}{found[0]}/{name}.css" if found else None


def lookup(version: str, name: str) -> tuple[bytes, str, bool] | None:
    """(bytes, media type, whether they are exactly what the address names) for
    /_m/<version>/<name>, or None. A module is read from the runtime's dist/ (development): built
    on this machine, it may predate a change to the sources, so it is never cached."""
    if name.endswith(".css"):
        found = stylesheets().get(name[:-4])
        if found and found[0] == version:
            return found[1], "text/css; charset=utf-8", True
        return None
    if name.endswith(".js"):
        found = runtime()
        if found and found[0] == version and name[:-3] in found[1]:
            built = runtime_dir() / "dist" / name
            if built.is_file():
                return built.read_bytes(), "text/javascript; charset=utf-8", False
    return None


def publish(out: Path, built: Path | None = None) -> list[str]:
    """Writes every /_m/ file under `out` (`out/_m/<hash>/<file>`), the modules from `built` (the
    runtime's dist/). Fails when the runtime's sources are missing or a module was not built."""
    found = runtime()
    if found is None:
        raise RuntimeError(f"no public runtime sources in {runtime_dir()}")
    version, modules = found
    built = built if built is not None else runtime_dir() / "dist"
    written = []
    for name in modules:
        source = built / f"{name}.js"
        if not source.is_file():
            raise RuntimeError(f"{source} is missing: build the runtime first (npm run build -w system/site-runtime)")
        target = out / "_m" / version / f"{name}.js"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        written.append(f"{PREFIX}{version}/{name}.js")
    for name, (digest, data) in stylesheets().items():
        target = out / "_m" / digest / f"{name}.css"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        written.append(f"{PREFIX}{digest}/{name}.css")
    return written


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "publish":
        raise SystemExit("usage: runtime_files.py publish <out>")
    sys.path.insert(0, str(APP_DIR.parent))
    for path in publish(Path(sys.argv[2])):
        print(path)
