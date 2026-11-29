"""WASM sandbox step 4, SDK side: packages carry code/module.wasm, the hash is checked, and
`mizan build-wasm` compiles, stamps and validates."""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from mizan_sdk.package import module_files, problems
from mizan_sdk.wasm_build import BuildError, build_wasm

WASM = b"\x00asm\x01\x00\x00\x00"  # the smallest module the ABI accepts (header only)


def module_folder(tmp_path: Path, sha: str | None = None) -> Path:
    folder = tmp_path / "acme.coded"
    (folder / "code").mkdir(parents=True)
    (folder / "code" / "module.wasm").write_bytes(WASM)
    (folder / "code" / "Cargo.toml").write_text('[package]\nname = "coded"\n', encoding="utf-8")
    manifest = {
        "id": "acme.coded", "name": "م", "name_en": "Coded", "version": "0.1.0",
        "kind": "community", "icon": "Blocks", "description": "d", "entities": [],
        "permissions": [{"id": "acme.coded.use", "name": "م", "name_en": "Use"}],
        "scopes": [],
        "code": {"abi": 1, "entry": ["go"], "sha256": sha or hashlib.sha256(WASM).hexdigest()},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def test_module_files_carries_the_wasm_binary(tmp_path):
    files = module_files(module_folder(tmp_path))
    assert files["code/module.wasm"] == WASM


def test_a_matching_hash_passes(tmp_path):
    assert problems(module_files(module_folder(tmp_path))) == []


def test_a_wrong_hash_is_refused(tmp_path):
    found = problems(module_files(module_folder(tmp_path, sha="0" * 64)))
    assert any("sha256" in f for f in found)


def test_a_wasm_file_without_a_code_block_is_refused(tmp_path):
    folder = module_folder(tmp_path)
    manifest = json.loads((folder / "manifest.json").read_text())
    del manifest["code"]
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert any("code" in f for f in problems(module_files(folder)))


def fake_cargo(target_dir: Path, name: str):
    def run(cmd, cwd, capture_output, text):
        out = target_dir / "wasm32-unknown-unknown" / "release"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{name}.wasm").write_bytes(WASM)
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return run


def test_build_wasm_compiles_stamps_and_validates(tmp_path):
    folder = module_folder(tmp_path, sha="0" * 64)
    wasm, digest = build_wasm(folder, run=fake_cargo(folder / "code" / "target", "coded"))
    assert digest == hashlib.sha256(WASM).hexdigest()
    manifest = json.loads((folder / "manifest.json").read_text())
    assert manifest["code"]["sha256"] == digest and manifest["code"]["abi"] == 1
    assert problems(module_files(folder)) == []


def test_build_wasm_fails_cleanly_without_a_crate(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(BuildError, match="Cargo.toml"):
        build_wasm(tmp_path / "empty", run=fake_cargo(tmp_path, "x"))


def test_build_wasm_reports_a_failed_compile(tmp_path):
    folder = module_folder(tmp_path)

    def failing(cmd, cwd, capture_output, text):
        return subprocess.CompletedProcess(cmd, 101, "", "error: cannot find macro")

    with pytest.raises(BuildError, match="cargo build failed"):
        build_wasm(folder, run=failing)
