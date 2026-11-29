"""WASM sandbox, step 1: the ABI v1 validator (docs/wasm-sandbox-design.md). No execution yet.

A compiled community module is a .mzmo whose manifest carries
"code": {"abi": 1, "entry": [...], "sha256": "<hash of code/module.wasm>", "limits": {...}} and
whose files hold code/module.wasm. Only WASI-free core WebAssembly is accepted: the sole allowed
imports are the Mizan host functions, and start functions, shared memory, threads, more than one
memory and modules over the size limit are refused. The hash in the manifest must equal the
file's hash, so swapping the binary breaks the signature too (format 2 signs every file's hash).
"""
from __future__ import annotations

import hashlib
from typing import Any

ABI = 1
HOST_MODULE = "mizan"
HOST_FUNCTIONS = ("read_record", "query", "write_own", "emit", "log")
MAX_MODULE_BYTES = 2 * 1024 * 1024
WASM_HEADER = b"\x00asm\x01\x00\x00\x00"
CODE_FILE = "code/module.wasm"

# Default per-call limits (design §3); a manifest may ask for less, never more.
DEFAULT_LIMITS: dict[str, tuple[str, int]] = {
    "cpu_ms": ("CPU", 50),
    "memory_mb": ("memory", 16),
    "input_kb": ("input", 64),
    "output_kb": ("output", 256),
    "host_calls": ("host calls", 20),
}

_S_START = 8
_S_MEMORY = 5
_S_IMPORT = 2
_IMPORT_KINDS = ("function", "table", "memory", "global")


def _leb128(data: bytes, pos: int) -> tuple[int, int]:
    """(value, next pos) of an unsigned LEB128, or (-1, -1) when it doesn't parse."""
    result = shift = 0
    while pos < len(data) and shift < 35:
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7
    return -1, -1


def _name(data: bytes, pos: int) -> tuple[str | None, int]:
    length, pos = _leb128(data, pos)
    if length < 0 or pos + length > len(data):
        return None, -1
    try:
        return data[pos:pos + length].decode("utf-8"), pos + length
    except UnicodeDecodeError:
        return None, -1


def wasm_problems(code: dict[str, Any], wasm: bytes) -> list[str]:
    """What's wrong with a manifest's "code" block and its module.wasm; [] when it's fine."""
    p: list[str] = []
    if code.get("abi") != ABI:
        p.append(f"code.abi must be {ABI}")
    sha = code.get("sha256")
    if not isinstance(sha, str) or len(sha) != 64:
        p.append("code.sha256 must be the module's SHA-256 (64 hex characters)")
    elif sha != hashlib.sha256(wasm).hexdigest():
        p.append("code.sha256 doesn't match code/module.wasm (the signed hash covers the file too)")
    entry = code.get("entry")
    if not isinstance(entry, list) or not entry or not all(isinstance(e, str) and e for e in entry):
        p.append('code.entry must name at least one exported function, e.g. ["on_event"]')
    limits = code.get("limits", {})
    if not isinstance(limits, dict):
        p.append("code.limits must be an object")
    else:
        for key, value in limits.items():
            if key not in DEFAULT_LIMITS:
                p.append(f"code.limits: unknown limit {key!r} (one of {', '.join(DEFAULT_LIMITS)})")
                continue
            label, cap = DEFAULT_LIMITS[key]
            if not isinstance(value, int) or isinstance(value, bool) or not 0 < value <= cap:
                p.append(f"code.limits.{key}: a manifest may ask for less than {cap}, never more ({label})")
    p += _binary_problems(wasm)
    return p


