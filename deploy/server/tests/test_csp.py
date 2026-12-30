"""The four apps' Content-Security-Policy (E1-12, SYSTEM-REVIEW R6).

nginx sent none: a script injected into the website, the owner panel or the admin panel (one
origin, ADR-008) ran with no limit. Now every app host and the panels send one, scripts come only
from the app's own files (plus, on the website, its build's inline code by hash and Google's tag),
and each app's API is named in connect-src, read from the app's own production settings.
"""
import base64
import hashlib
import re
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]
REPO = SERVER.parents[1]
NGINX = (SERVER / "nginx.conf").read_text()
COMMON = (SERVER / "mizan-common.conf").read_text()
PANEL_HEADERS = (SERVER / "mizan-panel-headers.conf").read_text()
PANELS = (SERVER / "mizan-panels.conf").read_text()
STOREFRONT = (SERVER / "mizan-storefront.conf").read_text()
DOCKERFILE = (SERVER / "Dockerfile.web").read_text()


def policy(name: str) -> dict[str, list[str]]:
    m = re.search(r"map \$host \$mizan_csp_" + name + r' \{\s*default "([^"]+)";\s*\}', NGINX)
    assert m, f"no $mizan_csp_{name} in nginx.conf"
    return {d.split()[0]: d.split()[1:] for d in (p.strip() for p in m.group(1).split(";")) if d}


def env(app: str) -> dict[str, str]:
    text = (REPO / app / "frontend" / ".env.production").read_text()
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line and not line.startswith("#"))


def origin(url: str) -> str:
    return re.match(r"https://[^/]+", url).group(0)


def map_block(variable: str) -> str:
    m = re.search(r"map \$\w+ \$" + variable + r" \{(.*?)\n\}", NGINX, re.S)
    assert m, f"no map for ${variable}"
    return m.group(1)


def test_every_app_host_and_the_panels_send_a_policy():
    assert re.search(r"^add_header Content-Security-Policy \$mizan_csp always;", COMMON, re.M)
    assert re.search(r"^add_header Content-Security-Policy \$mizan_csp_page always;", PANEL_HEADERS, re.M)
    hosts = dict(re.findall(r"^\s*(\S+)\s+\$(mizan_csp_\w+);", map_block("mizan_csp"), re.M))
    assert hosts == {"allmizan.live": "mizan_csp_site", "dev.allmizan.live": "mizan_csp_site", "default": "mizan_csp_erp"}
    pages = dict(re.findall(r"^\s*(\S+)\s+\$(mizan_csp_\w+);", map_block("mizan_csp_page"), re.M))
    assert pages == {"~^/(owner|admin)/": "mizan_csp_panel", "default": "mizan_csp_site"}
    # The website, developer and ERP servers take mizan-common.conf at server level.
    for server in re.findall(r"server \{(.*?)\n\}", NGINX, re.S):
        if "return 301" in server.split("location")[0]:
            continue  # www: a redirect only
        assert "include /etc/nginx/mizan-common.conf;" in server


def test_a_location_with_its_own_headers_keeps_a_policy():
    # nginx drops the server's add_header lines in a location that has any of its own.
    for text in (NGINX, PANELS):
        for block in re.findall(r"location [^{]+\{(.*?)\}", text, re.S):
            if "add_header" in block or "include /etc/nginx/mizan-panel-headers.conf" in block:
                assert "mizan-panel-headers.conf" in block or "Content-Security-Policy" in block, block


