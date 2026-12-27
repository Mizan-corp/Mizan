"""Owner trial, 23 Dec (Wirya proof workspace): the brand per language, phone numbers in Arabic
lines, and the page title printed twice.

- The English header showed the Arabic shop name: the header brand was one string. It now has a
  per-language name (header.brand_labels {ar?, en?}); the plain brand stays the name every
  language without its own shows, so a saved theme renders exactly as before.
- The footer's WhatsApp line read «201067790350+»: in an Arabic line the bidi algorithm moves a
  leading + behind the digits. The renderer isolates phone numbers left to right.
- The Simple kit never writes a page whose level-1 title is followed directly by a function
  block with a title of its own (the services page printed «الخدمات» then «خدماتنا»).
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException  # noqa: E402

from app.platform.site import service  # noqa: E402
from app.platform.site.render import _isolate_phones, _theme_chrome, render_page  # noqa: E402
from app.platform.site.simple import kit  # noqa: E402
from app.platform.site.simple.site_kit import site_kit  # noqa: E402

LOGO = "https://cdn.example.com/logo.svg"
HEADER = {"brand": "وريا", "brand_labels": {"en": "Wirya"}}


class BrandPerLanguage(unittest.TestCase):
    def test_the_english_page_shows_the_english_name(self):
        head_en, _ = _theme_chrome({"header": HEADER}, lang="en")
        head_ar, _ = _theme_chrome({"header": HEADER}, lang="ar")
        self.assertIn('<span class="mz-site-brand">Wirya</span>', head_en)
        self.assertNotIn("وريا", head_en)
        self.assertIn('<span class="mz-site-brand">وريا</span>', head_ar)

    def test_a_language_without_its_own_name_shows_the_one_name(self):
        head, _ = _theme_chrome({"header": {"brand": "وريا"}}, lang="en")
        self.assertIn('<span class="mz-site-brand">وريا</span>', head)
        head, _ = _theme_chrome({"header": {"brand": "", "brand_labels": {"ar": "وريا"}}}, lang="en")
        self.assertIn('<span class="mz-site-brand">وريا</span>', head)

    def test_the_logo_alt_follows_the_page_language(self):
        head, _ = _theme_chrome({"header": {**HEADER, "logo": LOGO}}, lang="en")
        self.assertIn('alt="Wirya"', head)
        head, _ = _theme_chrome({"header": {**HEADER, "logo": LOGO}}, lang="ar")
        self.assertIn('alt="وريا"', head)

    def test_settings_keep_the_names_and_refuse_bad_ones(self):
        out = service.check_settings({"header": {"brand": "وريا", "brand_labels": {"en": " Wirya ", "ar": ""}}})
        self.assertEqual(out["header"]["brand_labels"], {"en": "Wirya"})
        self.assertNotIn("brand_labels", service.check_settings({"header": {"brand": "وريا"}})["header"])
        for bad in ({"fr": "Wirya"}, {"en": "x" * 81}, {"en": 3}, "Wirya"):
            with self.subTest(bad=bad), self.assertRaises(HTTPException) as caught:
                service.check_settings({"header": {"brand": "وريا", "brand_labels": bad}})
            self.assertEqual(caught.exception.detail, "اسم المتجر غير صالح")


class PhoneNumbersReadAsWritten(unittest.TestCase):
    def test_the_footer_line_isolates_the_number(self):
        _, foot = _theme_chrome({"footer": {"lines": [{"ar": "واتساب: +201067790350", "en": "WhatsApp: +201067790350"}]}},
                                lang="ar")
        self.assertIn('<span>واتساب: <bdi dir="ltr">+201067790350</bdi></span>', foot)

    def test_spaced_and_local_numbers_too_and_nothing_else(self):
        self.assertEqual(_isolate_phones("هاتف: 010 6779 0350 · info@x.live"),
                         'هاتف: <bdi dir="ltr">010 6779 0350</bdi> · info@x.live')
        self.assertEqual(_isolate_phones("Call +20 (10) 677-90350"), 'Call <bdi dir="ltr">+20 (10) 677-90350</bdi>')
        self.assertEqual(_isolate_phones("كلمنا على 01067790350."), 'كلمنا على <bdi dir="ltr">01067790350</bdi>.')
        for text in ("السعر 43,200.00 ج.م", "37,495 EGP", "1440000 ج.م", "مفتوح 24 ساعة", "كود 12345",
                     "Order ORD-202612-4919", "0.0000001"):
            with self.subTest(text=text):
                self.assertEqual(_isolate_phones(text), text)

    def test_a_text_block_isolates_numbers_in_its_text_never_in_its_tags(self):
        tree = {"id": "n_root0001", "type": "section", "settings": {}, "content": {}, "children": [
            {"id": "n_row00001", "type": "columns", "settings": {}, "content": {}, "children": [
                {"id": "n_col00001", "type": "column", "settings": {}, "content": {}, "children": [
                    {"id": "n_text0001", "type": "text", "settings": {}, "content": {"ar": {
                        "html": '<p>واتساب: +201067790350 <a href="https://wa.me/201067790350">اكتب لنا</a></p>'}}}]}]}]}
        html = render_page(tree, "ar")
        self.assertIn('واتساب: <bdi dir="ltr">+201067790350</bdi>', html)
        self.assertIn('href="https://wa.me/201067790350"', html)


def _no_duplicate_title(tree) -> bool:
    """The Studio's duplicateTitle.ts rule: a level-1 heading followed directly by a titled
    function block prints the page's title twice."""
    leaves = []

    def walk(node):
        if node["type"] in ("section", "columns", "column", "card"):
            for child in node.get("children", []):
                walk(child)
        else:
            leaves.append(node)
    walk(tree)
    for i, node in enumerate(leaves[:-1]):
        if node["type"] == "heading" and node["settings"].get("desktop", {}).get("level") == 1:
            nxt = leaves[i + 1]
            if nxt["type"] in kit.PRESETS and any((c or {}).get("title") for c in nxt["content"].values()):
                return False
    return True


