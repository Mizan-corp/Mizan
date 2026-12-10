"""The per-workspace public storefront host block (deploy/server/storefront-hosts.sh).

A PUBLIC_SITE_HOST_PATTERN carrying {slug} makes the web image generate one
extra nginx server block: that host goes to the API (the anonymous visitor
route), the Studio illustrations a page references under /studio-assets/ are
served from the ERP static root instead of the proxy, and nothing else changes.
A literal pattern keeps today's behaviour: no block at all, so per-workspace
hosts still land on the ERP shell.
"""
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SCRIPT = REPO / "deploy" / "server" / "storefront-hosts.sh"
DOCKERFILE = REPO / "deploy" / "server" / "Dockerfile.web"


def generate(pattern: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["sh", str(SCRIPT), pattern], capture_output=True, text=True, check=True
    )


class StorefrontHostsTest(unittest.TestCase):
    def test_pattern_block_proxies_the_host_to_the_api(self):
        out = generate("{slug}-c.allmizan.live").stdout
        self.assertIn("server_name ~^[a-z0-9][a-z0-9-]*-c\\.allmizan\\.live$;", out)
        self.assertIn("set $mizan_api edge:8080;", out)
        self.assertIn("proxy_pass http://$mizan_api;", out)

    def test_studio_assets_are_static_and_win_over_the_proxy(self):
        out = generate("{slug}-c.allmizan.live").stdout
        self.assertIn("location ^~ /studio-assets/ {", out)
        self.assertIn("root /srv/web/system;", out)
        self.assertIn("try_files $uri =404;", out)
        self.assertLess(
            out.index("location ^~ /studio-assets/"),
            out.index("location / {"),
            "the static block must come before the proxy location",
        )

    def test_prefix_pattern_puts_the_label_after_the_prefix(self):
        out = generate("site-{slug}.example.com").stdout
        self.assertIn("server_name ~^site-[a-z0-9][a-z0-9-]*\\.example\\.com$;", out)

    def test_literal_pattern_keeps_the_erp_shell(self):
        done = generate("c.allmizan.live")
        self.assertEqual("", done.stdout.strip(), "a literal host emits no server block")
        self.assertIn("none", done.stderr)

    def test_the_web_image_builds_the_block_from_the_script(self):
        text = DOCKERFILE.read_text()
        self.assertIn('ARG PUBLIC_SITE_HOST_PATTERN="{slug}-c.allmizan.live"', text)
        self.assertIn("storefront-hosts", text)


if __name__ == "__main__":
    unittest.main()
