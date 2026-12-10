"""deploy/server/compose.yaml must say what homie actually runs.

The file is not a suggestion: it is the record of production. It had drifted - the live
host pins the Cloudflare tunnel and runs it over http2 with larger container limits, while
the repo still said :latest and carried the older limits. Anybody who copies the repo file
(a future release, a new machine, a restore) would have regressed the tunnel pin and its
protocol without noticing, because neither shows up until the tunnel drops.

So the three things that drifted are pinned here, and so is the rule that no image in this
file floats on :latest.
"""
import re
import unittest
from pathlib import Path

COMPOSE = Path(__file__).resolve().parents[4] / "deploy" / "server" / "compose.yaml"


def services():
    """Split the file into its top-level service blocks by indentation, without a YAML dep."""
    blocks, current = {}, None
    for line in COMPOSE.read_text().splitlines():
        top = re.match(r"^  ([a-z][a-z0-9_-]*):\s*$", line)
        if top:
            current = top.group(1)
            blocks[current] = []
            continue
        if current is not None:
            if line and not line.startswith("    ") and not line.startswith("  #"):
                current = None
                continue
            blocks[current].append(line)
    return {name: "\n".join(body) for name, body in blocks.items()}


class ComposeParityTest(unittest.TestCase):
    def setUp(self):
        self.services = services()

    def test_no_image_floats_on_latest(self):
        # A floating tag upgrades production on a restart, with no release behind it.
        images = re.findall(r"^\s+image:\s*(\S+)", COMPOSE.read_text(), re.MULTILINE)
        self.assertTrue(images)
        floating = [i for i in images if i.endswith(":latest") or ":" not in i.split("/")[-1]]
        self.assertEqual(floating, [], f"unpinned image tags: {floating}")

    def test_the_tunnel_is_pinned_to_the_release_production_runs(self):
        self.assertIn("image: cloudflare/cloudflared:2026.9.3", self.services["tunnel"])

    def test_the_tunnel_runs_over_http2_without_self_updates(self):
        command = re.search(r"command:\s*(.+)", self.services["tunnel"]).group(1)
        self.assertIn("--no-autoupdate", command)
        self.assertIn("--protocol http2", command)

    def test_container_limits_are_the_ones_production_runs(self):
        # The API and web slots share an anchor (x-api, x-web), so their limits are pinned on
        # the anchor; postgres, the tunnel and the edge carry their own.
        expected = {"postgres": "384m", "tunnel": "96m", "edge": "64m"}
        for name, limit in expected.items():
            found = re.search(r"mem_limit:\s*(\S+)", self.services[name]).group(1)
            self.assertEqual(found, limit, f"{name} mem_limit is {found}, production runs {limit}")
        text = COMPOSE.read_text()
        for anchor, limit in {"x-api": "512m", "x-web": "128m"}.items():
            block = re.search(rf"^{anchor}: &\w+\n(.*?)(?=^x-web:|^services:)", text, re.MULTILINE | re.DOTALL)
            self.assertIsNotNone(block, f"{anchor} anchor is gone")
            found = re.search(r"mem_limit:\s*(\S+)", block.group(1)).group(1)
            self.assertEqual(found, limit, f"{anchor} mem_limit is {found}, production runs {limit}")

    def test_the_api_is_told_which_commit_it_is(self):
        # /api/version reads this; without it the endpoint answers null on a real release.
        # It lives on the slot anchor, so each slot reports the tag it was started with.
        text = COMPOSE.read_text()
        api_anchor = re.search(r"^x-api: &\w+\n(.*?)(?=^x-web:)", text, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(api_anchor)
        self.assertIn("MIZAN_COMMIT:", api_anchor.group(1))


if __name__ == "__main__":
    unittest.main()
