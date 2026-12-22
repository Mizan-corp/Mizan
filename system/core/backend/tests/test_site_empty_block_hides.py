"""An element with no copy in the served language hides, and its containers collapse behind it.

_content keeps only the active language, so a block whose copy is written in English alone
has nothing to print on the Arabic render. It used to print an empty element that still
carried its padding and gap, which is a band of blank space: nine of them on the Arabic home
of allwirya-rebuild-test. The block now hides, a container whose children all hid hides with
them, and the kinds that carry no author copy at all keep rendering.
"""
import unittest

from app.platform.site import render


def _node(ntype, content=None, settings=None, children=None, node_id="n_00000001"):
    node = {"id": node_id, "type": ntype, "content": content or {},
            "settings": {"desktop": settings or {}}}
    if children is not None:
        node["children"] = children
    return node


def _render(node, lang="ar"):
    return render._render_node(node, lang, "desktop")


def _heading(text, node_id="n_00000001"):
    return _node("heading", {"ar": {"text": text}}, {"level": 2}, node_id=node_id)


class CopyBlocksHide(unittest.TestCase):
    def test_an_untranslated_heading_hides(self):
        node = _node("heading", {"en": {"text": "Devices & parts"}})
        self.assertEqual(_render(node), "")

    def test_a_heading_with_blank_copy_hides(self):
        self.assertEqual(_render(_node("heading", {"ar": {"text": "   "}})), "")

    def test_an_untranslated_text_block_hides(self):
        node = _node("text", {"en": {"html": "<p>From EGP 37,495</p>"}})
        self.assertEqual(_render(node), "")

    def test_a_text_block_with_empty_html_hides(self):
        self.assertEqual(_render(_node("text", {"ar": {"html": ""}})), "")

    def test_an_icon_list_with_no_icons_hides(self):
        self.assertEqual(_render(_node("icon_list", {"ar": {"items": []}})), "")
        # A row with no icon draws nothing, so the list has nothing to show either.
        rows = {"ar": {"items": [{"text": "Data recovery"}]}}
        self.assertEqual(_render(_node("icon_list", rows)), "")

    def test_a_gallery_with_no_images_hides(self):
        self.assertEqual(_render(_node("gallery", {"ar": {"images": []}})), "")

    def test_an_untranslated_button_hides(self):
        node = _node("button", {"en": {"label": "Browse category", "href": "/products"}})
        self.assertEqual(_render(node), "")

    def test_the_same_blocks_still_render_in_their_own_language(self):
        self.assertIn("<h2 class=\"mz-heading\"", _render(_heading("الأجهزة")))
        self.assertIn("<p>يبدأ من 37,495</p>", _render(_node("text", {"ar": {"html": "<p>يبدأ من 37,495</p>"}})))
        icons = {"ar": {"items": [{"icon": "Check", "text": "استرجاع الملفات"}]}}
        self.assertIn("mz-icon-list", _render(_node("icon_list", icons)))
        gallery = {"ar": {"images": [{"src": "https://cdn.example.com/a.webp"}]}}
        self.assertIn("<img", _render(_node("gallery", gallery)))
        button = {"ar": {"label": "عرض الكل", "href": "/products"}}
        self.assertIn(">عرض الكل</a>", _render(_node("button", button)))


class KindsWithoutCopyKeepRendering(unittest.TestCase):
    """These blocks draw from a setting, a token or their children, never from author copy,
    so the guard must leave them alone."""

    def test_an_icon_renders(self):
        out = _render(_node("icon", settings={"icon": "Check"}))
        self.assertIn("mz-icon-badge", out)

    def test_a_spacer_renders(self):
        self.assertIn("mz-spacer", _render(_node("spacer")))

    def test_a_divider_renders(self):
        self.assertIn("mz-divider", _render(_node("divider")))

    def test_an_image_with_a_src_renders_even_when_only_the_other_language_has_it(self):
        node = _node("image", {"en": {"src": "https://cdn.example.com/a.webp"}})
        self.assertIn("<img class=\"mz-image\"", _render(node))

    def test_an_image_with_an_art_token_renders(self):
        out = _render(_node("image", settings={"art": "sculpture"}))
        self.assertIn("mz-art mz-art-sculpture", out)

    def test_a_card_holding_only_children_renders(self):
        card = _node("card", children=[_node("spacer", node_id="n_00000002")])
        self.assertIn('<div class="mz-card">', _render(card))


