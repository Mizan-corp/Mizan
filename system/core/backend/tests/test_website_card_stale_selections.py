from app.activities.general.modules.inventory.storefront.cards import stale_selections

# The panel can only clear a selection it can show. A stored selection the catalogue no
# longer offers used to ride along invisibly in every save, and the writer refused it, so
# the whole consent panel was unsavable after an ordinary deactivation.


def test_selection_absent_from_the_choices_is_reported():
    assert stale_selections(('a', 'b'), {'a'}) == ['b']


def test_selection_present_in_the_choices_is_kept():
    assert stale_selections(('a',), {'a', 'c'}) == []


def test_no_stored_selection_reports_nothing():
    assert stale_selections((), {'a'}) == []
