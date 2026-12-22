"""A row of columns: how many columns a row may hold.

The cap was six, which forced a four-across row of service cards to be faked with
seven separate two-column rows. Twelve is the new bound: a row still needs at
least one column, and thirteen is refused with a message that names the bound.
"""
import unittest

from app.framework.manifest import page_problems


def tree(columns):
    return {
        "id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_cols1", "type": "columns", "settings": {}, "content": {},
            "children": [{
                "id": "n_col%02d" % i, "type": "column", "settings": {}, "content": {},
                "children": [{"id": "n_hd%03d" % i, "type": "heading", "settings": {},
                              "content": {"en": {"text": "Hi"}}}],
            } for i in range(columns)],
        }],
    }


class ColumnsCap(unittest.TestCase):
    def test_a_row_of_twelve_columns_passes(self):
        self.assertEqual(page_problems(tree(12), languages=("en",)), [])

    def test_thirteen_columns_are_refused_by_name(self):
        problems = page_problems(tree(13), languages=("en",))
        self.assertTrue(any("columns holds 1 to 12 column nodes" in p for p in problems), problems)

    def test_a_row_still_needs_one_column(self):
        problems = page_problems(tree(0), languages=("en",))
        self.assertTrue(any("columns holds 1 to 12 column nodes" in p for p in problems), problems)

    def test_twelve_columns_render_one_grid_cell_each(self):
        # The body carries one cell per column; the grid rule and its narrow-viewport
        # fallbacks live in the document's stylesheet, so they are asserted there.
        from app.platform.site.render import render_document, render_page
        html = render_page(tree(12), lang="en")
        self.assertIn('class="mz-columns mz-columns-12"', html)
        self.assertEqual(html.count('<div class="mz-column">'), 12)
        document = render_document(tree(12), {"titles": {"en": "Hi"}, "languages": ["en"]}, lang="en")
        self.assertIn(".mz-columns-12{grid-template-columns:repeat(12,minmax(0,1fr))}", document)
        self.assertIn(".mz-columns-12{grid-template-columns:1fr}", document)

    def test_a_twelve_weight_track_list_passes(self):
        # Dragging the dividers of a wide row stores one weight per column; the
        # validator's track rule was still bounded at six, so a resized twelve-column
        # row was refused after it had already been drawn.
        page = tree(12)
        page["children"][0]["settings"] = {"desktop": {"tracks": [1] * 12}}
        self.assertEqual(page_problems(page, languages=("en",)), [])

    def test_thirteen_track_weights_are_refused(self):
        page = tree(12)
        page["children"][0]["settings"] = {"desktop": {"tracks": [1] * 13}}
        problems = page_problems(page, languages=("en",))
        self.assertTrue(any("2 to 12 track weights" in p for p in problems), problems)
