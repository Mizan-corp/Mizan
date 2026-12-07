"""A text block with a list variant renders real list markup: bulleted, numbered, per
language, and an existing list is left exactly as the author wrote it."""
import unittest

from app.platform.site import render


def _html(html, variant, lang="ar", content=None):
    node = {"id": "t1", "type": "text",
            "content": content if content is not None else {lang: {"html": html}},
            "settings": {"desktop": {"variant": variant}} if variant else {"desktop": {}}}
    return render._render_node(node, lang, "desktop")


class TextListTests(unittest.TestCase):
    def test_a_bulleted_block_turns_its_lines_into_list_items(self):
        out = _html("<p>Delivery costs</p><p>No online payment</p>", "bullet_list")
        self.assertIn("mz-text-bullet_list", out)
        self.assertIn("<ul><li>Delivery costs</li><li>No online payment</li></ul>", out)

    def test_a_numbered_block_uses_an_ordered_list(self):
        out = _html("<p>First</p><p>Second</p>", "number_list")
        self.assertIn("mz-text-number_list", out)
        self.assertIn("<ol><li>First</li><li>Second</li></ol>", out)

    def test_each_language_renders_its_own_lines(self):
        content = {"ar": {"html": "<p>رسوم التوصيل</p><p>لا يوجد دفع أونلاين</p>"},
                   "en": {"html": "<p>Delivery costs</p><p>No online payment</p>"}}
        ar = _html("", "bullet_list", "ar", content)
        en = _html("", "bullet_list", "en", content)
        self.assertIn("<li>رسوم التوصيل</li>", ar)
        self.assertIn("<li>Delivery costs</li>", en)
        self.assertNotIn("Delivery", ar)

    def test_an_existing_list_is_left_alone(self):
        out = _html("<ul><li>Kept</li></ul>", "bullet_list")
        self.assertIn("<ul><li>Kept</li></ul>", out)
        self.assertNotIn("<li><ul>", out)

    def test_a_plain_text_block_still_renders_paragraphs(self):
        out = _html("<p>Just a line</p>", "")
        self.assertIn("<p>Just a line</p>", out)
        self.assertNotIn("<li>", out)

    def test_an_empty_block_renders_no_empty_list(self):
        out = _html("", "bullet_list")
        self.assertNotIn("<ul>", out)


if __name__ == "__main__":
    unittest.main()
