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
API_DOCKERFILE = REPO / "deploy" / "server" / "Dockerfile.api"


def generate(pattern: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["sh", str(SCRIPT), pattern], capture_output=True, text=True, check=True
    )


class StorefrontHostsTest(unittest.TestCase):
    def test_pattern_block_proxies_the_host_to_the_api(self):
        out = generate("{slug}-c.allmizan.live").stdout
        self.assertIn("server_name ~^[a-z0-9][a-z0-9-]*-c\\.allmizan\\.live$;", out)
        self.assertIn("set $mizan_api api:8000;", out)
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

    def test_the_runtime_files_are_static_kept_a_year_and_else_the_api_s(self):
        # ADR-021 D10: /_m/<hash>/ from the web image; what it lacks (a newer release's styles)
        # from the API, which builds the same files.
        out = generate("{slug}-c.allmizan.live").stdout
        block = out[out.index("location ^~ /_m/ {"):]
        block = block[:block.index("}")]
        self.assertIn("root /srv/web;", block)
        self.assertIn("try_files $uri @mizan_api;", block)
        self.assertIn('add_header Cache-Control "public, max-age=31536000, immutable" always;', block)
        self.assertIn('add_header X-Content-Type-Options "nosniff" always;', block)
        # Its own add_header would drop the server's headers; the snippet comes again.
        self.assertIn("include /etc/nginx/mizan-storefront.conf;", block)
        self.assertLess(out.index("location ^~ /_m/"), out.index("location / {"))
        fallback = out[out.index("location @mizan_api {"):]
        self.assertIn("proxy_pass http://$mizan_api;", fallback[:fallback.index("}")])

    def test_the_images_carry_the_runtime(self):
        web = DOCKERFILE.read_text()
        self.assertIn("-w system/site-runtime", web)
        self.assertIn("RUN npm run build -w system/site-runtime", web)
        self.assertIn("COPY --from=build /repo/system/site-runtime/dist /repo/system/site-runtime/dist", web)
        self.assertIn("RUN python -S /repo/system/core/backend/app/platform/site/runtime_files.py publish /out", web)
        self.assertIn("COPY --from=site-files /out/_m /srv/web/_m", web)
        # The API names the same addresses: it hashes the same sources.
        api = API_DOCKERFILE.read_text()
        self.assertIn("COPY system/site-runtime /srv/mizan/system/site-runtime", api)
        self.assertIn("MIZAN_SITE_RUNTIME=/srv/mizan/system/site-runtime", api)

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
