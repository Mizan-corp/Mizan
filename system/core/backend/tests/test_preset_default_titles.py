"""An interactive block's title that is still the Studio preset's own line reads in the page language.

Blocks inserted before the presets were bilingual carry their title (and the request form's
intro) in English only. On the Arabic page the title fell back to that English line, so the live
proof tenant showed "Our services" and "Checkout" under Arabic page headings. That line is the
Studio's untouched default, not copy the owner wrote, so it renders as the preset's Arabic line
(and an untouched Arabic default renders as the English one on the English page). Text the
owner wrote still falls back as it is. Nothing saved is rewritten.

render._PRESET_COPY mirrors nativePresets.ts; the sync test below parses the TS so the two
cannot drift.
"""
import re
import unittest
from pathlib import Path

from app.platform.site import render
from app.platform.site.render import render_page

PRESETS = (Path(__file__).resolve().parents[3]
           / "erp/frontend/src/platform/site/studio/nativePresets.ts")
KEYS = ("title", "intro")


def _studio_preset_copy() -> dict:
    """{block type: {key: (ar, en)}} for every bilingual preset block, read from the TS."""
    source = PRESETS.read_text(encoding="utf-8")
    found: dict = {}
    for ntype, en, ar in re.findall(r"both\('([a-z_]+)',\{(.*?)\},\{(.*?)\}", source):
        for key in KEYS:
            pick = lambda body: re.search(rf"(?<![a-z_]){key}:'([^']*)'", body)  # noqa: E731
            en_m, ar_m = pick(en), pick(ar)
            if en_m and ar_m:
                found.setdefault(ntype, {})[key] = (ar_m.group(1), en_m.group(1))
    return found


def _page(ntype: str, content: dict) -> dict:
    return {"id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
            "children": [{"id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
                          "children": [{"id": "n_col001", "type": "column", "settings": {}, "content": {},
                                        "children": [{"id": "n_block01", "type": ntype,
                                                      "settings": {"desktop": {}}, "content": content}]}]}]}


class TheTableMatchesTheStudio(unittest.TestCase):
    def test_the_server_table_is_the_presets_title_and_intro(self):
        # Interactive blocks only: a heading or text block does not use _block_copy.
        studio = {t: v for t, v in _studio_preset_copy().items() if t not in ("heading", "text")}
        self.assertTrue(studio, "no bilingual presets found in nativePresets.ts")
        self.assertEqual(render._PRESET_COPY, studio)


PRESET_COPY_TS = PRESETS.with_name("presetCopy.ts")


def _studio_copy_table() -> dict:
    """presetCopy.ts's PRESET_COPY, which the Studio's missing-language count reads."""
    source = PRESET_COPY_TS.read_text(encoding="utf-8")
    body = source[source.index("PRESET_COPY"):source.index("};")]
    found: dict = {}
    for ntype, entries in re.findall(r"([a-z_]+): \{(.*?)\}(?:,|\s*$)", body, re.S):
        for key, ar, en in re.findall(r"([a-z_]+): \['([^']*)', '([^']*)'\]", entries):
            found.setdefault(ntype, {})[key] = (ar, en)
    return found


class TheStudiosCountReadsTheSameTable(unittest.TestCase):
    def test_the_studio_table_is_the_server_table(self):
        # The Studio must count an untouched default as translated exactly when the public
        # page prints it in the page language (the false «ناقصه النسخة العربية» warning).
        self.assertEqual(_studio_copy_table(), render._PRESET_COPY)


class AnUntouchedDefaultReadsInThePageLanguage(unittest.TestCase):
    def test_an_english_default_renders_its_arabic_on_the_arabic_page(self):
        for ntype, keys in render._PRESET_COPY.items():
            for key, (ar, en) in keys.items():
                with self.subTest(block=ntype, key=key):
                    out = render._block_copy({"type": ntype, "content": {"en": {key: en}}}, "ar", key, "c")
                    self.assertEqual(out, f'<p class="c">{ar}</p>')

    def test_an_arabic_default_renders_its_english_on_the_english_page(self):
        out = render._block_copy({"type": "checkout", "content": {"ar": {"title": "إتمام الطلب"}}}, "en", "title", "c")
        self.assertEqual(out, '<p class="c">Checkout</p>')

    def test_the_live_checkout_page_reads_arabic(self):
        html = render_page(_page("checkout", {"en": {"title": "Checkout", "name_label": "Name"}}), lang="ar",
                           checkout={"post_base": "/cart/site/checkout/checkout"})
        self.assertIn('<p class="mz-form-title">إتمام الطلب</p>', html)
        self.assertNotIn(">Checkout<", html)

    def test_the_live_services_page_reads_arabic(self):
        html = render_page(_page("service_request", {"en": {
            "title": "Request a service", "intro": "Tell us what you need and we will call you."}}),
            lang="ar", form_action_base="/forms/site/services", services={"items": []})
        self.assertIn('<p class="mz-form-title">اطلب خدمة</p>', html)
        self.assertIn('<p class="mz-form-note">أخبرنا بما تحتاجه وسنتصل بك.</p>', html)


class OwnerCopyIsUnchanged(unittest.TestCase):
    def test_edited_english_text_still_falls_back_as_english(self):
        out = render._block_copy({"type": "checkout", "content": {"en": {"title": "Pay on delivery"}}},
                                 "ar", "title", "c")
        self.assertEqual(out, '<p class="c" lang="en" dir="auto">Pay on delivery</p>')

    def test_a_near_match_is_the_owners_text(self):
        out = render._block_copy({"type": "checkout", "content": {"en": {"title": "Checkout "}}},
                                 "ar", "title", "c")
        self.assertIn('lang="en"', out)

    def test_the_page_languages_own_text_wins_even_when_it_is_the_default(self):
        both = {"en": {"title": "Checkout"}, "ar": {"title": "الدفع"}}
        self.assertEqual(render._block_copy({"type": "checkout", "content": both}, "ar", "title", "c"),
                         '<p class="c">الدفع</p>')
        self.assertEqual(render._block_copy({"type": "checkout", "content": both}, "en", "title", "c"),
                         '<p class="c">Checkout</p>')

    def test_a_block_type_without_a_preset_line_keeps_the_fallback(self):
        out = render._block_copy({"type": "cart", "content": {"en": {"intro": "Shopping cart"}}},
                                 "ar", "intro", "c")
        self.assertEqual(out, '<p class="c" lang="en" dir="auto">Shopping cart</p>')

    def test_saved_content_is_not_rewritten(self):
        node = {"type": "checkout", "content": {"en": {"title": "Checkout"}}}
        render._block_copy(node, "ar", "title", "c")
        self.assertEqual(node["content"], {"en": {"title": "Checkout"}})


if __name__ == "__main__":
    unittest.main()
