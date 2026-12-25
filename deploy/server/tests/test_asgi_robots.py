"""Which host answers search engines: the APIs here, a shop site itself.

asgi.py added `X-Robots-Tag: noindex, nofollow` to every answer and answered /robots.txt with
`Disallow: /` before it looked at the host, so every shop site (`{slug}-c.allmizan.live`) told
search engines to stay away whatever its owner chose (SYSTEM-REVIEW R3). The API hosts keep that
rule (ADR-016); a shop site's host goes to the website app untouched, which answers per site by
the owner's «يظهر في جوجل» (website/backend/website_api/routers/public_robots.py).

The four backends are stand-ins here: each answers with its own name, so the test sees where a
request went and what the dispatcher added on the way.
"""
from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parents[1]
STAND_IN = '''
async def app(scope, receive, send):
    if scope["type"] != "http":
        return
    body = b"{name} " + scope["path"].encode()
    await send({{"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]}})
    await send({{"type": "http.response.body", "body": body}})
'''


@pytest.fixture(scope="module")
def asgi(tmp_path_factory):
    root = tmp_path_factory.mktemp("backends")
    for product, folder in (("system", "system/erp"), ("website", "website"), ("owner", "owner"), ("admin", "admin")):
        backend = root / folder / "backend"
        backend.mkdir(parents=True)
        (backend / "main.py").write_text(STAND_IN.format(name=product), encoding="utf-8")
    mp = pytest.MonkeyPatch()
    mp.setenv("MIZAN_BACKENDS", str(root))
    mp.setenv("PUBLIC_SITE_HOST", "{slug}-c.allmizan.live")
    mp.syspath_prepend(str(SERVER))
    spec = importlib.util.spec_from_file_location("mizan_asgi_under_test", SERVER / "asgi.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    yield module
    mp.undo()
    sys.modules.pop("mizan_asgi_under_test", None)


def call(asgi, host: str, path: str) -> tuple[int, dict, str]:
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(b"host", host.encode())]}
    asyncio.run(asgi.app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    headers = {k.decode().lower(): v.decode() for k, v in start.get("headers", [])}
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body").decode()
    return start["status"], headers, body


def test_a_shop_sites_robots_txt_is_the_sites_own(asgi):
    status, headers, body = call(asgi, "wirya-c.allmizan.live", "/robots.txt")
    assert body == "website /robots.txt"
    assert "x-robots-tag" not in headers


def test_a_shop_sites_pages_get_no_header_from_the_dispatcher(asgi):
    status, headers, body = call(asgi, "wirya-c.allmizan.live", "/site/wirya/")
    assert (status, body) == (200, "website /site/wirya/")
    assert "x-robots-tag" not in headers


@pytest.mark.parametrize("host", ["api.allmizan.live", "web-api.allmizan.live", "owner-api.allmizan.live",
                                  "admin-api.allmizan.live"])
def test_the_apis_stay_out_of_search(asgi, host):
    status, headers, body = call(asgi, host, "/robots.txt")
    assert body == "User-agent: *\nDisallow: /\n"
    assert headers["x-robots-tag"] == "noindex, nofollow"
    status, headers, body = call(asgi, host, "/api/health")
    assert body.endswith(" /health")
    assert headers["x-robots-tag"] == "noindex, nofollow"


def test_an_unknown_host_is_a_noindex_404(asgi):
    status, headers, body = call(asgi, "elsewhere.example", "/")
    assert status == 404
    assert headers["x-robots-tag"] == "noindex, nofollow"