class ContainersCollapse(unittest.TestCase):
    def test_a_section_whose_only_child_hid_hides(self):
        section = _node("section", children=[
            _node("heading", {"en": {"text": "Devices & parts"}}, node_id="n_00000002")])
        self.assertEqual(_render(section), "")

    def test_the_collapse_reaches_up_through_nested_containers(self):
        tree = _node("section", children=[
            _node("columns", children=[
                _node("column", children=[
                    _node("text", {"en": {"html": "<p>From EGP 265</p>"}}, node_id="n_00000004")],
                    node_id="n_00000003")], node_id="n_00000002")])
        self.assertEqual(_render(tree), "")

    def test_a_card_whose_children_all_hid_hides(self):
        card = _node("card", children=[
            _node("heading", {"en": {"text": "Storage"}}, node_id="n_00000002")])
        self.assertEqual(_render(card), "")

    def test_a_container_with_no_children_still_renders(self):
        # An empty block an author just dropped in stays visible in the Studio.
        self.assertIn('<section class="mz-section">', _render(_node("section", children=[])))
        self.assertIn('<div class="mz-card">', _render(_node("card", children=[])))

    def test_a_container_keeps_the_child_that_did_render(self):
        section = _node("section", children=[
            _heading("الأجهزة", node_id="n_00000002"),
            _node("heading", {"en": {"text": "Devices & parts"}}, node_id="n_00000003")])
        out = _render(section)
        self.assertIn("الأجهزة", out)
        self.assertNotIn("Devices &amp; parts", out)
        self.assertEqual(out.count('class="mz-heading"'), 1)


class ThePageReadsShorterInsteadOfBlank(unittest.TestCase):
    def _tree(self):
        return _node("section", children=[
            _node("columns", children=[
                _node("column", children=[
                    _heading("أجهزة وقطع غيار", node_id="n_00000004"),
                    _node("heading", {"en": {"text": "Devices & parts"}}, node_id="n_00000005"),
                    _node("text", {"ar": {"html": "<p>لابتوبات وذاكرة وتخزين.</p>"}},
                          node_id="n_00000006"),
                    _node("text", {"en": {"html": "<p>From EGP 265</p>"}}, node_id="n_00000007"),
                ], node_id="n_00000003")], node_id="n_00000002")], node_id="n_00000001")

    def test_the_arabic_render_prints_only_what_is_written_in_arabic(self):
        page = render.render_page(self._tree(), lang="ar")
        self.assertIn("أجهزة وقطع غيار", page)
        self.assertIn("لابتوبات وذاكرة وتخزين.", page)
        self.assertNotIn("Devices &amp; parts", page)
        self.assertNotIn("From EGP 265", page)
        self.assertEqual(page.count('class="mz-heading"'), 1)
        self.assertEqual(page.count('class="mz-text"'), 1)

    def test_the_english_render_shows_the_arabic_it_has_no_english_for(self):
        # The owner's decision (ADR-017 Phase 2): untranslated text reads in Arabic on the
        # English page instead of hiding; test_site_english_shows_arabic.py has the details.
        page = render.render_page(self._tree(), lang="en")
        self.assertIn("Devices &amp; parts", page)
        self.assertIn("From EGP 265", page)
        self.assertIn('<h2 lang="ar" class="mz-heading" dir="auto">أجهزة وقطع غيار</h2>', page)
        self.assertIn('<div lang="ar" dir="rtl" class="mz-text"><p>لابتوبات وذاكرة وتخزين.</p></div>', page)
        self.assertEqual(page.count('class="mz-heading"'), 2)

    def test_a_page_with_nothing_in_the_served_language_has_no_empty_sections(self):
        tree = _node("section", children=[
            _node("columns", children=[
                _node("column", children=[
                    _node("heading", {"en": {"text": "Devices & parts"}}, {"level": 2},
                          node_id="n_00000004")], node_id="n_00000003")], node_id="n_00000002")])
        page = render.render_page(tree, lang="ar")
        self.assertNotIn('class="mz-section"', page)
        self.assertNotIn("mz-heading", page)


if __name__ == "__main__":
    unittest.main()
