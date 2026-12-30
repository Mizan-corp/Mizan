"""CI runs the ERP's suite and the browser flows in shares (.github/ci/shard.py): no file may be left out or run twice."""

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location("ci_shard", ROOT / ".github/ci/shard.py")
ci_shard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci_shard)

SUITES = [
    ("system/erp/backend/tests", ".github/workflows/ci.yml", r"shard\.py\"? tests \$\{\{ matrix\.part \}\} (\d+)", r"part: \[([\d, ]+), rest\]"),
    ("e2e/browser", ".github/workflows/ci-full.yml", r"shard\.py browser \$\{\{ matrix\.part \}\} (\d+)", r"part: \[([\d, ]+)\]"),
]


@pytest.mark.parametrize(("folder", "workflow", "asked", "listed"), SUITES)
def test_every_file_is_in_one_share_and_every_share_runs(folder, workflow, asked, listed):
    text = (ROOT / workflow).read_text(encoding="utf-8")
    count = int(re.search(asked, text).group(1))
    assert [int(n) for n in re.search(listed, text).group(1).split(",")] == list(range(1, count + 1))

    parts = ci_shard.shares(ROOT / folder, count)
    files = sorted(p.relative_to(ROOT / folder).as_posix() for p in (ROOT / folder).rglob("test_*.py"))
    assert sorted(name for part in parts for name in part) == files
    assert all(parts)
