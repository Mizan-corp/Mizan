"""The studio warns before publish that a card section is set up in one language only.

A card section keeps one plan per content language. Since the renderer falls back to the plan the
section does have (card_runtime.plan_for_language), a one-language section no longer takes the
public page down, so validation still accepts it; but the owner has to be told that visitors in the
other language get the fallback. page_card_language_gaps() is that notice, and the page detail the
studio reads carries it for the saved draft (the tree publish copies).
"""
import uuid
from types import SimpleNamespace

from app.framework.manifest import page_card_language_gaps, page_problems
from app.platform.site.router import _detail
from app.platform.site.storefront.card_runtime import plan_for_language

PLAN = {"module": "inventory", "source": "website_cards", "mode": "list", "per_page": 12,
        "targets": {"name": "n_cname", "price": "n_cprice", "image": "n_cimage"}}


def page(card_content):
    column = {"id": "n_cardcol", "type": "column", "settings": {}, "content": {},
              "card": {"schema": "mizan.page-card.experimental.v0", "content": card_content},
              "children": [{"id": "n_cname", "type": "heading", "settings": {}, "content": {"ar": {"text": "اسم"}}},
                           {"id": "n_cprice", "type": "text", "settings": {}, "content": {"ar": {"html": "<p>سعر</p>"}}},
                           {"id": "n_cimage", "type": "image", "settings": {}, "content": {"ar": {"src": "/placeholder.png", "alt": "صورة"}}}]}
    return {"id": "n_root01", "type": "section", "settings": {}, "content": {},
            "children": [{"id": "n_row001", "type": "columns", "settings": {}, "content": {}, "children": [column]}]}


def test_a_one_language_card_section_is_valid_and_not_blocking():
    # Publishing must not be refused: the fallback works, so this stays a warning only.
    assert page_problems(page({"ar": PLAN}), ("ar", "en")) == []


def test_a_section_set_up_in_arabic_only_is_reported_for_english():
    assert page_card_language_gaps(page({"ar": PLAN}), ("ar", "en")) == [
        {"node": "n_cardcol", "missing": "en", "fallback": "ar"}]
    assert page_card_language_gaps(page({"en": PLAN}), ("ar", "en")) == [
        {"node": "n_cardcol", "missing": "ar", "fallback": "en"}]


def test_the_reported_fallback_is_the_plan_the_renderer_serves():
    for content in ({"ar": PLAN}, {"en": PLAN}):
        for gap in page_card_language_gaps(page(content), ("ar", "en")):
            assert plan_for_language(content, gap["missing"]) is content[gap["fallback"]]


def test_both_languages_set_up_is_quiet():
    assert page_card_language_gaps(page({"ar": PLAN, "en": PLAN}), ("ar", "en")) == []


def test_only_the_languages_the_page_is_offered_in_count():
    # An Arabic-only page (Arabic title only) has no English visitors to warn about...
    assert page_card_language_gaps(page({"ar": PLAN}), ("ar",)) == []
    # ...but an English-only page whose card is set up in Arabic serves the Arabic plan.
    assert page_card_language_gaps(page({"ar": PLAN}), ("en",)) == [
        {"node": "n_cardcol", "missing": "en", "fallback": "ar"}]


def test_malformed_trees_report_nothing_instead_of_raising():
    for tree in (None, [], "x", {"type": "section", "children": "x"}, page(None), page({})):
        assert page_card_language_gaps(tree, ("ar", "en")) == []


def test_the_page_detail_carries_the_gaps_of_the_saved_draft():
    row = SimpleNamespace(id=uuid.uuid4(), kind="page", template=None, slug="shop", titles={"ar": "المتجر", "en": "Shop"}, status="published",
                          draft_tree=page({"ar": PLAN}), published_tree=None, is_home=False,
                          created_at=None, updated_at=None)
    assert _detail(row)["card_language_gaps"] == [{"node": "n_cardcol", "missing": "en", "fallback": "ar"}]
    row.titles = {"ar": "المتجر"}
    assert _detail(row)["card_language_gaps"] == []
    row.draft_tree = None
    assert _detail(row)["card_language_gaps"] == []
