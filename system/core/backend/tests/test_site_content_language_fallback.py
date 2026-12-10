"""A node with no copy in the active language hides.

A served page never prints the other language: an element with no variant in the
page's language drops out instead of showing copy in a language the visitor did
not ask for (and instead of showing the block's authoring prompt).
"""
import unittest

from app.platform.site.render import _content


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


if __name__ == "__main__":
    unittest.main()
