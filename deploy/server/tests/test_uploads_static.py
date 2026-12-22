"""The web image serves uploaded files as bytes.

Uploaded images (site images, product photos, book covers) are written by the API
to /data/uploads. The web container is the only process that answers the browser,
so it has to serve that path itself: when /uploads/ fell through to the app
server the browser got the SPA shell with a 200 and every uploaded image
rendered as a broken icon.

These checks pin the three parts of that fix: the static location in the ERP
server block, the same location in the generated per-workspace storefront block,
and the volume that makes the files visible inside the web container.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
NGINX_CONF = SERVER_DIR / "nginx.conf"
STOREFRONT_HOSTS = SERVER_DIR / "storefront-hosts.sh"
COMPOSE = SERVER_DIR / "compose.yaml"


def _uploads_location(text: str) -> str | None:
    match = re.search(r"location \^~ /uploads/ \{[^}]*\}", text)
    return match.group(0) if match else None


def test_erp_block_serves_uploads_statically():
    block = _uploads_location(NGINX_CONF.read_text())
    assert block is not None, "nginx.conf has no /uploads/ location"
    assert "alias /data/uploads/;" in block
    assert "try_files $uri =404;" in block, "a missing file must be a 404, never the app shell"


def test_generated_storefront_block_serves_uploads_statically():
    result = subprocess.run(
        ["sh", str(STOREFRONT_HOSTS), "{slug}-c.allmizan.live"],
        capture_output=True,
        text=True,
        check=True,
    )
    block = _uploads_location(result.stdout)
    assert block is not None, "the generated storefront block has no /uploads/ location"
    assert "alias /data/uploads/;" in block
    assert "try_files $uri =404;" in block


def test_storefront_generator_stays_valid_shell():
    # The block is emitted through an unquoted heredoc: a bare $uri would be
    # expanded by the shell (and fails under set -u), so the generated config
    # must still carry the literal nginx variable.
    result = subprocess.run(
        ["sh", str(STOREFRONT_HOSTS), "{slug}-c.allmizan.live"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "try_files $uri =404;" in result.stdout


def test_web_containers_see_the_uploads_volume():
    # The two-slot layout declares each role once, in a YAML anchor (x-web/x-api), and both slots
    # take it with <<: *web / <<: *api. Checking for a service literally named `web` is what left
    # this test red on master after the cutover: the volume was still mounted, under a new name.
    text = COMPOSE.read_text()
    web = re.search(r"^x-web: &web\n(?:.*\n)*?(?=^\S)", text, re.MULTILINE)
    assert web is not None, "compose.yaml has no x-web anchor"
    assert "/srv/data/mizan/uploads:/data/uploads:ro" in web.group(0), (
        "the web slots must mount the uploads volume read-only, "
        "otherwise /uploads/ has nothing to serve"
    )
    for slot in ("web-a", "web-b"):
        assert re.search(r"^  %s:\n    <<: \*web\b" % slot, text, re.MULTILINE), (
            f"{slot} does not take the x-web anchor, so it may not see /data/uploads"
        )
    api = re.search(r"^x-api: &api\n(?:.*\n)*?(?=^\S)", text, re.MULTILINE)
    assert api is not None, "compose.yaml has no x-api anchor"
    assert "/srv/data/mizan/uploads:/data/uploads" in api.group(0), (
        "web and api must mount the same host directory"
    )
    for slot in ("api-a", "api-b"):
        assert re.search(r"^  %s:\n    <<: \*api\b" % slot, text, re.MULTILINE), (
            f"{slot} does not take the x-api anchor"
        )


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