class KitPagesPrintTheirTitleOnce(unittest.TestCase):
    def answers(self, languages=("ar", "en")):
        return {"name": {"ar": "وريا", "en": "Wirya"}, "whatsapp": "01067790350",
                "logo": {"kind": "name", "style": "cairo"},
                "colors": {"primary": "#B3412A", "dark": "#2B1712", "background": "#FBEDE8", "card": "#FFFFFF",
                           "foreground": "#1A1A1A"},
                "languages": list(languages), "activity": "electronics",
                "sells": {"products": True, "services": True, "track": True, "accounts": True}}

    def test_no_kit_page_prints_its_title_twice(self):
        facts = {"has_inventory": True, "has_helpdesk": True, "has_tracking": True, "categories": [{"id": "c1", "name": "لابتوبات"}]}
        for languages in (("ar",), ("en",), ("ar", "en")):
            pages, _ = kit.build_pages(self.answers(languages), site_kit("electronics"), facts)
            for page in pages:
                with self.subTest(languages=languages, role=page["role"]):
                    self.assertTrue(_no_duplicate_title(page["tree"]))
            services = next(p for p in pages if p["role"] == "services")
            catalog = [n for n in _leaves(services["tree"]) if n["type"] == "services_catalog"][0]
            self.assertTrue(all("title" not in c for c in catalog["content"].values()))

    def test_the_rule_catches_the_old_services_page(self):
        p = kit._Page("services", ("ar",))
        old = p.root([p.band("head", [p.heading("head/title", lambda lang: "الخدمات", level=1)]),
                      p.band("catalog", [p.preset("catalog/block", "services_catalog")])])
        self.assertFalse(_no_duplicate_title(old))

    def test_the_header_carries_the_english_name_from_the_name_step(self):
        copy = site_kit("electronics")
        header = kit.build_settings(self.answers(), copy, ["home"], {"categories": []})["header"]
        self.assertEqual((header["brand"], header["brand_labels"]), ("وريا", {"en": "Wirya"}))
        same = dict(self.answers(), name={"ar": "Wirya", "en": "Wirya"})
        self.assertNotIn("brand_labels", kit.build_settings(same, copy, ["home"], {"categories": []})["header"])
        settings = service.check_settings(kit.build_settings(self.answers(), copy, ["home"], {"categories": []}))
        self.assertEqual(settings["header"]["brand_labels"], {"en": "Wirya"})


def _leaves(tree):
    if tree["type"] in ("section", "columns", "column", "card"):
        for child in tree.get("children", []):
            yield from _leaves(child)
    else:
        yield tree


if __name__ == "__main__":
    unittest.main()
