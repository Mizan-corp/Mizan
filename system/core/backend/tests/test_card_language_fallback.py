"""A card section's copy is stored per content language, and the public render must not go down
because one of the two is missing.

The rebuild proof run published a storefront whose card sections were authored in one language
only; every public visitor request for the other language answered 503 {"detail":"Unavailable"},
while the signed-in canvas (which renders the language being edited) looked fine. The reason was
resolve_cards taking content.get(context.language) and refusing when it was None.
"""
from app.platform.site.storefront.card_runtime import plan_for_language

EN = {'per_page': 6, 'copy': 'English card copy'}
AR = {'per_page': 6, 'copy': 'نص الكارت بالعربي'}


def test_the_requested_language_wins_when_the_section_has_it():
    content = {'en': EN, 'ar': AR}
    assert plan_for_language(content, 'ar') == AR
    assert plan_for_language(content, 'en') == EN


def test_a_section_authored_in_one_language_still_renders_for_the_other():
    # Only English authored, an Arabic visitor: the English plan keeps the page up instead of 503.
    assert plan_for_language({'en': EN}, 'ar') == EN
    # And the other way round.
    assert plan_for_language({'ar': AR}, 'en') == AR


def test_a_section_with_no_plan_at_all_is_still_refused():
    # The caller refuses this one: falling back must not invent a plan that was never configured.
    assert plan_for_language({'en': None, 'ar': None}, 'ar') is None
    assert plan_for_language({}, 'ar') is None
    assert plan_for_language(None, 'ar') is None
