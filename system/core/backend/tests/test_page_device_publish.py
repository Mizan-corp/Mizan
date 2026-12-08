"""Per-device settings on the published page (docs/builder/responsive-publish.md).

The visitor page is rendered once from desktop settings. `visible` becomes a class and
width/min-height a custom property, but padding, gap and column count decide the shape of the
box, so a declared tablet/mobile value has to reach the served document as a rule of its own.
Without that a page the studio previews as one card per row at phone width publishes as a row
of narrow cards with desktop gutters.
"""

from app.platform.site.render import _device_override_css, render_document, render_page


def _page(section_settings=None, row_settings=None, column_settings=None):
    return {
        "id": "n_root01", "type": "section",
        "settings": section_settings if section_settings is not None else {"desktop": {"padding": "l"}},
        "content": {},
        "children": [{
            "id": "n_row0001", "type": "columns",
            "settings": row_settings if row_settings is not None else {"desktop": {"columns": 2, "gap": "l"}},
            "content": {},
            "children": [
                {"id": "n_col0001", "type": "column",
                 "settings": column_settings if column_settings is not None else {"desktop": {}},
                 "content": {},
                 "children": [{"id": "n_head001", "type": "heading", "settings": {},
                               "content": {"en": {"text": "Hello"}, "ar": {"text": "مرحبا"}}}]},
                {"id": "n_col0002", "type": "column", "settings": {"desktop": {}}, "content": {},
                 "children": [{"id": "n_head002", "type": "heading", "settings": {},
                               "content": {"en": {"text": "Second"}, "ar": {"text": "ثاني"}}}]},
            ],
        }],
    }


def _document(tree):
    return render_document(tree, {"titles": {"en": "Page"}, "languages": ["en"]}, lang="en")


def test_mobile_padding_columns_and_gap_reach_the_served_document():
    tree = _page(section_settings={"desktop": {"padding": "l"}, "mobile": {"padding": "s"}},
                 row_settings={"desktop": {"columns": 2, "gap": "l"},
                               "mobile": {"columns": 1, "stack": True, "gap": "s"}})
    css = _device_override_css(tree)
    assert "#n_root01>.mz-section{padding:16px}" in css
    assert "#n_row0001>.mz-columns{grid-template-columns:1fr}" in css
    assert "#n_row0001>.mz-columns{gap:16px}" in css
    assert css.startswith("@media(max-width:768px){")
    assert css in _document(tree)


def test_a_mobile_only_setting_changes_the_served_markup():
    plain = _document(_page())
    tuned = _document(_page(section_settings={"desktop": {"padding": "l"}, "mobile": {"padding": "s"}}))
    assert plain != tuned
    # The desktop render itself is unchanged: only the breakpoint rule differs.
    assert render_page(_page(), lang="en") == render_page(
        _page(section_settings={"desktop": {"padding": "l"}, "mobile": {"padding": "s"}}), lang="en")


def test_a_page_without_device_values_carries_no_page_rule():
    assert _device_override_css(_page()) == ""
    assert "#n_root01" not in _document(_page()).split("</style>")[-1]


def test_mobile_column_count_can_widen_or_narrow_without_stacking():
    tree = _page(row_settings={"desktop": {"columns": 1}, "mobile": {"columns": 2}})
    css = _device_override_css(tree)
    assert "#n_row0001>.mz-columns{grid-template-columns:repeat(2,minmax(0,1fr))}" in css
    assert "grid-template-columns:1fr" not in css


def test_mobile_column_and_card_padding_reach_their_own_box():
    column = _page(column_settings={"desktop": {"padding": "m"}, "mobile": {"padding": "s"}})
    assert "#n_col0001{padding:16px}" in _device_override_css(column)
    card_tree = _page(column_settings={"desktop": {}})
    card_tree["children"][0]["children"][0]["children"] = [{
        "id": "n_card001", "type": "card",
        "settings": {"desktop": {"padding": "m"}, "mobile": {"padding": "s"}},
        "content": {}, "children": []}]
    assert "#n_card001>.mz-card{padding:16px}" in _device_override_css(card_tree)


def test_tablet_values_travel_under_their_own_breakpoint():
    tree = _page(section_settings={"desktop": {"padding": "l"}, "tablet": {"padding": "m"}})
    css = _device_override_css(tree)
    assert "@media(min-width:769px) and (max-width:1024px){#n_root01>.mz-section{padding:32px}}" in css


def test_only_registry_tokens_and_whole_counts_become_rules():
    tree = _page(section_settings={"desktop": {}, "mobile": {"padding": "huge", "gap": "1px;color:red"}},
                 row_settings={"desktop": {}, "mobile": {"columns": 99}})
    assert _device_override_css(tree) == ""


def test_section_padding_lands_once_on_the_inner_section():
    """The wrapper holds the id, the visibility class and the max width; the padding belongs
    to the <section> inside it. Echoing the token on both boxes padded every section twice
    (32px of section padding rendered as 64px of gutter)."""
    html = render_page(_page(section_settings={"desktop": {"padding": "m", "max_width": "wide"}}), lang="en")
    assert '<div id="n_root01" class="mz-node mz-max-width-wide">' in html
    assert '<section class="mz-section mz-padding-m">' in html
    assert 'class="mz-node mz-padding-m' not in html
