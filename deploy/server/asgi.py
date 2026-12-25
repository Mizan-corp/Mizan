"""The four Mizan APIs in one process, for the self-hosted server (deploy/server/README.md).

Each API stays its own FastAPI app (system/, website/, owner/, admin/ backend/main.py); this
module only picks the app from the request's host, by its first label:

    api.<domain>        -> system API         owner-api.<domain> -> owner API
    web-api.<domain>    -> website API        admin-api.<domain> -> admin API

and drops the `/api` prefix the apps call (as Vercel's rewrites did). One process instead of
four saves the memory of three Python interpreters and three copies of the shared kernel.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time
from contextlib import AsyncExitStack
from pathlib import Path

from startup_clock import Clock

ROOT = Path(os.environ.get("MIZAN_BACKENDS", "/srv/mizan"))
PRODUCTS = {"api": "system", "owner-api": "owner", "web-api": "website", "admin-api": "admin"}


CLOCK = Clock()
IMPORT_SECONDS: dict[str, float] = {}


def _load(product: str):
    started = time.monotonic()
    folder = ROOT / ("system/erp" if product == "system" else product) / "backend"
    sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(f"mizan_{product}_main", folder / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    IMPORT_SECONDS[product] = round(time.monotonic() - started, 1)
    return module.app


APPS = {product: _load(product) for product in dict.fromkeys(PRODUCTS.values())}
BY_LABEL = {label: APPS[product] for label, product in PRODUCTS.items()}
print(
    "startup: imports " + ", ".join(f"{product} {seconds} s" for product, seconds in IMPORT_SECONDS.items())
    + f" (total {sum(IMPORT_SECONDS.values()):.1f} s) at {CLOCK.seconds():.1f} s",
    flush=True,
)


async def _respond(send, status: int, body: dict) -> None:
    data = json.dumps(body).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(data)).encode())]})
    await send({"type": "http.response.body", "body": data})


ROBOTS = b"User-agent: *\nDisallow: /\n"


# --- Public storefront hosts -------------------------------------------------
# PUBLIC_SITE_HOST may name one literal host (exact match, unchanged) or a
# per-workspace pattern with "{slug}" in it ("{slug}-c.allmizan.live"), where
# ".c.allmizan.live" and "*.c.allmizan.live" are shorthand for
# "{slug}.c.allmizan.live". A pattern host goes to the website backend, which
# resolves the workspace from the tenant row. The label map is untouched for
# every other host.
_PUBLIC_SITE_HOST = (os.environ.get("PUBLIC_SITE_HOST") or "").strip().lower()


_SLUG_SLOT = "{slug}"


def _public_host_pattern() -> tuple[str, str] | None:
    """(before, after) around the workspace slug in PUBLIC_SITE_HOST, or None
    when the setting names one literal host. The shape is configuration:
    "{slug}-c.example.com", "site-{slug}.example.com" and "{slug}.example.com"
    all work; ".example.com" and "*.example.com" are shorthand for the last."""
    value = _PUBLIC_SITE_HOST
    if not value:
        return None
    if _SLUG_SLOT not in value:
        if value.startswith("*."):
            value = value[1:]
        if not value.startswith("."):
            return None
        value = _SLUG_SLOT + value
    before, _, after = value.partition(_SLUG_SLOT)
    if _SLUG_SLOT in after or not re.fullmatch(r"[a-z0-9.-]*", before + after):
        return None
    return before, after


def _public_workspace_label(host: str) -> str | None:
    """The workspace slug a per-workspace public host carries, or None."""
    pattern = _public_host_pattern()
    if pattern is None:
        return None
    before, after = pattern
    if not host.startswith(before) or not host.endswith(after):
        return None
    label = host[len(before): len(host) - len(after)] if after else host[len(before):]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", label) or label in BY_LABEL:
        return None
    return label


def _noindex(send):
    """The APIs are not for search engines (ADR-016): every answer says so."""
    async def wrapped(message):
        if message["type"] == "http.response.start":
            message = {**message, "headers": [*message.get("headers", []), (b"x-robots-tag", b"noindex, nofollow")]}
        await send(message)
    return wrapped


async def _lifespan(receive, send) -> None:
    async with AsyncExitStack() as stack:
        await receive()  # lifespan.startup
        try:
            for product, app in APPS.items():
                started = time.monotonic()
                await stack.enter_async_context(app.router.lifespan_context(app))
                print(f"startup: {product} lifespan {time.monotonic() - started:.1f} s", flush=True)
        except Exception as exc:  # noqa: BLE001 - reported to the server, which exits
            await send({"type": "lifespan.startup.failed", "message": str(exc)})
            return
        await send({"type": "lifespan.startup.complete"})
        print(f"startup: ready to serve at {CLOCK.seconds():.1f} s", flush=True)
        await receive()  # lifespan.shutdown
    await send({"type": "lifespan.shutdown.complete"})


async def app(scope, receive, send):
    if scope["type"] == "lifespan":
        await _lifespan(receive, send)
        return
    if scope["type"] == "http" and scope["path"] == "/healthz":  # liveness; readiness is /api/health
        await _respond(send, 200, {"status": "ok"})
        return
    host = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"host"), "")
    bare = host.split(":")[0].lower()
    target = BY_LABEL.get(bare.split(".")[0])
    # A shop site's host answers search engines itself, per site (the owner's «يظهر في جوجل»,
    # website_api/routers/public_robots.py): its robots.txt and X-Robots-Tag come from the website
    # app. Every other host is an API and says noindex here.
    shop_site = target is None and _public_workspace_label(bare) is not None
    if scope["type"] == "http" and not shop_site:
        send = _noindex(send)
        if scope["path"] == "/robots.txt":
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"content-type", b"text/plain; charset=utf-8"), (b"content-length", str(len(ROBOTS)).encode())]})
            await send({"type": "http.response.body", "body": ROBOTS})
            return
    if shop_site:
        target = APPS["website"]
    if target is None:
        if scope["type"] == "http":
            await _respond(send, 404, {"detail": "Unknown API host"})
        return
    path = scope["path"]
    if path == "/api" or path.startswith("/api/"):
        raw = scope.get("raw_path") or path.encode()
        scope = {**scope, "path": path[4:] or "/", "raw_path": raw[4:] or b"/"}
    await target(scope, receive, send)
