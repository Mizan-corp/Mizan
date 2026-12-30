"""installer/build.py: the build stops when the app links to a page that isn't in it, and it builds on Windows too."""
import importlib.util
from collections import defaultdict
from pathlib import Path


def _build():
    spec = importlib.util.spec_from_file_location("installer_build", Path(__file__).resolve().parents[2] / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_page_the_app_links_to_and_the_build_lacks(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text('<script src="/assets/app.js"></script>', encoding="utf-8")
    (tmp_path / "assets/app.js").write_text('const a="/studio-preview.html";open(`/print/label.html?id=1`);fetch("/api/x.html5")', encoding="utf-8")
    pages = _build().missing_pages
    assert pages(tmp_path) == ["/print/label.html", "/studio-preview.html"]
    (tmp_path / "print").mkdir()
    for page in ("print/label.html", "studio-preview.html"):
        (tmp_path / page).write_text("", encoding="utf-8")
    assert pages(tmp_path) == []


def test_no_two_source_files_differ_only_in_capitals():
    """Windows opened `newPage.ts` for `./NewPage`, and the site's editor couldn't be built there (29 Dec 2026)."""
    repo, alike = Path(__file__).resolve().parents[3], defaultdict(set)
    for app in ("system/erp/frontend/src", "system/core/frontend/src"):
        for f in (repo / app).rglob("*"):
            if f.suffix in (".ts", ".tsx", ".js", ".jsx", ".mjs"):
                name = f.relative_to(repo).with_suffix("").as_posix()
                alike[name.lower()].add(name)
    assert alike, "no source files found"
    assert [sorted(names) for names in alike.values() if len(names) > 1] == []
