"""Block spacing defaults (docs/builder/responsive-publish.md).

Padding is the only thing that separates one row from the next, so two rows that each carry a
padded column used to sit 64px apart when the column carried 32px. Two things fix that at the
source: the insert defaults in the studio (nativeStructure.ts: a one-line block arrives with a
bare column, every other block with the compact 16px one) and the seam rule in the published
CSS, which makes a row that follows another row give up the top padding of its columns. These
tests pin the rule and the document shape it matches, because a change to either one silently
brings the double seam back.
"""

import re

from app.platform.site.render import _BASE_CSS, render_page

SEAM = ('.mz-section>.mz-node+.mz-node>.mz-columns>.mz-node[class*="mz-padding-"]'
        ':not([class*="mz-background-"])')
SEAM_CANVAS = ('.mz-canvas>.mz-node+.mz-node>.mz-columns>.mz-node[class*="mz-padding-"]'
               ':not([class*="mz-background-"])')


def _row(row_id, col_id, text_id, padding="m"):
    return {"id": row_id, "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {},
            "children": [{"id": col_id, "type": "column",
                          "settings": {"desktop": {"padding": padding}}, "content": {},
                          "children": [{"id": text_id, "type": "text", "settings": {"desktop": {}},
                                        "content": {"en": {"html": "<p>hi</p>"}}}]}]}


def _two_rows():
    return {"id": "n_root01", "type": "section", "settings": {"desktop": {"padding": "l"}},
            "content": {},
            "children": [_row("n_row0001", "n_col0001", "n_txt0001"),
                         _row("n_row0002", "n_col0002", "n_txt0002")]}


def test_the_seam_rule_is_in_the_published_css():
    assert SEAM in _BASE_CSS
    assert SEAM_CANVAS in _BASE_CSS


def test_a_page_renders_the_shape_the_seam_rule_matches():
    html = render_page(_two_rows(), lang="en")
    # section > row > columns > padded column wrapper, twice over
    assert re.search(r'<section class="mz-section[^"]*">'
                     r'<div[^>]*class="mz-node[^"]*"><div class="mz-columns[^"]*">'
                     r'<div[^>]*class="mz-node mz-padding-m"', html)
    assert html.count('class="mz-node mz-padding-m"') == 2


def test_a_card_keeps_its_padding_on_the_surface_not_on_the_wrapper():
    tree = {"id": "n_root01", "type": "section", "settings": {"desktop": {}}, "content": {},
            "children": [{"id": "n_row0001", "type": "columns", "settings": {"desktop": {"columns": 1}},
                          "content": {},
                          "children": [{"id": "n_col0001", "type": "column", "settings": {"desktop": {}},
                                        "content": {},
                                        "children": [{"id": "n_card001", "type": "card",
                                                      "settings": {"desktop": {"padding": "s"}},
                                                      "content": {}}]}]}]}
    html = render_page(tree, lang="en")
    # the wrapper stays bare, so the seam rule never reaches a card's own box
    assert '<div class="mz-card mz-padding-s">' in html
    assert 'class="mz-node mz-padding-' not in html
