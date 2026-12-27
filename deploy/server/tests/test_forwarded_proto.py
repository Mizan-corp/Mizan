"""A shop visitor's https reaches the API as https.

TLS ends at Cloudflare. The edge (edge/nginx.conf) passes the tunnel's `X-Forwarded-Proto: https`
on. Shop hosts take one more hop: the web server's storefront block (storefront-hosts.sh) proxies to
the API, and it set `X-Forwarded-Proto $scheme`, its own scheme behind the edge, which is always http.
uvicorn trusts that header from the edge, so the API saw http and shop cookies lost Secure.
"""
import re
import subprocess
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
NGINX = SERVER_DIR / "nginx.conf"
EDGE = SERVER_DIR / "edge" / "nginx.conf"
STOREFRONT_HOSTS = SERVER_DIR / "storefront-hosts.sh"
COMPOSE = SERVER_DIR / "compose.yaml"


def _no_comments(text: str) -> str:
    return re.sub(r"#[^\n]*", "", text)


def _generated() -> str:
    return subprocess.run(["sh", str(STOREFRONT_HOSTS), "{slug}-c.allmizan.live"],
                          capture_output=True, text=True, check=True).stdout


def test_the_storefront_block_forwards_the_visitors_scheme():
    lines = re.findall(r"proxy_set_header\s+X-Forwarded-Proto\s+(\S+);", _no_comments(_generated()))
    assert lines, "the storefront block sets X-Forwarded-Proto for the API"
    assert set(lines) == {"$mizan_forwarded_proto"}, f"not the web server's own $scheme: {lines}"


def test_the_web_server_keeps_the_scheme_the_edge_forwarded():
    text = " ".join(_no_comments(NGINX.read_text()).split())
    block = re.search(r"map \$http_x_forwarded_proto \$mizan_forwarded_proto \{([^}]*)\}", text)
    assert block, "nginx.conf maps the incoming X-Forwarded-Proto"
    assert "default $http_x_forwarded_proto;" in block.group(1)
    assert '"" $scheme;' in block.group(1), "a request that did not come through the edge keeps its own scheme"


def test_the_edge_still_forwards_https():
    text = " ".join(_no_comments(EDGE.read_text()).split())
    assert re.search(r'map \$http_x_forwarded_proto \$mizan_proto \{ default \$http_x_forwarded_proto; "" https; \}', text)
    assert text.count("proxy_set_header X-Forwarded-Proto $mizan_proto;") == 2


def test_the_cloud_api_marks_every_cookie_secure():
    anchor = COMPOSE.read_text().split("x-api: &api", 1)[1].split("\n  volumes:", 1)[0]
    assert re.search(r"^\s+COOKIE_SECURE:\s*always\s*$", anchor, re.M), "compose.yaml's API slots set COOKIE_SECURE=always"
