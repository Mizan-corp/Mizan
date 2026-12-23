"""Every kit-built contact form asks for a phone, so the owner can WhatsApp the visitor back.

The Simple Studio kit, the Website tab's page kits and the Studio's contact_form preset all
write the form block with field_phone on. The field stays optional (render.py renders it
without `required`) and is labelled «رقم الموبايل» on an Arabic page.
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import page_kits, tech_kit  # noqa: E402
from app.platform.site.simple import kit  # noqa: E402

PRESETS = (Path(__file__).resolve().parents[3]
           / "erp/frontend/src/platform/site/studio/nativePresets.ts")


def forms(node):
    if isinstance(node, dict):
        if node.get("type") == "form":
            yield node
        for child in node.get("children") or []:
            yield from forms(child)
        if "tree" in node:
            yield from forms(node["tree"])
    elif isinstance(node, list):
        for child in node:
            yield from forms(child)


class KitContactFormsAskForAPhone(unittest.TestCase):
    def test_the_simple_studio_kit(self):
        answers = {"name": {"ar": "وريا", "en": "Wirya"}, "languages": ["ar", "en"], "activity": "retail",
                   "sells": {"products": False, "services": False, "track": False, "accounts": False}}
        tree = kit.build_contact(answers, {}, {}, ["home", "contact"])
        found = list(forms(tree))
        self.assertEqual(len(found), 1)
        self.assertIs(found[0]["settings"]["desktop"]["field_phone"], True)
        self.assertEqual(kit.PRESETS["form"]["ar"]["phone_label"], "رقم الموبايل")

    def test_the_website_tabs_page_kits(self):
        for name, pages in (("general", page_kits.make_pages("kit")),
                            ("tech", tech_kit.make_tech_pages("kit"))):
            found = list(forms(pages))
            with self.subTest(kit=name):
                self.assertTrue(found)
                for form in found:
                    self.assertIs(form["settings"]["desktop"]["field_phone"], True)

    def test_the_studios_contact_form_preset(self):
        line = next(ln for ln in PRESETS.read_text(encoding="utf-8").splitlines()
                    if "kind==='contact_form'" in ln)
        self.assertIn("field_phone:true", line)
        self.assertIn("phone_label:'رقم الموبايل'", line)


if __name__ == '__main__':
    unittest.main()
