"""A card block: a bordered surface that holds blocks, fills its row and can be one link.

docs/builder/card-block.md. Two things are new here: a container an author can put inside a
column, and the "border" setting kind, which carries its own bounded token list instead of
borrowing a choice list.
"""
from app.framework.manifest import PAGE_BLOCKS, PAGE_BORDER, page_problems
from app.platform.site.render import render_document, render_page


def card(**over):
    node = {
        "id": "n_crd1", "type": "card",
        "settings": {"desktop": {"border": "hairline", "background": "card", "rounded": True,
                                 "padding": "m", "hover": "lift"}},
        "content": {"en": {"href": "/services"}},
        "children": [
            {"id": "n_hd01", "type": "heading", "settings": {"desktop": {"level": 3}},
             "content": {"en": {"text": "Repairs"}}},
            {"id": "n_tx01", "type": "text", "settings": {}, "content": {"en": {"html": "<p>Same day</p>"}}},
        ],
    }
    node.update(over)
    return node


def page(*cards):
    return {
        "id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_cols1", "type": "columns", "settings": {"desktop": {"columns": 2}}, "content": {},
            "children": [{"id": "n_col01", "type": "column", "settings": {}, "content": {},
                          "children": list(cards) or [card()]},
                         {"id": "n_col02", "type": "column", "settings": {}, "content": {},
                          "children": [{"id": "n_hd02", "type": "heading", "settings": {},
                                        "content": {"en": {"text": "Other"}}}]}],
        }],
    }


def test_the_card_declares_a_border_kind_and_an_href():
    assert PAGE_BLOCKS["card"]["category"] == "layout"
    assert PAGE_BLOCKS["card"]["children"] == "blocks"
    assert PAGE_BLOCKS["card"]["settings"]["border"] == ("border", PAGE_BORDER)
    assert PAGE_BLOCKS["card"]["content"]["href"] == "href"


def test_a_card_sits_in_a_column_and_holds_blocks():
    assert page_problems(page(), languages=("en",)) == []


def test_a_card_cannot_stand_where_a_row_belongs_or_hold_a_column():
    inside = page(card(children=[{"id": "n_col03", "type": "column", "settings": {},
                                 "content": {}, "children": []}]))
    assert any("can't sit here" in p for p in page_problems(inside, languages=("en",)))
    beside = page()
    beside["children"].append(card())
    assert any("can't sit here" in p for p in page_problems(beside, languages=("en",)))


def test_border_is_a_bounded_token_list():
    for token in PAGE_BORDER:
        good = page()
        good["children"][0]["children"][0]["children"][0]["settings"]["desktop"]["border"] = token
        assert page_problems(good, languages=("en",)) == [], token
    bad = page()
    bad["children"][0]["children"][0]["children"][0]["settings"]["desktop"]["border"] = "4px solid red"
    problems = page_problems(bad, languages=("en",))
    assert any("must be one of: none, hairline, strong, brand" in p for p in problems), problems


def test_a_linked_card_cannot_hold_a_button():
    bad = page()
    bad["children"][0]["children"][0]["children"][0]["children"].append(
        {"id": "n_bt01", "type": "button", "settings": {},
         "content": {"en": {"label": "Book", "href": "/book"}}})
    assert any("can't also hold a button" in p for p in page_problems(bad, languages=("en",)))
    # Without the card's own link, a button inside the card is an ordinary button.
    plain = page(card(content={"en": {}}))
    plain["children"][0]["children"][0]["children"][0]["children"].append(
        {"id": "n_bt01", "type": "button", "settings": {},
         "content": {"en": {"label": "Book", "href": "/book"}}})
    assert page_problems(plain, languages=("en",)) == []


def test_a_linked_card_cannot_hold_a_form_or_an_add_to_cart():
    """A form and the add-to-cart block are the same invalid nesting the button rule refuses:
    each renders a control the card's own anchor would swallow, so the browser breaks the card
    open. Without the card's link both are ordinary children."""
    form = {"id": "n_fm01", "type": "form", "settings": {}, "content": {"en": {}}}
    add_to_cart = {"id": "n_ac01", "type": "add_to_cart", "settings": {}, "content": {"en": {}}}
    for child, phrase in ((form, "can't also hold a form"),
                          (add_to_cart, "can't also hold an add-to-cart button")):
        linked = page(card(children=[child]))
        assert any(phrase in p for p in page_problems(linked, languages=("en",))), child["type"]
        plain = page(card(content={"en": {}}, children=[child]))
        assert page_problems(plain, languages=("en",)) == [], child["type"]


def test_the_card_surface_and_its_link_are_rendered():
    html = render_page(page(), lang="en")
    assert '<a class="mz-card mz-background-card mz-rounded mz-padding-m mz-border-hairline" href="/services">' in html
    # The wrapper keeps the hover treatment; the surface tokens belong to the element inside it,
    # so a link covers the padding as well.
    wrapper = html.split('<div id="n_crd1"')[1].split(">")[0]
    assert "mz-hover-lift" in wrapper
    for token in ("mz-padding-", "mz-background-", "mz-rounded", "mz-border-"):
        assert token not in wrapper, token


