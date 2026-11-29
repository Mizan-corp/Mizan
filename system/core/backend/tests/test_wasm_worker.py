"""WASM sandbox step 2b: calls run in a child process, host calls round-trip to the parent,
limits and failures come back structured, and a stuck child is killed by the wall clock."""
import pytest

from app.framework.wasm_runtime import WasmCallError
from app.framework.wasm_worker import run_call_in_worker
from test_wasm_runtime import ALLOC, ECHO, LOGGER, READER, SPIN, wasm


def test_echo_roundtrip_through_the_worker():
    out = run_call_in_worker(wasm(ECHO), "echo", {"n": 1}, {}, frozenset())
    assert out["ok"] and out["output"] == {"n": 1}


def test_host_call_roundtrips_to_the_parent_handler():
    calls = []

    def read(entity, rid):
        calls.append((entity, rid))
        return {"id": rid}

    out = run_call_in_worker(wasm(READER), "fetch", {}, {"read_record": read},
                             frozenset({"customers:read"}))
    assert out["output"] == {"id": 42}
    assert calls == [("customers", 42)]


def test_scope_refusal_survives_the_process_boundary():
    with pytest.raises(WasmCallError) as e:
        run_call_in_worker(wasm(READER), "fetch", {}, {"read_record": lambda e, i: {}}, frozenset())
    assert e.value.kind == "host"


def test_fuel_limit_comes_back_structured():
    with pytest.raises(WasmCallError) as e:
        run_call_in_worker(wasm(SPIN), "spin", {}, {}, frozenset())
    assert e.value.kind == "limit"


def test_wall_clock_kills_a_stuck_child():
    # fuel high enough to not fire first: an infinite loop with the wall clock at ~0
    with pytest.raises(WasmCallError) as e:
        run_call_in_worker(wasm(SPIN), "spin", {}, {}, frozenset(),
                           limits={"cpu_ms": 50}, wall_clock_s=0.01)
    assert e.value.kind == "limit"


def test_log_survives_the_roundtrip():
    out = run_call_in_worker(wasm(LOGGER), "hello", {}, {}, frozenset())
    assert out["log"] == [{"level": 2, "text": "hello from wasm"}] * 2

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


def test_write_own_round_trips_through_the_pipe():
    seen = []

    def handler(entity, record_id, fields):
        seen.append((entity, record_id, fields))
        return {"saved": True}

    out = run_call_in_worker(wasm(WRITE_OWN), "save", {}, {"write_own": handler},
                             frozenset(), own_entities=frozenset({"orders"}))
    assert out["output"] == {"saved": True}
    assert seen == [("orders", 7, {"total": 10})]


def test_emit_scope_refusal_surfaces_as_an_error():
    emit = """
    (module
      (import "mizan" "emit" (func $e (param i32 i32 i32 i32) (result i64)))
      (memory (export "memory") 1)
      (data (i32.const 0) "x.y")
      (data (i32.const 32) "{}")
    """ + ALLOC + """
      (func (export "go") (param i32 i32) (result i64)
        (call $e (i32.const 0) (i32.const 3) (i32.const 32) (i32.const 2))))
    """
    with pytest.raises(WasmCallError) as e:
        run_call_in_worker(wasm(emit), "go", {}, {"emit": lambda *a: {}}, frozenset())
    assert e.value.kind == "host"