def _binary_problems(wasm: bytes) -> list[str]:
    p: list[str] = []
    if len(wasm) > MAX_MODULE_BYTES:
        p.append(f"code/module.wasm is over the {MAX_MODULE_BYTES // 1024 // 1024} MB limit")
    if not wasm.startswith(WASM_HEADER):
        return p + ["code/module.wasm isn't a WebAssembly module (bad magic or version)"]
    memories = 0
    pos = len(WASM_HEADER)
    last_section = 0
    while pos < len(wasm):
        section_id = wasm[pos]
        pos += 1
        size, pos = _leb128(wasm, pos)
        if size < 0 or pos + size > len(wasm):
            return p + ["code/module.wasm is truncated"]
        body = wasm[pos:pos + size]
        if section_id == _S_START:
            p.append("start functions aren't allowed")
        elif section_id == _S_IMPORT:
            found, problems = _read_imports(body)
            memories += found
            p += problems
        elif section_id == _S_MEMORY:
            count, q = _leb128(body, 0)
            if count < 0:
                return p + ["code/module.wasm: the memory section doesn't parse"]
            memories += count
            for _ in range(count):
                flags, q = _leb128(body, q)
                if flags < 0:
                    return p + ["code/module.wasm: the memory section doesn't parse"]
                if flags & 0x02:
                    p.append("shared memory (threads) isn't allowed")
                _, q = _leb128(body, q)  # min
                if flags & 0x01:
                    _, q = _leb128(body, q)  # max
        elif section_id <= 12:
            pass  # other known sections need no check
        if section_id > 12 or section_id < last_section:
            return p + ["code/module.wasm isn't a WebAssembly module (sections out of order)"]
        last_section = section_id
        pos += size
    if memories > 1:
        p.append("only one linear memory is allowed")
    return p


def _read_imports(body: bytes) -> tuple[int, list[str]]:
    """(imported memory count, problems) from an import section's payload."""
    p: list[str] = []
    count, pos = _leb128(body, 0)
    if count < 0:
        return 0, ["code/module.wasm: the import section doesn't parse"]
    memories = 0
    for _ in range(count):
        module, pos = _name(body, pos)
        field, pos = _name(body, pos)
        if module is None or field is None or pos < 0 or pos >= len(body):
            return memories, p + ["code/module.wasm: the import section doesn't parse"]
        kind = body[pos]
        pos += 1
        if kind == 0:  # function
            _, pos = _leb128(body, pos)
            if module != HOST_MODULE or field not in HOST_FUNCTIONS:
                p.append(f"import {module}.{field}: only the Mizan host functions are allowed "
                         f"({', '.join(HOST_MODULE + '.' + f for f in HOST_FUNCTIONS)})")
        else:
            p.append(f"import {module}.{field}: only host functions may be imported, not a {_IMPORT_KINDS[kind] if kind < 4 else 'value'}")
            if kind == 2:
                memories += 1
            # Skip the descriptor: table (reftype + limits), memory/global (flags/valtype + limits).
            if kind == 1:
                pos += 1
            if kind in (1, 2):
                flags, pos = _leb128(body, pos)
                if flags & 0x02 and kind == 2:
                    p.append("shared memory (threads) isn't allowed")
                _, pos = _leb128(body, pos)
                if flags & 0x01:
                    _, pos = _leb128(body, pos)
            elif kind == 3:
                pos += 2
            if pos < 0:
                return memories, p + ["code/module.wasm: the import section doesn't parse"]
    return memories, p


def code_problems(manifest: dict[str, Any], files: dict[str, bytes]) -> list[str]:
    """The manifest's "code" block and the wasm file must agree, and both must validate."""
    code = manifest.get("code")
    wasm = files.get(CODE_FILE)
    if code is None and wasm is None:
        return []
    if code is None:
        return [f"{CODE_FILE} needs a \"code\" block in the manifest"]
    if wasm is None:
        return [f"the manifest declares \"code\" but {CODE_FILE} isn't in the package"]
    if not isinstance(code, dict):
        return ['"code" must be {"abi": 1, "entry": [...], "sha256": "..."}']
    stray = [n for n in files if n.startswith("code/") and n != CODE_FILE]
    if stray:
        return [f"only {CODE_FILE} belongs under code/ ({stray[0]})"]
    return wasm_problems(code, wasm)
