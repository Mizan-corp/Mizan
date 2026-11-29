"""WASM sandbox step 2b: run module calls in a separate worker process (design §3).

`run_call_in_worker` is the only entry point the app may use: the module executes in a child
process, never in the web process, so a crash, trap or runaway only kills the child. The parent
and child speak one JSON object per line over the child's stdin/stdout:

- parent -> child, once: {"wasm_b64", "entry", "input", "limits", "scopes"}
- child -> parent, per host call: {"call": "read_record"|"query"|"write_own"|"emit", "args": [...]}
- parent -> child: {"result": ...} or {"error": "..."}
- child -> parent, last: {"ok": true, ...run_call result} or {"ok": false, "kind", "message"}

A wall-clock deadline (separate from fuel) kills a stuck child; total child output is capped.
Deployment hardening from the design (unprivileged user, no network namespace, read-only FS)
belongs to the runtime environment and lands with step 5.
"""
from __future__ import annotations

import json
import os
import select
import subprocess
import sys
import time

from app.framework.wasm_runtime import WasmCallError

WALL_CLOCK_S = 5.0
MAX_LINE_BYTES = 384 * 1024  # the output cap plus protocol overhead


def run_call_in_worker(wasm_bytes: bytes, entry: str, call_input: dict, handlers: dict,
                       scopes: frozenset | set, limits: dict | None = None,
                       own_entities: frozenset | set = frozenset(),
                       wall_clock_s: float = WALL_CLOCK_S) -> dict:
    request = json.dumps({"wasm_b64": __import__("base64").b64encode(wasm_bytes).decode("ascii"),
                          "entry": entry, "input": call_input, "limits": limits or {},
                          "own_entities": sorted(own_entities),
                          "scopes": sorted(scopes)}, ensure_ascii=False)
    if len(request.encode("utf-8")) > MAX_LINE_BYTES:
        raise WasmCallError("limit", "request over the size limit")

    child = subprocess.Popen([sys.executable, "-m", "app.framework.wasm_worker"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             env={"PATH": os.environ.get("PATH", ""), "PYTHONPATH": os.environ.get("PYTHONPATH", "")},
                             text=True, bufsize=1)
    try:
        child.stdin.write(request + "\n")
        child.stdin.flush()
        deadline = time.monotonic() + wall_clock_s
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([child.stdout], [], [], remaining)[0]:
                child.kill()
                raise WasmCallError("limit", "wall-clock timeout")
            line = child.stdout.readline(MAX_LINE_BYTES + 1)
            if not line:
                raise WasmCallError("trap", "worker died without a result")
            if len(line) > MAX_LINE_BYTES:
                child.kill()
                raise WasmCallError("limit", "worker output over the size limit")
            message = json.loads(line)
            if "call" in message:
                name, args = message["call"], message["args"]
                try:
                    if name not in ("read_record", "query", "write_own", "emit") or name not in handlers:
                        raise WasmCallError("host", f"no such host handler: {name}")
                    result = handlers[name](*args)
                    child.stdin.write(json.dumps({"result": result}, ensure_ascii=False) + "\n")
                except Exception as exc:  # the module hears a generic failure, never internals
                    child.stdin.write(json.dumps({"error": str(exc)[:200]}) + "\n")
                child.stdin.flush()
                continue
            if message.get("ok"):
                return message["result"]
            raise WasmCallError(message.get("kind", "trap"), message.get("message", "call failed"))
    finally:
        if child.poll() is None:
            child.kill()
        child.wait()


def main() -> None:  # the child's side
    import base64

    from app.framework.wasm_runtime import run_call

    request = json.loads(sys.stdin.readline(MAX_LINE_BYTES + 1))

    def make_handler(name):
        def handler(*args):
            sys.stdout.write(json.dumps({"call": name, "args": list(args)}, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            reply = json.loads(sys.stdin.readline(MAX_LINE_BYTES + 1))
            if "error" in reply:
                raise WasmCallError("host", reply["error"])
            return reply["result"]
        return handler

    handlers = {name: make_handler(name) for name in ("read_record", "query", "write_own", "emit")}
    try:
        result = run_call(base64.b64decode(request["wasm_b64"]), request["entry"], request["input"],
                          handlers, frozenset(request["scopes"]), request["limits"] or None,
                          frozenset(request.get("own_entities") or ()))  
        sys.stdout.write(json.dumps({"ok": True, "result": result}, ensure_ascii=False) + "\n")
    except WasmCallError as exc:
        sys.stdout.write(json.dumps({"ok": False, "kind": exc.kind, "message": str(exc)[:300]}) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
