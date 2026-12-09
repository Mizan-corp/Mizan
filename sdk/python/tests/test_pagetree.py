"""The site page-tree validator is part of the SDK's manifest.py byte copy (ADR-016 D4):
`mizan site-theme` packages exactly what the platform accepts."""
from mizan_sdk.manifest import PAGE_BLOCKS, page_problems


def test_the_page_validator_ships_with_the_sdk():
    assert "section" in PAGE_BLOCKS and "html" in PAGE_BLOCKS
    assert page_problems({"id": "n_x1", "type": "heading"}) == ["the root of a page is a section"]


def test_a_minimal_page_round_trips():
    tree = {"id": "n_root1", "type": "section", "settings": {}, "content": {},
            "children": [{"id": "n_cv01", "type": "canvas", "settings": {}, "content": {},
                          "children": [{"id": "n_hd01", "type": "heading", "settings": {},
                                        "content": {"en": {"text": "Hi"}}}]}]}
    assert page_problems(tree, languages=("ar", "en")) == []


def test_background_image_url_setting():
    column = {"id": "n_col01", "type": "column",
              "settings": {"desktop": {"background_image": "/site_image/bench.webp", "background_dim": "soft"}},
              "content": {}}
    tree = {"id": "n_root1", "type": "section", "settings": {}, "content": {},
            "children": [{"id": "n_cols1", "type": "columns", "settings": {}, "content": {},
                          "children": [column]}]}
    assert page_problems(tree, languages=("en",)) == []
    column["settings"]["desktop"]["background_image"] = "https://x.test/a).png"
    assert page_problems(tree, languages=("en",))


def test_text_list_variants_are_schema_values():
    """The Studio picker generates its options from these; a value it can pick
    must be one the schema accepts."""
    from mizan_sdk.manifest import PAGE_BLOCKS
    variants = PAGE_BLOCKS["text"]["settings"]["variant"][1]
    assert "bullet_list" in variants and "number_list" in variants


def test_card_block_sits_in_a_column_with_a_border_token():
    """The card is the one container allowed among the basic blocks, and its border is a
    bounded token list: the SDK validates the same shapes the studio and the server do."""
    from mizan_sdk.manifest import PAGE_BLOCKS, PAGE_BORDER

    assert PAGE_BLOCKS["card"]["settings"]["border"] == ("border", PAGE_BORDER)
    assert PAGE_BLOCKS["card"]["settings"]["shadow"] == ("choice", ("s", "m", "l"))
    card = {"id": "n_crd1", "type": "card",
            "settings": {"desktop": {"border": "brand", "padding": "m", "rounded": True}},
            "content": {"en": {"href": "/services"}},
            "children": [{"id": "n_hd01", "type": "heading", "settings": {}, "content": {"en": {"text": "Repairs"}}}]}
    tree = {"id": "n_root1", "type": "section", "settings": {}, "content": {},
            "children": [{"id": "n_cols1", "type": "columns", "settings": {}, "content": {},
                          "children": [{"id": "n_col01", "type": "column", "settings": {}, "content": {},
                                        "children": [card]}]}]}
    assert page_problems(tree, languages=("en",)) == []
    card["settings"]["desktop"]["border"] = "4px solid red"
    assert page_problems(tree, languages=("en",))


def test_a_linked_card_cannot_hold_a_button_a_form_or_add_to_cart():
    """The same rule the platform and the studio carry: a card that is one link may not hold a
    control the anchor would swallow."""
    def linked(children):
        return {"id": "n_root1", "type": "section", "settings": {}, "content": {},
                "children": [{"id": "n_cols1", "type": "columns", "settings": {}, "content": {},
                              "children": [{"id": "n_col01", "type": "column", "settings": {}, "content": {},
                                            "children": [{"id": "n_crd1", "type": "card",
                                                          "settings": {"desktop": {"border": "hairline"}},
                                                          "content": {"en": {"href": "/services"}},
                                                          "children": children}]}]}]}

    for child, phrase in (
            ({"id": "n_bt01", "type": "button", "settings": {}, "content": {}}, "can't also hold a button"),
            ({"id": "n_fm01", "type": "form", "settings": {}, "content": {}}, "can't also hold a form"),
            ({"id": "n_ac01", "type": "add_to_cart", "settings": {}, "content": {}},
             "can't also hold an add-to-cart button")):
        problems = page_problems(linked([child]), languages=("en",))
        assert any(phrase in p for p in problems), problems


def test_a_column_takes_the_card_border_tokens():
    """The two-band rhythm: a white band and a light band separated by one hairline. A column
    accepts the same bounded token list the card does, and nothing else."""
    from mizan_sdk.manifest import PAGE_BLOCKS, PAGE_BORDER

    assert PAGE_BLOCKS["column"]["settings"]["border"] == ("border", PAGE_BORDER)
    column = {"id": "n_col01", "type": "column",
              "settings": {"desktop": {"background": "card", "border": "hairline"}}, "content": {}}
    tree = {"id": "n_root1", "type": "section", "settings": {}, "content": {},
            "children": [{"id": "n_cols1", "type": "columns", "settings": {}, "content": {},
                          "children": [column]}]}
    assert page_problems(tree, languages=("en",)) == []
    column["settings"]["desktop"]["border"] = "1px solid #ccc"
    assert page_problems(tree, languages=("en",))


def _button_page(href):
    return {"id": "n_root1", "type": "section", "settings": {}, "content": {},
            "children": [{"id": "n_cols1", "type": "columns", "settings": {}, "content": {},
                          "children": [{"id": "n_col01", "type": "column", "settings": {}, "content": {},
                                        "children": [{"id": "n_btn01", "type": "button", "settings": {},
                                                      "content": {"en": {"label": "Chat", "href": href}}}]}]}]}


def test_a_link_may_carry_a_raw_apostrophe_but_a_background_url_may_not():
    """An apostrophe is a legal URL character (a sub-delimiter), so a WhatsApp link with
    "I'd" in its text no longer has to be hand-encoded to %27. Angle brackets and double
    quotes stay refused, and a background URL stays stricter because it can land in a style."""
    assert page_problems(_button_page("https://wa.me/201558695202?text=I'd%20like"), languages=("en",)) == []
    assert page_problems(_button_page("https://wa.me/201558695202?text=I%27d"), languages=("en",)) == []
    assert page_problems(_button_page('https://x.test/a"b'), languages=("en",))
    assert page_problems(_button_page("https://x.test/a<b"), languages=("en",))
    tree = _button_page("/contact")
    tree["children"][0]["children"][0]["settings"] = {"desktop": {"background_image": "https://x.test/a'b.png"}}
    assert page_problems(tree, languages=("en",))
