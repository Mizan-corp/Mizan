"""WASM sandbox step 2a: the runtime executes a call, enforces every limit, scopes reads, and
keeps the ABI honest. Modules are written in WAT; wasmtime compiles the text format."""
import json

import pytest

from app.framework.wasm_runtime import WasmCallError, run_call

ALLOC = """
(global $heap (mut i32) (i32.const 1024))
(func (export "mz_alloc") (param $n i32) (result i32)
  (local $p i32)
  (global.set $heap (i32.add (global.get $heap) (local.get $n)))
  (global.get $heap))
"""

ECHO = """
(module
  (memory (export "memory") 1)
""" + ALLOC + """
  (func (export "echo") (param $p i32) (param $n i32) (result i64)
    (local $out i32)
    (local.set $out (call 0 (local.get $n)))
    (memory.copy (local.get $out) (local.get $p) (local.get $n))
    (i64.or (i64.shl (i64.extend_i32_u (local.get $out)) (i64.const 32))
            (i64.extend_i32_u (local.get $n)))))
"""

READER = """
(module
  (import "mizan" "read_record" (func $read (param i32 i32 i32 i32) (result i64)))
  (memory (export "memory") 1)
  (data (i32.const 0) "customers")
  (data (i32.const 16) "42")
""" + ALLOC + """
  (func (export "fetch") (param $p i32) (param $n i32) (result i64)
    (call $read (i32.const 0) (i32.const 9) (i32.const 16) (i32.const 2))))
"""

LOGGER = """
(module
  (import "mizan" "log" (func $log (param i32 i32 i32)))
  (memory (export "memory") 1)
  (data (i32.const 0) "hello from wasm")
  (data (i32.const 32) "null")
""" + ALLOC + """
  (func (export "hello") (param $p i32) (param $n i32) (result i64)
    (call $log (i32.const 2) (i32.const 0) (i32.const 15))
    (call $log (i32.const 2) (i32.const 0) (i32.const 15))
    (i64.or (i64.shl (i64.extend_i32_u (i32.const 32)) (i64.const 32)) (i64.const 4))))
"""

SPIN = '(module (memory (export "memory") 1)' + ALLOC + \
       '(func (export "spin") (param i32 i32) (result i64) (loop $l (br $l)) (i64.const 0)))'

BIG_OUT = """
(module
  (memory (export "memory") 2)
""" + ALLOC + """
  (func (export "big") (param $p i32) (param $n i32) (result i64)
    (local $out i32)
    (local.set $out (call 0 (i32.const 65536)))
    (i64.or (i64.shl (i64.extend_i32_u (local.get $out)) (i64.const 32))
            (i64.const 65536))))
"""

NO_ALLOC = '(module (memory (export "memory") 1) (func (export "echo") (param i32 i32) (result i64) (i64.const 0)))'


def wasm(wat: str) -> bytes:
    return wat.encode("utf-8")  # wasmtime accepts the text format


def test_echo_roundtrip():
    out = run_call(wasm(ECHO), "echo", {"marhaba": "دنيا", "n": 7}, {}, frozenset())
    assert out["ok"] and out["output"] == {"marhaba": "دنيا", "n": 7}
    assert out["fuel_used"] > 0


def test_read_record_scoped():
    calls = []

    def read(entity, rid):
        calls.append((entity, rid))
        return {"id": rid, "name": "أحمد"}

    out = run_call(wasm(READER), "fetch", {}, {"read_record": read}, frozenset({"customers:read"}))
    assert out["output"] == {"id": 42, "name": "أحمد"}
    assert calls == [("customers", 42)]
    assert out["host_calls"] == 1


def test_read_record_without_scope_refused():
    with pytest.raises(WasmCallError) as e:
        run_call(wasm(READER), "fetch", {}, {"read_record": lambda e, i: {}}, frozenset())
    assert e.value.kind == "host" and "customers:read" in str(e.value)


def test_log_collects_and_counts_calls():
    out = run_call(wasm(LOGGER), "hello", {}, {}, frozenset())
    assert out["log"] == [{"level": 2, "text": "hello from wasm"}] * 2
    assert out["host_calls"] == 2


