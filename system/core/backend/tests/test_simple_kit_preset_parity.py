"""The kit's copy of the Studio's bilingual presets matches nativePresets.ts (ADR-017 D2.1).

The kit writes the same interactive blocks the Studio inserts (cart, checkout, the contact
form, services, tracking, accounts). This parses every `both(type,{en},{ar})` preset from the TS
the way test_preset_default_titles.py does and fails when kit.PRESETS drifts from it, so a kit
page and a Studio-built page never say different things.
"""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.platform.site.simple import kit  # noqa: E402

PRESETS = (Path(__file__).resolve().parents[3]
           / "erp/frontend/src/platform/site/studio/nativePresets.ts")


def _fields(body: str) -> dict:
    return dict(re.findall(r"(?<![a-z_])([a-z_]+):'((?:[^'\\]|\\.)*)'", body))


def studio_presets() -> list[tuple[str, dict, dict]]:
    """[(block type, en, ar)] for every bilingual preset block in the TS, in file order."""
    source = PRESETS.read_text(encoding="utf-8")
    return [(ntype, _fields(en), _fields(ar))
            for ntype, en, ar in re.findall(r"both\('([a-z_]+)',\{(.*?)\},\{(.*?)\}", source)]


class KitPresetsMatchTheStudio(unittest.TestCase):
    def test_the_ts_still_has_bilingual_presets(self):
        self.assertGreaterEqual(len(studio_presets()), 10)

    def test_every_block_preset_is_the_studios(self):
        studio = {ntype: (en, ar) for ntype, en, ar in studio_presets() if ntype not in ("heading", "text")}
        for key, copy in kit.PRESETS.items():
            if key in ("contact_heading", "contact_text"):
                continue
            with self.subTest(preset=key):
                self.assertIn(key, studio)
                self.assertEqual((copy["en"], copy["ar"]), studio[key])

    def test_the_contact_forms_heading_and_line_are_the_studios(self):
        studio = studio_presets()
        heading = [(en, ar) for ntype, en, ar in studio if ntype == "heading"]
        line = [(en, ar) for ntype, en, ar in studio if ntype == "text"]
        self.assertIn((kit.PRESETS["contact_heading"]["en"], kit.PRESETS["contact_heading"]["ar"]), heading)
        self.assertIn((kit.PRESETS["contact_text"]["en"], kit.PRESETS["contact_text"]["ar"]), line)


if __name__ == '__main__':
    unittest.main()
