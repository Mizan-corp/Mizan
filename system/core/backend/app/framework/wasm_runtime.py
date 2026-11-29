"""WASM sandbox step 2a: run one call of a compiled module with the read-only host API.

Pure execution mechanics over wasmtime (design §3, §4, docs/wasm-sandbox-design.md). Nothing in
the web process calls this: the step-2b worker wraps it in a subprocess, and only the worker is
reachable from the app. One fresh engine store and instance per call, so no state survives.

Data convention (ABI v1):
- The module exports `memory` and `mz_alloc(i32) -> i32`.
- An entry function takes `(ptr i32, len i32)` of the input JSON in linear memory and returns an
  i64 packing `(out_ptr << 32) | out_len` of the output JSON.
- Host functions take each string argument as a `(ptr i32, len i32)` pair and return the packed
  i64 of their JSON result; `log(level i32, ptr, len)` returns nothing.

Limits (manifest may only lower them, enforced by the validator): fuel for CPU, linear memory,
input and output size, host-call count. Over any limit the call is aborted and reported.
"""
from __future__ import annotations

import json

import wasmtime

from app.framework.wasm_abi import DEFAULT_LIMITS, HOST_FUNCTIONS

# Fuel is instructions-ish, not milliseconds; the design's 50 ms default is mapped with a
# generous constant until real measurements tune it (design §9 open point).
FUEL_PER_MS = 100_000