def test_fuel_limit_traps_an_infinite_loop():
    with pytest.raises(WasmCallError) as e:
        run_call(wasm(SPIN), "spin", {}, {}, frozenset())
    assert e.value.kind == "limit"


def test_output_limit():
    with pytest.raises(WasmCallError) as e:
        run_call(wasm(BIG_OUT), "big", {}, {}, frozenset(), limits={"output_kb": 1})
    assert e.value.kind == "limit"


def test_host_call_limit():
    with pytest.raises(WasmCallError) as e:
        run_call(wasm(LOGGER), "hello", {}, {}, frozenset(), limits={"host_calls": 1})
    assert e.value.kind == "limit"


def test_missing_alloc_is_an_abi_error():
    with pytest.raises(WasmCallError) as e:
        run_call(wasm(NO_ALLOC), "echo", {}, {}, frozenset())
    assert e.value.kind == "abi"


def test_manifest_limits_may_only_go_down():
    # a manifest asking for more than the default keeps the default; 2 log calls stay fine
    out = run_call(wasm(LOGGER), "hello", {}, {}, frozenset(), limits={"host_calls": 999})
    assert out["host_calls"] == 2

WRITE_OWN = """
(module
  (import "mizan" "write_own" (func $w (param i32 i32 i32 i32 i32 i32) (result i64)))
  (memory (export "memory") 1)
  (data (i32.const 0) "orders")
  (data (i32.const 32) "7")
  (data (i32.const 64) "{\\"total\\": 10}")
""" + ALLOC + """
  (func (export "save") (param $p i32) (param $n i32) (result i64)
    (call $w (i32.const 0) (i32.const 6) (i32.const 32) (i32.const 1) (i32.const 64) (i32.const 13))))
"""

EMIT = """
(module
  (import "mizan" "emit" (func $e (param i32 i32 i32 i32) (result i64)))
  (memory (export "memory") 1)
  (data (i32.const 0) "order.placed")
  (data (i32.const 32) "{\\"id\\": 7}")
""" + ALLOC + """
  (func (export "go") (param $p i32) (param $n i32) (result i64)
    (call $e (i32.const 0) (i32.const 12) (i32.const 32) (i32.const 9))))
"""


def _capture():
    calls = []

    def handler(*args):
        calls.append(args)
        return {"ok": True}

    return calls, handler


def test_write_own_reaches_the_handler_with_parsed_fields():
    calls, handler = _capture()
    out = run_call(wasm(WRITE_OWN), "save", {}, {"write_own": handler},
                   frozenset(), own_entities=frozenset({"orders"}))
    assert out["output"] == {"ok": True}
    assert calls == [("orders", 7, {"total": 10})]


def test_write_own_refuses_entities_the_module_does_not_own():
    with pytest.raises(WasmCallError, match="not the module"):
        run_call(wasm(WRITE_OWN), "save", {}, {"write_own": lambda *a: {}},
                 frozenset(), own_entities=frozenset({"invoices"}))


def test_write_own_result_may_be_null():
    out = run_call(wasm(WRITE_OWN), "save", {}, {"write_own": lambda *a: None},
                   frozenset(), own_entities=frozenset({"orders"}))
    assert out["output"] is None


def test_emit_reaches_the_handler_within_its_event_scope():
    calls, handler = _capture()
    out = run_call(wasm(EMIT), "go", {}, {"emit": handler}, frozenset({"events:order.placed"}))
    assert out["output"] == {"ok": True}
    assert calls == [("order.placed", {"id": 7})]


def test_emit_wildcard_scope_allows_any_event():
    calls, handler = _capture()
    run_call(wasm(EMIT), "go", {}, {"emit": handler}, frozenset({"events:*"}))
    assert calls[0][0] == "order.placed"


def test_emit_refuses_events_outside_the_scope():
    with pytest.raises(WasmCallError, match="scope missing"):
        run_call(wasm(EMIT), "go", {}, {"emit": lambda *a: {}}, frozenset({"events:other"}))


def test_emit_needs_a_scope_at_all():
    with pytest.raises(WasmCallError, match="scope missing"):
        run_call(wasm(EMIT), "go", {}, {"emit": lambda *a: {}}, frozenset({"customers:read"}))
