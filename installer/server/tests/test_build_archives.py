"""The archives a release ships: the service, which runs as its own user, can open everything in them."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("installer_build", Path(__file__).resolve().parents[2] / "build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


@pytest.mark.parametrize("pack", [build.package_linux_run, lambda: build.package_payload_zip("linux")], ids=["run", "zip"])
def test_a_file_only_its_owner_can_open_stops_the_build(pack, tmp_path, monkeypatch):
    monkeypatch.setattr(build, "PAYLOAD", tmp_path / "payload")
    monkeypatch.setattr(build, "DIST", tmp_path / "dist")
    version, program = tmp_path / "payload/VERSION", tmp_path / "payload/server/mizan-server"
    program.parent.mkdir(parents=True)
    version.write_text("1.0.5\n")
    program.write_text("the program")
    version.chmod(0o644)
    program.chmod(0o755)
    assert pack().exists()

    version.chmod(0o600)
    with pytest.raises(SystemExit, match="1 file.* VERSION$"):
        pack()
    version.chmod(0o644)
    program.chmod(0o744)  # everyone reads it, only its owner starts it
    with pytest.raises(SystemExit, match="1 file.* server/mizan-server$"):
        pack()
