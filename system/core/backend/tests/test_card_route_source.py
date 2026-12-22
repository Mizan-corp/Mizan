"""A card column can read the product the page link names (/p/<id>), which is what a product
detail page needs. Until this, the Studio's card sources were a listing or a fixed set only, so a
storefront could not have a product page at all.

Exactness matters here: a stored plan is reviewed, so a loose route declaration is refused by the
page validator and by the projection, exactly like a loose listing.
"""
from app.framework.manifest import PAGE_CARD_SCHEMA, page_card_problems
from app.platform.site.storefront.card_projection import is_route_plan, plan_bound

TARGETS = {'name': 'n_name', 'price': 'n_price', 'image': 'n_image'}


def plan(**over):
    return {'module': 'inventory', 'source': 'website_cards', 'mode': 'route', 'targets': TARGETS, **over}


def card(value):
    return {'schema': PAGE_CARD_SCHEMA, 'content': {'ar': value}}


def test_a_route_card_is_accepted_and_lays_out_one_card():
    assert page_card_problems(card(plan()), 'column') == []
    assert is_route_plan(plan()) is True
    assert plan_bound(plan()) == 1


def test_a_route_card_with_an_extra_field_is_refused():
    # A bound or a product list belongs to a listing or a section, never to the route card.
    assert page_card_problems(card(plan(limit=6)), 'column') != []
    assert page_card_problems(card(plan(per_page=6)), 'column') != []
    assert page_card_problems(card(plan(products=[])), 'column') != []


def test_a_route_card_from_another_source_is_refused():
    assert page_card_problems(card(plan(module='helpdesk')), 'column') != []
    assert page_card_problems(card(plan(source='anything')), 'column') != []
