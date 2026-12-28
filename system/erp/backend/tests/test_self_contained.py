"""A module carries everything of its own (ADR-022 D9, D12).

A copy of the system gets a scratch module with one of everything (`scratch_module.py`), uses it and loses
it again. Nothing outside the module's folder may change, and what the core can't take from that folder yet
is `module_points` in `structure_baseline.json`, a list that only shrinks. The checkout is never touched.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests import scratch_module
from tests import structure_rules as rules

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")

REPO = Path(__file__).resolve().parents[4]
CODE = ("system/core/backend/app", "system/erp/backend")
SCREENS = "system/erp/frontend/src/activities/general/modules"
FOLDERS = (f"{CODE[0]}/activities/general/modules/{scratch_module.ID}", f"{SCREENS}/{scratch_module.ID}")


def _files(root: Path) -> dict[str, str]:
    """Every file of the copy and its contents' hash; not what Python or a running server leaves behind."""
    return {rel: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(root.rglob("*")) if f.is_file()
            and "__pycache__" not in (rel := f.relative_to(root).as_posix()) and "/uploads/" not in rel}


@pytest.fixture(scope="module")
def trial(tmp_path_factory):
    copy = tmp_path_factory.mktemp("system")
    leave_out = shutil.ignore_patterns("__pycache__", "tests", "uploads", ".venv", "*.log")
    for part in CODE:
        shutil.copytree(REPO / part, copy / part, ignore=leave_out)
    (copy / "docs").mkdir()
    shutil.copy(REPO / "docs/MODULE_CATALOG.md", copy / "docs")
    (copy / SCREENS).mkdir(parents=True)

    def run(step: str) -> dict:
        env = {**os.environ, "PYTHONPATH": f"{copy / CODE[0]}/..{os.pathsep}{copy / CODE[1]}", "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run([sys.executable, scratch_module.__file__, step], cwd=copy / CODE[1], env=env,
                              capture_output=True, text=True, timeout=300)
        lines = [line for line in done.stdout.splitlines() if line.startswith("ANSWER ")]
        assert done.returncode == 0 and lines, f"{step}: {done.stderr[-3000:]}"
        return json.loads(lines[-1].removeprefix("ANSWER "))

    before = _files(copy)
    run("write")
    answers = run("use")
    after = _files(copy)
    for folder in FOLDERS:
        assert (copy / folder / ("manifest.json" if folder.startswith(CODE[0]) else "index.ts")).is_file(), folder
        shutil.rmtree(copy / folder)
    return {"before": before, "answers": answers, "after": after, "boot": run("boot"), "left": _files(copy)}


def test_it_changes_nothing_outside_its_folder(trial):
    outside = {f: h for f, h in trial["after"].items() if not f.startswith(FOLDERS)}
    assert outside == trial["before"]


def test_nothing_new_needs_the_core(trial):
    known = rules.load()["module_points"]
    new = {point: why for point, why in trial["answers"].items() if why is not True and point not in known}
    assert not new, "a module got these from its own folder before (ADR-022 D10):\n" + json.dumps(new, indent=1, ensure_ascii=False)


def test_what_works_leaves_the_list(trial):
    works = [point for point in rules.load()["module_points"] if trial["answers"].get(point) in (True, None)]
    assert not works, f"take these off `module_points` in {rules.BASELINE.name}: {works}"


def test_without_its_folder_it_is_gone(trial):
    assert trial["left"] == trial["before"]
    assert trial["boot"]["errors"] == [] and trial["boot"]["left"] == []