def test_a_card_link_keeps_the_site_prefix_like_a_button():
    """A card and a button with the same authored "/services" must land in the same place.

    The published page lives under /site/<slug>, so a site-relative address has to be prefixed
    or the card's link leaves the site. The button branch always did this; the card branch did
    not, which made every site-relative card link an address outside the site.
    """
    html = render_page(page(), lang="en", link_base="/site/allwirya")
    assert '<a class="mz-card' in html and 'href="/site/allwirya/services"' in html
    # An absolute address is never prefixed, and neither is a protocol-relative one.
    absolute = page(card(content={"en": {"href": "https://example.com/x"}}))
    assert 'href="https://example.com/x"' in render_page(absolute, lang="en", link_base="/site/allwirya")


def test_an_unlinked_card_renders_a_plain_surface():
    html = render_page(page(card(content={})), lang="en")
    assert '<div class="mz-card mz-background-card mz-rounded mz-padding-m mz-border-hairline">' in html
    assert 'class="mz-card' in html and "<a class=\"mz-card" not in html


def test_the_card_href_obeys_the_link_rules():
    bad = page(card(content={"en": {"href": "javascript:alert(1)"}}))
    assert any("permitted href link" in p for p in page_problems(bad, languages=("en",)))


def test_the_document_carries_the_border_rules_and_the_row_height():
    document = render_document(page(), {"titles": {"en": "Hi"}, "languages": ["en"]}, lang="en")
    for rule in (".mz-border-none{border:0}",
                 ".mz-border-hairline{border:1px solid color-mix(in srgb,currentColor 16%,transparent)}",
                 ".mz-border-strong{border:1px solid color-mix(in srgb,currentColor 45%,transparent)}",
                 ".mz-border-brand{border:1px solid var(--primary,#651E2C)}",
                 ".mz-node:has(>.mz-column > .mz-node > .mz-card){display:flex;flex-direction:column}",
                 ".mz-node:has(>.mz-column > .mz-node > .mz-card)>.mz-column{flex:1 0 auto;min-height:0}",
                 ".mz-column:has(>.mz-node>.mz-card){display:flex;flex-direction:column}",
                 ".mz-column>.mz-node:has(>.mz-card)>.mz-card{flex:1 0 auto}"):
        assert rule in document, rule


def test_the_card_fills_the_column_through_its_padded_wrapper():
    """The grid stretches the column's wrapper (the .mz-node carrying the column's padding), not
    the .mz-column inside it. Two cards in one row measured 341px and 389px until the wrapper
    joined the chain: the rule that stretches it must stay scoped to columns holding a card, so a
    column of ordinary blocks keeps its own height."""
    document = render_document(page(), {"titles": {"en": "Hi"}, "languages": ["en"]}, lang="en")
    assert ".mz-node:has(>.mz-column > .mz-node > .mz-card){display:flex;flex-direction:column}" in document
    # Nothing global: the only display rule for a column's wrapper is the :has() one.
    assert ".mz-column{display:flex" not in document
    assert ".mz-node{display:flex" not in document


def test_a_card_can_carry_a_shadow_at_rest():
    """Shadow is the column's and the section's setting, now on the card: the token lands on the
    block wrapper and the shared .mz-shadow-* rule draws it on the card surface, so the shadow
    follows the card's corner radius and sits under its border."""
    assert PAGE_BLOCKS["card"]["settings"]["shadow"] == ("choice", ("s", "m", "l"))
    tree = page()
    tree["children"][0]["children"][0]["children"][0]["settings"]["desktop"]["shadow"] = "m"
    assert page_problems(tree, languages=("en",)) == []
    html = render_page(tree, lang="en")
    wrapper = html.split('<div id="n_crd1"')[1].split(">")[0]
    assert "mz-shadow-m" in wrapper
    # The token stays on the wrapper: the surface element only ever carries surface tokens.
    assert "mz-shadow" not in html.split('<a class="mz-card')[1].split(">")[0]
    bad = page()
    bad["children"][0]["children"][0]["children"][0]["settings"]["desktop"]["shadow"] = "0 2px 4px red"
    assert any("shadow must be one of: s, m, l" in p for p in page_problems(bad, languages=("en",)))


def test_a_column_takes_the_same_border_tokens_as_a_card():
    """The two-band rhythm: a white band and a light band separated by one hairline. The
    column carries the same bounded token list the card does, drawn on the wrapper beside its
    background and padding, so the edge wraps the whole band and never a raw CSS value."""
    tree = page()
    column = tree["children"][0]["children"][0]
    column["settings"] = {"desktop": {"background": "card", "padding": "m", "border": "hairline"}}
    assert PAGE_BLOCKS["column"]["settings"]["border"] == ("border", PAGE_BORDER)
    assert page_problems(tree, languages=("en",)) == []
    html = render_page(tree, lang="en")
    assert f'id="{column["id"]}" class="mz-node mz-background-card mz-padding-m mz-border-hairline"' in html
    column["settings"]["desktop"]["border"] = "4px solid red"
    assert any("border must be one of: none, hairline, strong, brand" in p
               for p in page_problems(tree, languages=("en",)))
