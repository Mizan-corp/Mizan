"""The built apps in a real browser, behind the server's own nginx files and what Cloudflare adds on the way.

r705: Cloudflare put its counter after the app's file, the content policy blocked it, the page took that for its own file
failing and covered every page of a running Mizan. No test had opened a page the way a visitor gets it.

Needs Docker, Chromium and the three builds (`npm run build`). Nothing here can reach the live site: the browser finds
allmizan.live on this computer, and no other host at all.

Only the ERP keeps a copy of its page for when there is no connection (public/sw.js). It is opened at localhost here, because a
browser keeps nothing for a plain http address that isn't this computer's; nginx takes every unknown host for the ERP.
"""
import http.client
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect, sync_playwright

SERVER = Path(__file__).resolve().parents[1]
REPO = SERVER.parents[1]
WORDS = "ميزان ما فتحش"
COUNTER = "https://static.cloudflareinsights.com/beacon.min.js/v1"
APPS = {"erp": ("localhost", "/c/a-shop/login"), "owner": ("allmizan.live", "/owner/login"), "admin": ("allmizan.live", "/admin/login")}
BUILDS = {"/srv/web/system": "system/erp/frontend/dist", "/srv/web/panels/owner": "owner/frontend/dist/owner", "/srv/web/panels/admin": "admin/frontend/dist/admin"}
OWN_FILE, OWN_STYLE = re.compile(r"/assets/index-[^/]*\.js$"), re.compile(r"/assets/index-[^/]*\.css$")


@pytest.fixture(scope="module")
def nginx(tmp_path_factory):
    """The image's nginx, with the repository's own files and builds; its port."""
    for build in BUILDS.values():
        assert (REPO / build / "index.html").is_file(), f"{build} isn't built: npm run build"
    hashes = tmp_path_factory.mktemp("nginx") / "mizan-site-scripts.conf"  # the website's build writes the real one
    hashes.write_text('map $host $mizan_site_inline { default ""; }\n')
    image = re.search(r"^FROM (nginx:\S+)", (SERVER / "Dockerfile.web").read_text(), re.M).group(1)
    mounts = {SERVER / "nginx.conf": "/etc/nginx/conf.d/default.conf", hashes: "/etc/nginx/conf.d/mizan-site-scripts.conf",
              **{SERVER / f: f"/etc/nginx/{f}" for f in ("mizan-common.conf", "mizan-panel-headers.conf", "mizan-panels.conf", "mizan-storefront.conf")},
              **{REPO / here: there for there, here in BUILDS.items()}}
    args = [x for here, there in mounts.items() for x in ("-v", f"{here}:{there}:ro")]
    box = subprocess.run(["docker", "run", "-d", "--rm", "-p", "127.0.0.1::8080", *args, image], capture_output=True, text=True, check=True).stdout.strip()
    try:
        port = int(subprocess.run(["docker", "port", box, "8080"], capture_output=True, text=True, check=True).stdout.split(":")[-1])
        for _ in range(60):
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                c.request("GET", "/healthz")
                if c.getresponse().status == 200:
                    break
            except OSError:
                pass
            time.sleep(0.5)
        else:
            raise AssertionError(subprocess.run(["docker", "logs", box], capture_output=True, text=True).stderr[-2000:])
        yield port
    finally:
        subprocess.run(["docker", "stop", "-t", "1", box], capture_output=True)


class Edge:
    """What stands between nginx and the visitor. `first` and `last` go into the page, `lets` into its policy, `loses` never arrives, `down`: nothing does."""

    def __init__(self, port: int):
        self.first = self.last = self.lets = ""
        self.loses: list[re.Pattern] = []
        self.down = False
        edge = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                if edge.down or any(p.search(path) for p in edge.loses):
                    return self.close_connection_now()
                up = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
                up.request("GET", self.path, headers={"Host": self.headers["Host"], "X-Forwarded-Proto": "https"})
                answer = up.getresponse()
                body, headers = answer.read(), [(k, v) for k, v in answer.getheaders() if k.lower() not in ("content-length", "connection", "transfer-encoding")]
                if "text/html" in (answer.getheader("Content-Type") or ""):
                    body = body.replace(b"<head>", b"<head>" + edge.first.encode(), 1).replace(b"</body>", edge.last.encode() + b"</body>", 1)
                    headers = [(k, v.replace("script-src 'self'", f"script-src 'self' {edge.lets}") if k.lower() == "content-security-policy" else v) for k, v in headers]
                self.send_response(answer.status)
                for k, v in [*headers, ("Content-Length", str(len(body)))]:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def close_connection_now(self):
                self.close_connection = True
                self.connection.close()

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture()
def edge(nginx):
    e = Edge(nginx)
    yield e
    e.server.shutdown()


@pytest.fixture(scope="module")
def chromium():
    with sync_playwright() as p:
        rules = "MAP allmizan.live 127.0.0.1, MAP *.allmizan.live 127.0.0.1, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost"
        browser = p.chromium.launch(args=[f"--host-resolver-rules={rules}"])
        yield browser
        browser.close()


@pytest.fixture(params=APPS)
def app(request, chromium, edge):
    """An app's sign-in page, not opened yet: the page, a function that opens it, and what the browser refused."""
    host, path = APPS[request.param]
    context = chromium.new_context(viewport={"width": 1440, "height": 900})
    page = _watched(context)
    page.open = lambda: page.goto(f"http://{host}:{edge.port}{path}")
    yield page
    context.close()


def _watched(context) -> Page:
    """A new page that counts how often it was loaded and keeps what its content policy refused."""
    page = context.new_page()
    page.refused, page.loads = [], []
    page.on("console", lambda m: page.refused.append(m.text) if "Content Security Policy" in m.text else None)
    page.on("request", lambda r: page.loads.append(r.url) if r.is_navigation_request() else None)
    return page


