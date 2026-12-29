"""installer/build.py: the build stops when the app links to a page that isn't in it."""
import importlib.util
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
