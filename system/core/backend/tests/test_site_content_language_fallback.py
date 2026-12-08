"""A node with no copy in the active language prints the other language.

An Arabic view of an English-only page used to render blank cards: the Arabic title
existed, every node's content was English, and nothing told the visitor anything.
"""
import unittest

from app.platform.site.render import _content


class ContentLanguageFallback(unittest.TestCase):
    def test_arabic_view_prints_english_copy(self):
        node = {"content": {"en": {"text": "Laptops"}, "ar": {}}}
        self.assertEqual(_content(node, "ar"), {"text": "Laptops"})

    def test_missing_language_prints_the_other_one(self):
        node = {"content": {"en": {"text": "Laptops"}}}
        self.assertEqual(_content(node, "ar"), {"text": "Laptops"})

    def test_the_active_language_wins_when_it_has_copy(self):
        node = {"content": {"en": {"text": "Laptops"}, "ar": {"text": "لابتوبات"}}}
        self.assertEqual(_content(node, "ar"), {"text": "لابتوبات"})

    def test_a_node_with_no_copy_anywhere_stays_empty(self):
        self.assertEqual(_content({"content": {}}, "ar"), {})
        self.assertEqual(_content({}, "en"), {})


if __name__ == "__main__":
    unittest.main()
