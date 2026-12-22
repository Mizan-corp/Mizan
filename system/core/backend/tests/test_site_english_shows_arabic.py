"""On the English page, text the owner wrote only in Arabic shows in Arabic (ADR-017 Phase 2).

The owner's decision (Simple Studio phase-1 notes, ADR-017 open question 3): an untranslated
heading, paragraph, button, list or gallery reads in Arabic on the English site instead of hiding,
so a half-translated shop never loses its words. The element carries lang="ar" (and its own
direction unless it already takes it from its text), the same way an interactive block's title
line falls back (#400, #404). The Arabic page keeps hiding English-only copy, a value in the page's
own language always wins, and an interactive block's untouched preset line still reads as the
preset's line in the page language.
"""
import unittest

from app.platform.site import render


def _node(ntype, content, settings=None, node_id="n_00000001"):
    return {"id": node_id, "type": ntype, "content": content, "settings": {"desktop": settings or {}}}


def _en(node, **kw):
    return render._render_node(node, "en", "desktop", **kw)


class EnglishShowsArabic(unittest.TestCase):
    def test_a_heading(self):
        out = _en(_node("heading", {"ar": {"text": "أجهزة وقطع غيار"}}, {"level": 2}))
        self.assertIn('<h2 lang="ar" class="mz-heading" dir="auto">أجهزة وقطع غيار</h2>', out)

    def test_a_paragraph_takes_its_own_direction(self):
        out = _en(_node("text", {"ar": {"html": "<p>شحن لكل المحافظات</p>"}}))
        self.assertIn('<div lang="ar" dir="rtl" class="mz-text"><p>شحن لكل المحافظات</p></div>', out)

    def test_a_button_keeps_the_visitors_language_in_its_link(self):
        node = _node("button", {"ar": {"label": "تسوّق دلوقتي", "href": "/shop"}})
        out = _en(node, link_base="/site/wirya", link_lang="en")
        self.assertIn('lang="ar" dir="rtl"', out)
        self.assertIn("تسوّق دلوقتي", out)
        self.assertIn('href="/site/wirya/shop?lang=en"', out)

    def test_a_list_and_a_gallery(self):
        items = _en(_node("icon_list", {"ar": {"items": [{"icon": "Truck", "text": "توصيل سريع"}]}}))
        self.assertIn('<ul lang="ar" dir="rtl" class="mz-icon-list">', items)
        self.assertIn("توصيل سريع", items)
        gallery = _en(_node("gallery", {"ar": {"images": [{"src": "/uploads/a.png", "alt": "صورة"}]}}))
        self.assertIn('lang="ar"', gallery)
        self.assertIn('src="/uploads/a.png"', gallery)

    def test_blank_english_counts_as_missing(self):
        out = _en(_node("heading", {"ar": {"text": "عروض"}, "en": {"text": "  "}}))
        self.assertIn("عروض", out)

    def test_english_wins_when_it_is_written(self):
        out = _en(_node("heading", {"ar": {"text": "عروض"}, "en": {"text": "Offers"}}))
        self.assertIn("Offers", out)
        self.assertNotIn("عروض", out)
        self.assertNotIn('lang="ar"', out)

    def test_nothing_in_either_language_still_hides(self):
        self.assertEqual(_en(_node("heading", {"ar": {"text": ""}})), "")
        self.assertEqual(_en(_node("heading", {})), "")

    def test_a_container_of_arabic_only_copy_no_longer_collapses(self):
        section = {"id": "n_00000010", "type": "section", "content": {}, "settings": {"desktop": {}},
                   "children": [_node("heading", {"ar": {"text": "من منتجاتنا"}}, node_id="n_00000011")]}
        out = _en(section)
        self.assertIn('class="mz-section"', out)
        self.assertIn("من منتجاتنا", out)


class TheArabicPageIsUnchanged(unittest.TestCase):
    def test_english_only_copy_still_hides_on_the_arabic_page(self):
        node = _node("heading", {"en": {"text": "Devices & parts"}})
        self.assertEqual(render._render_node(node, "ar", "desktop"), "")


class ConsistentWithThePresetRule(unittest.TestCase):
    def test_an_untouched_preset_title_still_reads_in_the_page_language(self):
        # #404: an interactive block's own title that is still the preset's Arabic line
        # prints the preset's English line on the English page, not the Arabic one.
        out = render._block_copy({"type": "services_catalog", "content": {"ar": {"title": "خدماتنا"}}},
                                 "en", "title", "c")
        self.assertEqual(out, '<p class="c">Our services</p>')

    def test_an_owner_written_title_falls_back_with_its_own_language(self):
        out = render._block_copy({"type": "services_catalog", "content": {"ar": {"title": "خدمات الصيانة"}}},
                                 "en", "title", "c")
        self.assertEqual(out, '<p class="c" lang="ar" dir="auto">خدمات الصيانة</p>')


if __name__ == "__main__":
    unittest.main()
