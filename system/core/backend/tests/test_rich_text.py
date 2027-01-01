"""Rich text on records (E1-06, ERP-GAPS G5): a product's description in each language.

A value is plain text (everything written before E1-06, the Excel import, the API) or HTML from
the ERP's editor. Saving sanitizes markup to a short allow list and keeps plain text as typed;
pages draw either; the visible text feeds the meta description, JSON-LD and the length limit.
"""
import unittest

from app.framework import rich_text


class CleanTests(unittest.TestCase):
    def test_plain_text_is_kept_as_typed(self):
        for value in ("شاشة 24 بوصة\nضمان سنة", "5 < 10 and 3 > 2", "  spaced  "):
            self.assertEqual(rich_text.clean(value), value)
        self.assertIsNone(rich_text.clean(None))
        self.assertIsNone(rich_text.clean(42))

    def test_markup_keeps_the_allowed_tags_and_drops_the_rest(self):
        dirty = ('<p onclick="x()">Fast <strong>16 GB</strong> <em>RAM</em> <span style="color:red">here</span></p>'
                 '<script>alert(1)</script><ul><li>One</li></ul><h3>Box</h3><img src="x.png">'
                 '<a href="javascript:alert(1)">bad</a> <a href="https://example.com">good</a>')
        out = rich_text.clean(dirty)
        self.assertNotIn("onclick", out)
        self.assertNotIn("<script", out)
        self.assertNotIn("alert(1)", out)
        self.assertNotIn("<span", out)
        self.assertNotIn("<img", out)
        self.assertNotIn("javascript:", out)
        for kept in ("<strong>16 GB</strong>", "<em>RAM</em>", "<ul><li>One</li></ul>", "<h3>Box</h3>",
                     'href="https://example.com"'):
            self.assertIn(kept, out)

    def test_the_editors_div_lines_become_paragraphs(self):
        # Chrome's contentEditable writes a line as <div>; dropping the tag alone would glue lines.
        self.assertEqual(rich_text.clean("<div>First</div><div>Second</div>"), "<p>First</p><p>Second</p>")

    def test_markup_with_no_visible_text_is_empty(self):
        for empty in ("<p><br></p>", "<p> </p><p></p>", "<ul><li></li></ul>"):
            self.assertEqual(rich_text.clean(empty), "")


class TextTests(unittest.TestCase):
    def test_visible_text_of_markup_keeps_lines_and_entities(self):
        self.assertEqual(rich_text.to_text("<p>Fast &amp; <b>quiet</b></p><ul><li>One</li><li>Two</li></ul>"),
                         "Fast & quiet\nOne\nTwo")
        self.assertEqual(rich_text.to_text("سطر\nسطر آخر"), "سطر\nسطر آخر")
        self.assertEqual(rich_text.to_text(None), "")

    def test_the_limit_counts_what_a_visitor_reads_not_the_markup(self):
        self.assertEqual(rich_text.visible_length("<p><strong>" + "a" * 10 + "</strong></p>"), 10)
        self.assertEqual(rich_text.visible_length("x" * 7), 7)


class HtmlTests(unittest.TestCase):
    def test_plain_text_draws_one_paragraph_a_line(self):
        self.assertEqual(rich_text.to_html("الأول\n\nالثاني & Co"),
                         '<p dir="auto">الأول</p><p dir="auto">الثاني &amp; Co</p>')
        self.assertEqual(rich_text.to_html(None), "")

    def test_plain_text_with_a_less_than_sign_is_escaped(self):
        self.assertEqual(rich_text.to_html("5 < 10"), '<p dir="auto">5 &lt; 10</p>')

    def test_a_line_typed_in_the_editor_with_no_marks_reads_as_it_was_typed(self):
        for stored, html, text in (("قص &amp; لصق", "قص &amp; لصق", "قص & لصق"),
                                   ("5 &lt; 10&nbsp;سم", "5 &lt; 10 سم", "5 < 10 سم"),
                                   ("&lt;b&gt;كلام&lt;/b&gt;", "&lt;b&gt;كلام&lt;/b&gt;", "<b>كلام</b>"),
                                   ("&amp;lt; في الكود", "&amp;lt; في الكود", "&lt; في الكود"),
                                   ("https://a.example/?a=1&copy=2", "https://a.example/?a=1&amp;copy=2", "https://a.example/?a=1&copy=2")):
            self.assertEqual(rich_text.clean(stored), stored)
            self.assertEqual((rich_text.to_html(stored), rich_text.to_text(stored)), (f'<p dir="auto">{html}</p>', text))

    def test_markup_draws_sanitized_with_each_block_finding_its_direction(self):
        html = rich_text.to_html('<p>Intro</p><ul><li>One</li></ul><script>x</script>')
        self.assertEqual(html, '<p dir="auto">Intro</p><ul><li dir="auto">One</li></ul>')


if __name__ == "__main__":
    unittest.main()
