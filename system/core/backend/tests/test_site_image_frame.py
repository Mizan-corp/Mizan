"""An image can sit in a square frame: the picture's box, not its decoration.

A row of product cards only reads as a row when every picture sits in the same square and is
contained inside it, so a boxed processor and a bare RAM stick share one baseline. The frame is
a bounded setting on the image block, and the product-card presets set it, so a new card arrives
aligned instead of ragged. docs/studio-gap-register.md #22.
"""
from app.framework.manifest import PAGE_BLOCKS, page_problems
from app.platform.site.render import render_document, render_page


def image(settings=None, **over):
    node = {
        "id": "n_img1", "type": "image",
        "settings": {"desktop": dict(settings or {})},
        "content": {"en": {"src": "https://images.example.test/part.png", "alt": "A part"}},
    }
    node.update(over)
    return node


def page(*children):
    return {
        "id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_cols1", "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {},
            "children": [{"id": "n_col01", "type": "column", "settings": {}, "content": {},
                          "children": list(children) or [image()]}],
        }],
    }


def test_the_image_declares_a_frame_choice():
    assert PAGE_BLOCKS["image"]["settings"]["frame"] == ("choice", ("none", "square"))


def test_a_square_frame_wraps_the_picture_in_a_tile():
    html = render_page(page(image({"frame": "square"})), lang="en")
    assert '<div class="mz-frame mz-frame-square"><img class="mz-image"' in html


def test_an_image_without_a_frame_stays_a_bare_picture():
    html = render_page(page(image()), lang="en")
    assert 'class="mz-image"' in html
    assert "mz-frame" not in html


def test_an_unknown_frame_token_is_a_page_problem():
    # The frame is a bounded token, not free CSS: a typo fails validation instead of
    # rendering something the author did not choose.
    assert page_problems(page(image({"frame": "portrait"})))


def test_the_document_styles_the_square_frame():
    document = render_document(page(image({"frame": "square"})),
                               {"titles": {"en": "Parts"}, "languages": ["en"]}, lang="en")
    assert ".mz-frame-square{aspect-ratio:1/1" in document
    assert ".mz-frame-square .mz-image{width:100%;height:100%;object-fit:contain}" in document
