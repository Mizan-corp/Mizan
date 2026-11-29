"""WASM sandbox, step 1 (docs/wasm-sandbox-design.md §2): the ABI v1 validator accepts a clean
compiled module and refuses forbidden constructs — non-host imports, a start function, shared
memory, threads, more than one memory, an oversized module, a hash that doesn't match. The wasm
binaries are assembled by hand here (header + the sections under test)."""
import hashlib
import json

import pytest

import main  # noqa: F401  (settings)
from app.framework import package as mzm
from app.framework.wasm_abi import code_problems, wasm_problems
from tests.test_community_packages import MANIFEST, developer, files


def leb(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def name(s: str) -> bytes:
    raw = s.encode()
    return leb(len(raw)) + raw


def section(section_id: int, payload: bytes) -> bytes:
    return bytes([section_id]) + leb(len(payload)) + payload


def import_func(module: str, field: str, kind: int = 0, mem_flags: int | None = None) -> bytes:
    desc = bytes([kind]) + (leb(mem_flags) + leb(1) + (leb(1) if mem_flags & 1 else b"") if mem_flags is not None else leb(0))
    return name(module) + name(field) + desc


def memory_section(count: int, flags: int = 0x00) -> bytes:
    return section(5, leb(count) + b"".join(leb(flags) + leb(1) + (leb(1) if flags & 1 else b"") for _ in range(count)))


def wasm(*sections: bytes) -> bytes:
    return b"\x00asm\x01\x00\x00\x00" + b"".join(sections)


def good_wasm() -> bytes:
    imp = section(2, leb(1) + import_func("mizan", "read_record"))
    exports = section(7, leb(1) + name("on_event") + b"\x00" + leb(0))
    funcs = section(3, leb(1) + leb(0))
    types = section(1, leb(1) + b"\x60\x00\x00")
    code = section(10, leb(1) + leb(2) + b"\x00\x0b")
    return wasm(types, imp, funcs, memory_section(1), exports, code)


def good_code(wasm_bytes: bytes) -> dict:
    return {"abi": 1, "entry": ["on_event"], "sha256": hashlib.sha256(wasm_bytes).hexdigest(),
            "limits": {"cpu_ms": 20, "memory_mb": 8}}


def test_a_clean_compiled_module_passes():
    w = good_wasm()
    assert wasm_problems(good_code(w), w) == []


def test_the_hash_must_match():
    w = good_wasm()
    assert any("sha256" in p for p in wasm_problems({**good_code(w), "sha256": "0" * 64}, w))


def test_only_host_function_imports_are_allowed():
    w = wasm(section(1, leb(1) + b"\x60\x00\x00"),
             section(2, leb(1) + import_func("wasi_snapshot_preview1", "fd_write")))
    assert any("wasi_snapshot_preview1.fd_write" in p for p in wasm_problems(good_code(w), w))
    w = wasm(section(1, leb(1) + b"\x60\x00\x00"),
             section(2, leb(1) + import_func("mizan", "http_get")))
    assert any("mizan.http_get" in p for p in wasm_problems(good_code(w), w))


def test_non_function_imports_are_refused():
    w = wasm(section(1, leb(1) + b"\x60\x00\x00"),
             section(2, leb(1) + import_func("mizan", "mem", kind=2, mem_flags=0x00)))
    problems = wasm_problems(good_code(w), w)
    assert any("not a memory" in p for p in problems)


def test_a_start_function_is_refused():
    w = good_wasm() + section(8, leb(0))
    assert any("start" in p for p in wasm_problems(good_code(w), w))


def test_shared_memory_and_threads_are_refused():
    w = wasm(memory_section(1, flags=0x03))
    assert any("shared memory" in p for p in wasm_problems(good_code(w), w))


def test_more_than_one_memory_is_refused():
    w = wasm(memory_section(2))
    assert any("one linear memory" in p for p in wasm_problems(good_code(w), w))


def test_an_oversized_module_is_refused():
    w = good_wasm()
    big = w + section(0, b"\x00" * (2 * 1024 * 1024))  # a custom section over the size limit
    assert any("limit" in p for p in wasm_problems(good_code(big), big))


def test_bad_magic_is_refused():
    assert wasm_problems(good_code(b"nope"), b"nope")


def test_a_truncated_module_is_refused():
    w = good_wasm()
    assert any("truncated" in p for p in wasm_problems(good_code(w), w[:-2]))


def test_limits_may_only_be_lowered():
    w = good_wasm()
    assert wasm_problems({**good_code(w), "limits": {"cpu_ms": 50}}, w) == []
    assert any("cpu_ms" in p for p in wasm_problems({**good_code(w), "limits": {"cpu_ms": 51}}, w))
    assert any("unknown limit" in p for p in wasm_problems({**good_code(w), "limits": {"fuel": 1}}, w))


def test_manifest_and_file_must_agree():
    w = good_wasm()
    assert code_problems({**MANIFEST}, {"manifest.json": b"{}"}) == []
    assert code_problems({**MANIFEST}, {"code/module.wasm": w})
    assert code_problems({**MANIFEST, "code": good_code(w)}, {"manifest.json": b"{}"})
    assert code_problems({**MANIFEST, "code": good_code(w)}, {"code/module.wasm": w, "code/extra.wasm": w})


def test_a_signed_package_with_code_verifies_and_a_swapped_binary_fails():
    w = good_wasm()
    content = {**files(), "code/module.wasm": w,
               "manifest.json": json.dumps({**MANIFEST, "code": good_code(w)}).encode()}
    raw, cert = developer()
    pkg = mzm.verify(mzm.build(content, raw, cert))
    assert pkg.manifest["code"]["abi"] == 1
    # A package whose wasm doesn't match the manifest hash never builds.
    bad = {**content, "manifest.json": json.dumps({**MANIFEST, "code": {**good_code(w), "sha256": "0" * 64}}).encode()}
    with pytest.raises(mzm.PackageError, match="sha256"):
        mzm.build(bad, raw, cert)