class WasmCallError(Exception):
    """One failed call: kind is 'abi' (module doesn't honour the convention), 'limit' (a cap
    was hit), 'trap' (the module crashed or ran out of fuel), or 'host' (a host call failed)."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def _limits(limits: dict | None) -> dict:
    out = {key: value for key, (_, value) in DEFAULT_LIMITS.items()}
    for key, value in (limits or {}).items():
        if key in out and isinstance(value, int) and value < out[key]:
            out[key] = value
    return out


def run_call(wasm_bytes: bytes, entry: str, call_input: dict, handlers: dict[str, object],
             scopes: frozenset | set, limits: dict | None = None,
             own_entities: frozenset | set = frozenset()) -> dict:
    """Run `entry(input)` once. `handlers` maps host function names to callables taking decoded
    JSON args and returning a JSON-able result; `log` needs no handler. Reads need the entity's
    `:read` scope, `emit` needs `events:<event>` or `events:*`, and `write_own` only touches the
    module's own declared entities (`own_entities`)."""
    lim = _limits(limits)
    raw_input = json.dumps(call_input, ensure_ascii=False).encode("utf-8")
    if len(raw_input) > lim["input_kb"] * 1024:
        raise WasmCallError("limit", "input over the size limit")

    config = wasmtime.Config()
    config.consume_fuel = True
    engine = wasmtime.Engine(config)
    store = wasmtime.Store(engine)
    store.set_fuel(lim["cpu_ms"] * FUEL_PER_MS)
    store.set_limits(memory_size=lim["memory_mb"] * 1024 * 1024)

    try:
        module = wasmtime.Module(engine, wasm_bytes)
    except wasmtime.WasmtimeError as exc:
        raise WasmCallError("abi", f"module does not compile: {exc}") from exc

    state: dict = {"exports": None, "calls": 0, "log": [], "error": None}

    def mem():
        return state["exports"]["memory"]

    def write_text(text: str) -> tuple[int, int]:
        data = text.encode("utf-8")
        ptr = state["exports"]["mz_alloc"](store, len(data))
        mem().write(store, data, ptr)
        return ptr, len(data)

    def read_text(ptr: int, length: int) -> str:
        return bytes(mem().read(store, ptr, ptr + length)).decode("utf-8")

    def pack(ptr: int, length: int) -> int:
        return (ptr << 32) | length

    def dispatch(name: str, *args: int) -> int:
        # wasmtime wraps any exception from the callback; keep our own error aside so the
        # caller sees the real kind (limit/host), not a generic trap.
        try:
            return _dispatch(name, *args)
        except WasmCallError as exc:
            state["error"] = exc
            raise

    def _dispatch(name: str, *args: int) -> int:
        state["calls"] += 1
        if state["calls"] > lim["host_calls"]:
            raise WasmCallError("limit", f"host calls over the limit ({lim['host_calls']})")
        if name == "log":
            state["log"].append({"level": args[0], "text": read_text(args[1], args[2])[:1024]})
            return None  # the host function's type has no results
        pairs = [(args[i], args[i + 1]) for i in range(0, len(args), 2)]
        strings = [read_text(p, n) for p, n in pairs]
        if name == "read_record":
            entity = strings[0]
            if f"{entity}:read" not in scopes:
                raise WasmCallError("host", f"scope missing: {entity}:read")
            result = handlers["read_record"](entity, json.loads(strings[1]))
        elif name == "query":
            entity = strings[0]
            if f"{entity}:read" not in scopes:
                raise WasmCallError("host", f"scope missing: {entity}:read")
            result = handlers["query"](entity, json.loads(strings[1]))
        elif name == "write_own":
            entity = strings[0]
            if entity not in own_entities:
                raise WasmCallError("host", f"not the module's entity: {entity}")
            result = handlers["write_own"](entity, json.loads(strings[1]), json.loads(strings[2]))
        elif name == "emit":
            event = strings[0]
            if "events:*" not in scopes and f"events:{event}" not in scopes:
                raise WasmCallError("host", f"scope missing: events:{event}")
            result = handlers["emit"](event, json.loads(strings[1]))
        else:
            raise WasmCallError("host", f"no such host function: {name}")
        body = json.dumps(result if result is not None else None, ensure_ascii=False)
        if len(body.encode("utf-8")) > lim["output_kb"] * 1024:
            raise WasmCallError("limit", "host result over the output limit")
        return pack(*write_text(body))

    linker = wasmtime.Linker(engine)
    i32, i64 = wasmtime.ValType.i32(), wasmtime.ValType.i64()
    sigs = {"read_record": ([i32, i32, i32, i32], [i64]), "query": ([i32, i32, i32, i32], [i64]),
            "write_own": ([i32, i32, i32, i32, i32, i32], [i64]), "emit": ([i32, i32, i32, i32], [i64]),
            "log": ([i32, i32, i32], [])}
    for name in HOST_FUNCTIONS:
        if name in sigs:
            params, results = sigs[name]
            linker.define(store, "mizan", name, wasmtime.Func(
                store, wasmtime.FuncType(params, results),
                (lambda n: (lambda *a: dispatch(n, *a)))(name)))

    try:
        instance = linker.instantiate(store, module)
        exports = instance.exports(store)
        if "memory" not in exports or "mz_alloc" not in exports or entry not in exports:
            raise WasmCallError("abi", "module must export memory, mz_alloc and the entry function")
        state["exports"] = exports
        fuel_before = store.get_fuel()
        in_ptr, in_len = write_text(raw_input.decode("utf-8"))
        packed = exports[entry](store, in_ptr, in_len)
        out_ptr, out_len = packed >> 32, packed & 0xFFFFFFFF
        if out_len > lim["output_kb"] * 1024:
            raise WasmCallError("limit", "output over the size limit")
        output = json.loads(read_text(out_ptr, out_len))
        return {"ok": True, "output": output, "log": state["log"],
                "host_calls": state["calls"], "fuel_used": fuel_before - store.get_fuel()}
    except WasmCallError:
        raise
    except wasmtime.Trap as exc:
        kind = "limit" if store.get_fuel() == 0 else "trap"
        raise WasmCallError(kind, str(exc)[:300]) from exc
    except wasmtime.WasmtimeError as exc:
        if state.get("error") is not None:
            raise state["error"] from exc
        raise WasmCallError("trap", str(exc)[:300]) from exc
