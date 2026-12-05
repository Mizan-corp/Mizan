"""Per-element text color (G8 color depth): a heading or a text block accepts a bounded
`tone` setting that becomes an `mz-tone-*` class on its node wrapper, so one block can take
the accent color, a muted tone, or the on-dark text color without changing the section.
"""

from app.framework.manifest import page_problems
from app.platform.site.render import _BASE_CSS, render_page

LANGS = ("ar", "en")


def _tree(node_settings=None, node_type="heading"):
    if node_type == "heading":
        node = {"id": "n_head0001", "type": "heading",
                "settings": {"desktop": dict(node_settings or {})},
                "content": {"ar": {"text": "عنوان القسم"}, "en": {"text": "Section heading"}}}
    else:
        node = {"id": "n_text0001", "type": "text",
                "settings": {"desktop": dict(node_settings or {})},
                "content": {"ar": {"html": "<p>نص القسم</p>"}, "en": {"html": "<p>Section text</p>"}}}
    return {
        "id": "n_root0001", "type": "section", "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_col00001", "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {},
            "children": [{
                "id": "n_column01", "type": "column", "settings": {"desktop": {}}, "content": {},
                "children": [node],
            }],
        }],
    }


def test_heading_and_text_accept_the_three_tones():
    for node_type in ("heading", "text"):
        for tone in ("primary", "muted", "on_dark"):
            assert page_problems(_tree({"tone": tone}, node_type), LANGS) == []


def test_an_unknown_tone_is_refused():
    for node_type in ("heading", "text"):
        assert page_problems(_tree({"tone": "neon"}, node_type), LANGS)


def test_a_tone_from_another_block_is_refused():
    # `card` is a valid icon-badge tone, not a text tone: the registry is per block type.
    assert page_problems(_tree({"tone": "card"}, "heading"), LANGS)


def test_the_tone_becomes_a_node_class_and_the_css_colors_it():
    for node_type in ("heading", "text"):
        html = render_page(_tree({"tone": "muted"}, node_type), lang="ar")
        assert "mz-tone-muted" in html
    assert ".mz-node:has(>.mz-heading).mz-tone-primary" in _BASE_CSS
    assert ".mz-node:has(>.mz-text).mz-tone-muted" in _BASE_CSS
    assert ".mz-node:has(>.mz-text).mz-tone-on_dark" in _BASE_CSS
    assert "color:var(--dark-foreground,#F3EEE4)" in _BASE_CSS
    # muted adapts to the surface text color, and the accent stays readable on dark sections.
    assert "mz-tone-muted{color:color-mix(in srgb,currentColor" in _BASE_CSS
    assert ".mz-background-dark .mz-node.mz-tone-primary" in _BASE_CSS


def test_no_tone_means_no_tone_class():
    html = render_page(_tree(None, "heading"), lang="ar")
    assert "mz-tone-" not in html