def _drawn(page: Page) -> None:
    page.locator("#root > *").first.wait_for(state="attached")


def _open_and_free(page: Page) -> None:
    """The app has drawn itself, and stays free: nothing of the notice, and what is in the middle of the window is the app's."""
    page.open()
    _drawn(page)
    page.wait_for_timeout(2500)  # the quiet retry comes after one second
    expect(page.get_by_text(WORDS)).to_have_count(0)
    boxes = page.locator("#root input:visible, #root button:visible")
    expect(boxes.first).to_be_visible()
    boxes.first.click(trial=True, timeout=3000)  # refused when something lies over it
    assert page.evaluate("document.getElementById('root').contains(document.elementFromPoint(innerWidth / 2, innerHeight / 2))")


def _script(where: str, edge: Edge) -> None:
    setattr(edge, where, f'<script type="module" src="{COUNTER}" data-cf-beacon="{{}}"></script>')


def test_the_page_as_it_is_built(app, edge):
    _open_and_free(app)
    assert app.refused == [] and len(app.loads) == 1


@pytest.mark.parametrize("where", ["first", "last"])
def test_a_script_cloudflare_adds_and_the_policy_blocks(app, edge, where):
    _script(where, edge)
    _open_and_free(app)
    assert len(app.refused) == 1 and "cloudflareinsights" in app.refused[0], app.refused
    assert len(app.loads) == 1, "the page isn't loaded a second time for it"


@pytest.mark.parametrize("where", ["first", "last"])
def test_the_same_script_when_it_arrives(app, edge, where):
    asked = []
    app.route(COUNTER, lambda r: (asked.append(1), r.fulfill(content_type="text/javascript", headers={"Access-Control-Allow-Origin": "*"}, body="")))
    _script(where, edge)
    edge.lets = "https://static.cloudflareinsights.com"
    _open_and_free(app)
    assert asked and app.refused == [] and len(app.loads) == 1


def test_a_stylesheet_from_outside_that_fails(app, edge):
    edge.first = '<link rel="stylesheet" href="https://elsewhere.example/assets/index-a.css">'
    _open_and_free(app)
    assert len(app.loads) == 1


def test_the_apps_own_stylesheet_lost_for_good_covers_nothing(app, edge):
    edge.loses = [OWN_STYLE]
    app.open()
    app.wait_for_timeout(3000)
    _drawn(app)
    expect(app.get_by_text(WORDS)).to_have_count(0)
    assert len(app.loads) == 2, "one quiet retry"


@pytest.mark.parametrize("counter", [False, True], ids=["alone", "with Cloudflare's script"])
def test_the_apps_own_file_lost_is_still_said(app, edge, counter):
    if counter:
        _script("last", edge)
    edge.loses = [OWN_FILE]
    app.open()
    app.get_by_text(WORDS).wait_for()  # said by the page's own script: the policy lets it run
    assert not [x for x in app.refused if "inline" in x], app.refused
    edge.loses = []
    app.get_by_role("button", name="جرّب تاني").click()
    _drawn(app)
    expect(app.get_by_text(WORDS)).to_have_count(0)


# ── the ERP's saved copy ─────────────────────────────────────────────────────────

@pytest.fixture()
def saved(chromium, edge):
    """The ERP in a browser that has kept its page and its files: opened twice with a connection. (A file on its way at the moment the
    worker takes over, on the very first visit, is kept from the second one on.)"""
    context = chromium.new_context(viewport={"width": 390, "height": 844})
    page = _watched(context)
    page.open = lambda: page.goto(f"http://localhost:{edge.port}{APPS['erp'][1]}")

    def keep():
        page.open()
        _drawn(page)
        for _ in range(60):
            if page.evaluate("!!navigator.serviceWorker.controller"):
                break
            page.wait_for_timeout(250)
        page.open()
        _drawn(page)
        kept = """async () => {
          if (!navigator.serviceWorker.controller) return false;
          const names = [...document.querySelectorAll('script[src^="/assets/"], link[href^="/assets/"]')].map((e) => e.src || e.href);
          return (await Promise.all([...names, '/index.html'].map((n) => caches.match(n)))).every(Boolean);
        }"""
        for _ in range(60):  # not wait_for_function: it needs eval, which the policy refuses
            if page.evaluate(kept):
                return
            page.wait_for_timeout(250)
        raise AssertionError("the browser kept no copy")

    page.keep = keep
    yield page
    context.close()


@pytest.mark.parametrize("where", ["first", "last"])
def test_the_saved_copy_opens_with_no_connection(saved, edge, where):
    """The copy holds Cloudflare's script too, and with no connection that one always fails."""
    _script(where, edge)
    saved.keep()
    edge.down = True
    for _ in range(2):
        _open_and_free(saved)
    assert saved.evaluate(f"!!document.querySelector('script[src=\"{COUNTER}\"]')"), "the page is the saved one"


def test_a_page_saved_by_an_older_release_is_replaced_by_the_first_load(saved, edge):
    """r705's page covered itself. A device that kept it gets the new one as soon as there is a connection, without a click."""
    edge.last = '<div id="older" style="position:fixed;inset:0;z-index:2147483647;background:#fff">An older release</div>'
    saved.keep()
    edge.down = True
    saved.open()
    expect(saved.locator("#older")).to_be_visible()
    edge.down, edge.last = False, ""
    _open_and_free(saved)
    expect(saved.locator("#older")).to_have_count(0)
    edge.down = True
    _open_and_free(saved)
    expect(saved.locator("#older")).to_have_count(0)
