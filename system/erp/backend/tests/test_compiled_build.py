"""The app finds its modules' code without their .py files.

The on-site server is a compiled program: module manifests, templates and SQL lie on its disk, the Python
sources don't (installer/server/mizan-server.spec). Version 1.0.2 looked for `router.py` on the disk, found
none, and ran healthy with no products, no sales and no till. The built server itself is compared with the
checkout in installer/ci_smoke.py; here the same lookups run with every .py file hidden from them.
"""
import os
import re
from pathlib import Path

import pytest

from app.framework import composition, events, hooks, loader, messages, questions, samples, settings, shape, tracking, variants
from app.framework.loader import APP_DIR, ModuleRegistry
from app.models.registry import model_files
from app.platform.site import runtime_files
from app.platform.site.sections.registry import load as load_section_types
from system_api import router as system_api_router


def _found() -> dict:
    modules = ModuleRegistry()
    modules.discover_modules()
    types = load_section_types()
    return {
        "routers": sorted(modules.get_routers()),
        "listeners": sorted((event, module) for event, found in events._listeners.__wrapped__().items() for module, _ in found),
        "hooks": sorted((module, variant) for module, all_ in variants.all_variants().items() for variant in all_
                        if hooks._hooks_module(module, variant)),
        "tracking": [module for module, _ in tracking._sources.__wrapped__()],
        "messages": [module for module, _ in messages._sources.__wrapped__()],
        "samples": list(samples.modules.__wrapped__()),
        "answers": sorted(questions._answers.__wrapped__()),
        "settings": [owner.id for owner in settings.owners.__wrapped__() if owner.code()],
        "open_work": list(composition.unfinished()),
        "switching": list(shape.switching.__wrapped__()),
        "sections": sorted(types.types),
        "models": model_files(),
        "styles": sorted(runtime_files.stylesheets.__wrapped__()),
        "errors": [*modules.errors, *types.errors],
    }


def _hides(real):
    """`real`, a question about one path, answering no for a .py file."""
    return lambda path, *a, **k: not str(path).endswith(".py") and real(path, *a, **k)


def _skips(real):
    """`real`, a listing of a folder, without its .py files."""
    return lambda path, *a, **k: (p for p in real(path, *a, **k) if p.suffix != ".py")


@pytest.fixture
def no_sources(monkeypatch):
    """No .py file can be seen by looking at the disk; Python's own imports still work."""
    for owner, name in ((Path, "exists"), (Path, "is_file"), (os.path, "exists"), (os.path, "isfile")):
        monkeypatch.setattr(owner, name, _hides(getattr(owner, name)))
    for name in ("glob", "rglob", "iterdir"):
        monkeypatch.setattr(Path, name, _skips(getattr(Path, name)))


def test_a_build_without_sources_has_everything_the_checkout_has(no_sources, monkeypatch):
    without = _found()
    monkeypatch.undo()
    checkout = _found()
    for what, expected in checkout.items():
        assert without[what] == expected, what
        assert expected or what == "errors", f"the checkout has no {what}: this test is looking in the wrong place"


def test_nothing_looks_for_a_python_file_on_the_disk():
    """1.0.3 had no customer messages, no sample records and no settings of the printer's: each new lookup asked
    the disk again. Ask `loader.code_in`. Only the tool that writes a new module works on the sources."""
    asks = re.compile(r"""/ f?["'][^"']*\.py["']|glob\(f?["'][^"']*\.py["']""")
    found = {str(f.relative_to(APP_DIR)) for f in APP_DIR.rglob("*.py") if asks.search(f.read_text(encoding="utf-8"))}
    assert found == {"framework/scaffold.py"}


def test_a_build_with_manifests_and_no_module_routes_refuses_to_start(monkeypatch):
    monkeypatch.setattr(loader.registry, "get_routers", lambda: {})
    with pytest.raises(RuntimeError, match="missing the modules' code"):
        system_api_router.api_routers()


def test_code_in_tells_a_module_s_code_from_a_folder_without_any(tmp_path):
    inventory = loader.module_dirs()["inventory"]
    assert loader.code_in(inventory, "router") == "app." + ".".join(inventory.relative_to(APP_DIR).parts) + ".router"
    assert loader.code_in(inventory, "no_such_file") is None
    assert loader.code_in(inventory, "templates") is None, "a folder of files has nothing to run"
    assert loader.code_in(APP_DIR / "no" / "such" / "folder", "router") is None
    (tmp_path / "router.py").write_text("router = None\n")
    assert loader.code_in(tmp_path, "router") is None, "a package outside app/ declares, it runs no code"
