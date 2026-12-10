"""A node with no copy in the active language hides.

A served page never prints the other language: an element with no variant in the
page's language drops out instead of showing copy in a language the visitor did
not ask for (and instead of showing the block's authoring prompt).
"""
import unittest

from app.platform.site.render import _content, _drop_seeded_page_title


class ContentLanguageFallback(unittest.TestCase):
    def test_arabic_view_hides_english_copy(self):
        node = {"content": {"en": {"text": "Laptops"}, "ar": {}}}
        self.assertEqual(_content(node, "ar"), {})

    def test_missing_language_hides_the_other_one(self):
        node = {"content": {"en": {"text": "Laptops"}}}
        self.assertEqual(_content(node, "ar"), {})

    def test_the_active_language_wins_when_it_has_copy(self):
        node = {"content": {"en": {"text": "Laptops"}, "ar": {"text": "لابتوبات"}}}
        self.assertEqual(_content(node, "ar"), {"text": "لابتوبات"})

    def test_a_node_with_no_copy_anywhere_stays_empty(self):
        self.assertEqual(_content({"content": {}}, "ar"), {})
        self.assertEqual(_content({}, "en"), {})


class SeededPageTitle(unittest.TestCase):
    """A new page is seeded with a heading holding its title; a page that brings its
    own heading must not show the title twice."""

    def _tree(self, first_text, second_text=None):
        def heading(node_id, text):
            return {"id": node_id, "type": "heading", "settings": {}, "content": {"ar": {"text": text}, "en": {"text": text}}}
        kids = [heading("n_a", first_text)]
        if second_text is not None:
            kids.append(heading("n_b", second_text))
        return {"id": "n_root", "type": "section", "settings": {}, "content": {},
                "children": [{"id": "n_col", "type": "column", "settings": {}, "content": {},
                              "children": kids}]}

    def test_seeded_title_is_dropped_when_the_page_has_its_own_heading(self):
        tree = self._tree("Parts & components", "Parts & components")
        pruned = _drop_seeded_page_title(tree, {"en": "Parts & components"}, "en")
        ids = [c["id"] for c in pruned["children"][0]["children"]]
        self.assertEqual(ids, ["n_b"])
        # The caller's tree is untouched.
        self.assertEqual([c["id"] for c in tree["children"][0]["children"]], ["n_a", "n_b"])

    def test_a_different_first_heading_is_kept(self):
        tree = self._tree("Our shop", "Parts & components")
        pruned = _drop_seeded_page_title(tree, {"en": "Parts & components"}, "en")
        self.assertEqual([c["id"] for c in pruned["children"][0]["children"]], ["n_a", "n_b"])

    def test_a_page_with_one_heading_keeps_its_title(self):
        tree = self._tree("Parts & components")
        pruned = _drop_seeded_page_title(tree, {"en": "Parts & components"}, "en")
        self.assertEqual([c["id"] for c in pruned["children"][0]["children"]], ["n_a"])

    def test_no_title_for_the_language_leaves_the_tree_alone(self):
        tree = self._tree("Parts & components")
        self.assertIs(_drop_seeded_page_title(tree, {"ar": "قطع ومكونات"}, "en"), tree)


if __name__ == "__main__":
    unittest.main()