def test_scripts_run_only_from_the_apps_own_files():
    for name in ("erp", "site", "panel"):
        p = policy(name)
        assert p["default-src"] == ["'self'"], name
        assert p["script-src"][0] == "'self'", name
        for loose in ("'unsafe-inline'", "'unsafe-eval'", "*", "https:", "http:", "data:", "blob:"):
            assert loose not in p["script-src"], (name, loose)
        assert p["object-src"] == ["'none'"] and p["base-uri"] == ["'self'"] and p["form-action"] == ["'self'"], name
    for name, apps, more in (("erp", ["system/erp"], ["'wasm-unsafe-eval'"]), ("panel", ["owner", "admin"], [])):
        for app in apps:  # besides its files, only the inline script of its index.html, by hash
            inline = re.findall(r"<script>(.*?)</script>", (REPO / app / "frontend" / "index.html").read_text(), re.S)
            hashes = [f"'sha256-{base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()}'" for s in inline]
            assert policy(name)["script-src"] == ["'self'", *hashes, *more], app
    # WebAssembly (the till's camera reader) is the ERP's alone; it is not 'unsafe-eval'.
    assert "wasm" not in STOREFRONT
    assert policy("site")["script-src"] == ["'self'", "$mizan_site_inline", "https://www.googletagmanager.com"]


def test_an_on_site_install_sends_the_erps_policy():
    # Its app and API are one address, so the cloud's isn't in it. The hash of a page's own script it reads from the page.
    server = (REPO / "system/core/backend/app/onprem/server.py").read_text()
    lines = re.search(r"^PAGE_POLICY = \((.*?)^\)", server, re.S | re.M).group(1)
    ours = "".join(re.findall(r'"([^"]*)"', lines))
    api = " " + origin(env("system/erp")["VITE_API_URL"])
    erp = re.search(r'map \$host \$mizan_csp_erp \{\s*default "([^"]+)"', NGINX).group(1)
    assert ours == re.sub(r" 'sha256-[^']+'", "", erp.replace(api, ""))


def test_who_may_frame_each_app():
    assert policy("panel")["frame-ancestors"] == ["'none'"]  # X-Frame-Options DENY
    assert policy("erp")["frame-ancestors"] == ["'self'"]  # the ERP frames its Studio preview
    assert policy("site")["frame-ancestors"] == ["'self'"]
    assert "https://*.allmizan.live" in policy("erp")["frame-src"], "the editor's preview is on the shop's own site host"


def test_each_app_may_call_its_own_api():
    erp, site, panel = policy("erp")["connect-src"], policy("site")["connect-src"], policy("panel")["connect-src"]
    assert origin(env("system/erp")["VITE_API_URL"]) in erp
    assert origin(env("system/erp")["VITE_API_URL"]) in policy("erp")["font-src"], "the workspace theme's fonts"
    studio = re.search(r"VITE_STUDIO_API=(\S+)", DOCKERFILE).group(1)
    assert origin(studio) in erp, "the hosted Studio saves through this API"
    assert origin(env("website")["VITE_API_URL"]) in site and origin(env("website")["VITE_OWNER_API_URL"]) in site
    assert origin(env("website")["VITE_API_URL"]) in policy("site")["font-src"], "the theme fonts the sign-up wizard previews"
    assert origin(env("owner")["VITE_API_URL"]) in panel and origin(env("owner")["VITE_SYSTEM_API_URL"]) in panel
    assert origin(env("admin")["VITE_API_URL"]) in panel


def test_the_sites_inline_code_comes_from_its_build():
    copy = DOCKERFILE.index("COPY --from=build /repo/website/frontend/dist-csp/mizan-site-scripts.conf /etc/nginx/conf.d/")
    check = re.search(r"^\s*nginx -t\s*$", DOCKERFILE, re.M)
    assert check and copy < check.start(), "nginx -t needs $mizan_site_inline"
    prerender = (REPO / "website" / "frontend" / "scripts" / "prerender.mjs").read_text()
    assert '"dist-csp", "mizan-site-scripts.conf"' in prerender


def test_the_storefront_hosts_keep_the_apis_own_policy():
    # Shop pages carry the API's policy (website_api/routers/public_pages.py); a second one here
    # would be enforced on top of it.
    assert "Content-Security-Policy" not in STOREFRONT
