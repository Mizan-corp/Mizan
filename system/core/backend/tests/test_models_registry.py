"""Every model is on Base.metadata, and no list names a module (ADR-022 D13)."""
import os
import re
import subprocess
import sys

from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@127.0.0.1/x")
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production-32ch")

from app.framework import loader  # noqa: E402
from app.models import registry  # noqa: E402

APP = loader.APP_DIR


def test_every_model_in_the_source_is_registered():
    """In a process of its own: here other tests have imported models already."""
    code = ("from app.models.registry import load_all_models; load_all_models(); from app.db.base import Base; "
            "print(*Base.metadata.tables)")
    out = subprocess.run([sys.executable, "-c", code], cwd=APP.parent, env={**os.environ, "PYTHONPATH": str(APP.parent)},
                         capture_output=True, text=True, check=True).stdout
    registered = set(out.split())
    written = {table: f for f in APP.rglob("*.py") for table in
               re.findall(r"^\s+__tablename__\s*(?::[^=\n]+)?=\s*[\"'](\w+)", f.read_text(encoding="utf-8"), re.M)}
    assert len(written) > 100, "this test is looking in the wrong place"
    missing = {table: str(f.relative_to(APP)) for table, f in written.items() if table not in registered}
    assert not missing, f"their owner has them outside models.py and models/: {missing}"


def test_the_core_names_no_module_s_models():
    assert not re.findall(r"app\.(?:activities|integrations)\.[\w.]+", Path(registry.__file__).read_text(encoding="utf-8"))


def test_models_are_found_in_a_file_and_in_every_file_of_a_folder():
    folders = {f.parent.name: f.parent for f in loader.manifest_files()}
    repairs, sales = folders["repairs"], folders["sales"]
    assert loader.files_in(repairs, "models") == ["app.activities.general.modules.repairs.models"]
    assert "app.activities.general.modules.sales.models.sale" in loader.files_in(sales, "models")
    assert loader.files_in(repairs, "no_such_file") == [] == loader.files_in(Path("/tmp"), "models")
