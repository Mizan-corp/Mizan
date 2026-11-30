"""`mizan build-wasm`: compile a module's Rust crate to code/module.wasm, hash it, and write the
hash into the manifest's "code" block (docs/wasm-sandbox-design.md, step 4). Packaging and
signing stay with `mizan package`; Mizan re-validates the ABI and the hash on upload."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

from mizan_sdk.wasm_abi import ABI, CODE_FILE, wasm_problems


class BuildError(Exception):
    pass


def _crate_name(code_dir: Path) -> str:
    cargo = code_dir / "Cargo.toml"
    if not cargo.exists():
        raise BuildError(f"no Rust crate at {code_dir} (expected {code_dir}/Cargo.toml)")
    match = re.search(r'(?m)^name\s*=\s*"([^"]+)"', cargo.read_text(encoding="utf-8"))
    if not match:
        raise BuildError(f"{code_dir}/Cargo.toml has no package name")
    return match.group(1).replace("-", "_")


def build_wasm(folder: Path, run=subprocess.run) -> tuple[Path, str]:
    """Compile <folder>/code, land the binary at code/module.wasm, stamp the manifest's
    code.sha256, and return (wasm path, hash). `run` is injectable for tests."""
    code_dir = folder / "code"
    name = _crate_name(code_dir)
    if shutil.which("cargo") is None and run is subprocess.run:
        raise BuildError("Rust isn't installed (no `cargo` on PATH). Get it from https://rustup.rs "
                         "and add the target: rustup target add wasm32-unknown-unknown")
    built = code_dir / "target" / "wasm32-unknown-unknown" / "release" / f"{name}.wasm"
    result = run(["cargo", "build", "--release", "--target", "wasm32-unknown-unknown"],
                 cwd=code_dir, capture_output=True, text=True)
    if result.returncode != 0:
        raise BuildError(f"cargo build failed:\n{result.stderr.strip()[-800:]}")
    if not built.exists():
        raise BuildError(f"cargo succeeded but {built} wasn't produced")
    wasm = folder / CODE_FILE
    shutil.copyfile(built, wasm)
    digest = hashlib.sha256(wasm.read_bytes()).hexdigest()

    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    code = manifest.get("code")
    if not isinstance(code, dict):
        raise BuildError('manifest.json needs a "code" block, e.g. '
                         '"code": {"abi": 1, "entry": ["on_event"]} — see examples/wasm-hello')
    code["abi"], code["sha256"] = ABI, digest
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    problems = wasm_problems(code, wasm.read_bytes())
    if problems:
        raise BuildError("the compiled module doesn't meet ABI v1: " + "; ".join(problems[:6]))
    return wasm, digest
