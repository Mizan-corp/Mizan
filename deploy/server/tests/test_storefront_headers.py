"""The public storefront hosts get the same gzip and privacy headers as every other Mizan host.

The per-workspace storefront server block is generated at build time (storefront-hosts.sh) and
did not include mizan-common.conf, so storefront pages went out uncompressed from nginx, with no
Referrer-Policy or Permissions-Policy and with nginx's version in Server. It now includes
mizan-storefront.conf: the parts of mizan-common.conf that fit a host whose pages the API
answers. X-Content-Type-Options, X-Frame-Options and Cache-Control stay the API's (adding them
here would send two of each, and $mizan_cache would mark the 7-day uploads no-cache).
"""
import re
import subprocess
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
COMMON = SERVER_DIR / "mizan-common.conf"
STOREFRONT = SERVER_DIR / "mizan-storefront.conf"
STOREFRONT_HOSTS = SERVER_DIR / "storefront-hosts.sh"
DOCKERFILE = SERVER_DIR / "Dockerfile.web"


def _directives(text: str) -> list[str]:
    """Each nginx directive as one line, comments dropped and continuation lines joined."""
    text = re.sub(r"#[^\n]*", "", text)
    return [" ".join(d.split()) + ";" for d in text.split(";") if d.strip()]


def _generated() -> str:
    return subprocess.run(["sh", str(STOREFRONT_HOSTS), "{slug}-c.allmizan.live"],
                          capture_output=True, text=True, check=True).stdout


def test_the_storefront_block_includes_the_shared_snippet():
    block = _generated()
    assert "include /etc/nginx/mizan-storefront.conf;" in block
    # At server level, before any location: every location inherits it.
    assert block.index("include /etc/nginx/mizan-storefront.conf;") < block.index("location ")


def test_the_snippet_carries_gzip_and_the_privacy_headers():
    lines = _directives(STOREFRONT.read_text())
    for needed in ("server_tokens off;", "gzip on;", "gzip_vary on;", "gzip_proxied any;",
                   'add_header Referrer-Policy "strict-origin-when-cross-origin" always;',
                   'add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;'):
        assert needed in lines, needed


def test_the_snippet_never_doubles_what_the_api_sends_or_touches_caching():
    text = " ".join(_directives(STOREFRONT.read_text()))
    for header in ("X-Content-Type-Options", "X-Frame-Options", "Cache-Control"):
        assert header not in text, f"{header} is the API's: nginx would send a second one"
    assert "gzip_static" not in text, "no prebuilt .gz files behind the proxy"
    assert not any(d.startswith("location ") for d in _directives(STOREFRONT.read_text()))


def test_the_shared_lines_match_mizan_common_conf():
    common = _directives(COMMON.read_text())
    for line in _directives(STOREFRONT.read_text()):
        if line == "gzip_proxied any;":
            continue  # only the proxied storefront needs it
        if line.startswith("add_header Permissions-Policy "):
            continue  # per host in mizan-common.conf: test_permissions_policy.py
        assert line in common, f"drifted from mizan-common.conf: {line}"


def test_the_image_ships_the_snippet_before_it_generates_the_block():
    text = DOCKERFILE.read_text()
    copy = re.search(r"^COPY [^\n]*(?:\\\n[^\n]*)*mizan-storefront\.conf[^\n]*/etc/nginx/", text, re.MULTILINE)
    assert copy is not None, "Dockerfile.web does not copy mizan-storefront.conf to /etc/nginx/"
    assert copy.start() < text.index("storefront-hosts \"$PUBLIC_SITE_HOST_PATTERN\""), (
        "the snippet must be in place before the block that includes it is checked with nginx -t")
