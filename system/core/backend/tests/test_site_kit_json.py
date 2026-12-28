"""Every activity's site_kit.json stays within the bounds the page and settings validators hold
(ADR-017 D2.1). Phase 1 ships general, retail and healthcare."""
import json
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.platform.site.simple import site_kit as sk  # noqa: E402


class SiteKitFiles(unittest.TestCase):
    def test_phase_one_activities_ship_a_kit(self):
        self.assertTrue({"general", "retail", "healthcare"} <= set(sk.kit_files()))

    def test_a_removed_activity_reads_the_copy_of_the_one_it_became(self):
        # Sites built with the wizard keep the activity they picked in their saved answers.
        self.assertEqual(sk.site_kit("maintenance"), sk.site_kit("electronics"))
        self.assertEqual(sk.site_kit("salon"), sk.site_kit("general"))

    def test_every_file_is_within_bounds(self):
        for activity, path in sk.kit_files().items():
            with self.subTest(activity=activity):
                value = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(sk.site_kit_problems(value), [])
                self.assertEqual(value["activity"], activity)

    def test_the_bounds_fit_the_validators(self):
        from app.framework.manifest import PAGE_BLOCKS
        self.assertLessEqual(sk.LIMITS["why_item"], 120)            # icon_list item text
        self.assertLessEqual(sk.LIMITS["why_title"], PAGE_BLOCKS["heading"]["content"]["text"][1])
        self.assertLessEqual(sk.LIMITS["policy_title"], 120)        # page titles
        self.assertLessEqual(sk.LIMITS["services_label"], 40)       # header link labels
        self.assertLessEqual(sk.LIMITS["policy_body"] + 7, PAGE_BLOCKS["text"]["content"]["html"][1])

    def test_a_file_out_of_bounds_is_refused(self):
        value = json.loads(sk.kit_files()["general"].read_text(encoding="utf-8"))
        value["why"][0]["en"] = "x" * 121
        self.assertTrue(sk.site_kit_problems(value))
        value = json.loads(sk.kit_files()["general"].read_text(encoding="utf-8"))
        value["why"][0]["icon"] = "Rocket"
        self.assertTrue(sk.site_kit_problems(value))
        value = json.loads(sk.kit_files()["general"].read_text(encoding="utf-8"))
        value["policies"]["privacy"]["body"]["ar"] = "<script>"
        self.assertTrue(sk.site_kit_problems(value))
        value = json.loads(sk.kit_files()["general"].read_text(encoding="utf-8"))
        del value["policies"]["warranty"]
        self.assertTrue(sk.site_kit_problems(value))

    def test_healthcare_sells_services_and_no_products_by_default(self):
        self.assertEqual(sk.site_kit("healthcare")["sells"],
                         {"products": False, "services": True, "track": False, "accounts": False})

    def test_a_caller_cannot_change_the_cached_copy(self):
        sk.site_kit("retail")["why"].clear()
        self.assertEqual(len(sk.site_kit("retail")["why"]), 3)


if __name__ == '__main__':
    unittest.main()
