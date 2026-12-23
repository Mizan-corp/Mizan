"""Listing mode: one card column that pages the whole consented catalogue.

A listing is a mode of the card connection, not a second block. The author's card
column is the template, the catalogue selection is the source, and the page number is
a request parameter, so 95 products render without ever touching the node bound.
"""
import unittest
from unittest.mock import AsyncMock

import app.models.registry  # noqa: F401
from app.activities.general.modules.inventory.storefront import cards as c
from app.framework.manifest import PAGE_CARD_SCHEMA, page_card_problems, page_problems
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.platform.site.render import render_document
from app.platform.site.storefront import card_projection as m
from test_card_projection import A, PLAN, row, source

LIST_PLAN = {'template_id': PLAN['template_id'], 'module': 'inventory', 'source': 'website_cards',
             'mode': 'list', 'per_page': 12, 'targets': PLAN['targets']}
# The card envelope holds the plan without the template id: the node's own id is the template.
LIST_BODY = {key: value for key, value in LIST_PLAN.items() if key != 'template_id'}


def envelope(plan, language='en'):
    return {'schema': PAGE_CARD_SCHEMA, 'content': {language: plan}}


def ctx(language='en', audience='preview'):
    return SourceContext(A, language, frozenset({'inventory'}), audience=audience)


class PageBoundsTests(unittest.TestCase):
    def test_no_catalogue_one_page_and_past_the_end_never_fail(self):
        # Empty catalogue: page 1 of 1, whatever was asked for.
        self.assertEqual(c.listing_page_bounds(0, 12, None), (1, 1))
        self.assertEqual(c.listing_page_bounds(0, 12, 7), (1, 1))
        # 95 products at 12 a page is 8 pages, and the ends hold.
        self.assertEqual(c.listing_page_bounds(95, 12, None), (1, 8))
        self.assertEqual(c.listing_page_bounds(95, 12, 3), (3, 8))
        self.assertEqual(c.listing_page_bounds(95, 12, 99), (8, 8))
        # One page exactly: a request past it comes back to the only page.
        self.assertEqual(c.listing_page_bounds(12, 12, 2), (1, 1))
        # Anything that is not a positive integer is page one.
        self.assertEqual(c.listing_page_bounds(95, 12, 'x'), (1, 8))
        self.assertEqual(c.listing_page_bounds(95, 12, 0), (1, 8))
        self.assertEqual(c.listing_page_bounds(95, 12, -4), (1, 8))



class CatalogueReadTests(unittest.IsolatedAsyncioTestCase):
    async def test_page_size_is_an_allowlist_on_the_server(self):
        for per_page in (1, 5, 7, 24.0, '12', True, None):
            with self.assertRaises(SourceUnavailable):
                await c.read_catalogue_page(AsyncMock(), ctx(), per_page)
        for per_page in c.LIST_PER_PAGE:
            self.assertIn(per_page, (6, 12, 24))


class ListingPlanTests(unittest.TestCase):
    def test_plan_shape_and_page_size_are_bounded_server_side(self):
        self.assertEqual(page_card_problems(envelope(LIST_BODY), 'column'), [])
        for patch in ({'per_page': 5}, {'per_page': 25}, {'per_page': '12'}, {'per_page': 12.0},
                      {'products': []}, {'limit': 3}, {'empty': '   '}, {'empty': 'x' * 201},
                      {'mode': 'grid'}):
            self.assertTrue(page_card_problems(envelope({**LIST_BODY, **patch}), 'column'),
                            f'{patch} should be refused')
        self.assertEqual(page_card_problems(envelope({**LIST_BODY, 'empty': 'مفيش منتجات'}), 'column'), [])
        # A listing is a card column and nothing else.
        self.assertTrue(page_card_problems(envelope(LIST_BODY), 'heading'))

    def test_projection_preflight_accepts_listing_and_bounds_the_page(self):
        plan = {'template_id': LIST_PLAN['template_id'], **LIST_PLAN}
        m.checked_card_template(source(), plan)
        for patch in ({'per_page': 7}, {'products': []}, {'empty': ''}):
            with self.assertRaises(SourceUnavailable):
                m.checked_card_template(source(), {**plan, **patch})

    def test_one_page_renders_the_page_size_and_stable_identities(self):
        plan = {'template_id': LIST_PLAN['template_id'], **LIST_PLAN}
        first = [row(f'p{i}') for i in range(12)]
        second = [row(f'p{i}') for i in range(12, 24)]
        one = m.project_cards(source(), plan, first, ctx())
        two = m.project_cards(source(), plan, second, ctx())
        self.assertEqual(page_problems(one, ('en', 'ar')), [])
        cards = one['children'][0]['children']
        self.assertEqual(len(cards), 12)
        # The same product keeps its identity whichever page it lands on, and no two
        # rendered cards share an id, so page two is never a copy of page one.
        self.assertEqual(len({card['id'] for card in cards}), 12)
        self.assertFalse({card['id'] for card in cards} & {card['id'] for card in two['children'][0]['children']})
        for card in cards:
            kinds = [n['type'] for n in card['children']]
            self.assertIn('add_to_cart', kinds)
            self.assertIn('wishlist_toggle', kinds)
        # A page bigger than the allowlist cannot be laid out at all.
        with self.assertRaises(Exception):
            m.project_cards(source(), plan, [row(f'x{i}') for i in range(13)], ctx())

    def test_empty_catalogue_keeps_the_row_and_says_why(self):
        plan = {'template_id': LIST_PLAN['template_id'], **LIST_PLAN, 'empty': 'مفيش منتجات دلوقتي.'}
        out = m.empty_listing(source(), plan, ctx('ar'))
        self.assertEqual(page_problems(out, ('en', 'ar')), [])
        row_node = out['children'][0]
        self.assertEqual(row_node['type'], 'columns')
        self.assertEqual(len(row_node['children']), 1)
        column = row_node['children'][0]
        self.assertEqual([n['type'] for n in column['children']], ['heading'])
        self.assertEqual(column['children'][0]['content']['ar']['text'], 'مفيش منتجات دلوقتي.')
        # No authored empty text: the platform's own sentence, still a rendered page.
        default = m.empty_listing(source(), {'template_id': LIST_PLAN['template_id'], **LIST_PLAN}, ctx('en'))
        self.assertTrue(default['children'][0]['children'][0]['children'][0]['content']['en']['text'].strip())


    def test_a_search_with_no_match_says_so_with_the_search(self):
        plan = {'template_id': LIST_PLAN['template_id'], **LIST_PLAN, 'empty': 'مفيش منتجات دلوقتي.'}
        out = m.empty_listing(source(), plan, ctx('ar'), query='  ماك <b>بوك</b> ')
        self.assertEqual(page_problems(out, ('en', 'ar')), [])
        (node,) = out['children'][0]['children'][0]['children']
        self.assertEqual(node['type'], 'empty_state')
        self.assertEqual(node['settings']['desktop'], {'icon': 'Search', 'search': True})
        self.assertEqual(node['content']['ar']['title'], 'لا توجد نتائج عن "ماك <b>بوك</b>"')
        html = render_document(out, {'canonical': '', 'titles': {'ar': 'المتجر'}, 'languages': ['ar'], 'default_language': 'ar'},
                               {'header': {'brand': 'S', 'search_enabled': True, 'search_target': '/shop'}},
                               lang='ar', link_base='/site/s')
        self.assertIn('ماك &lt;b&gt;بوك&lt;/b&gt;', html)
        self.assertIn('name="q"', html)
        # The same search, same node: a stable identity.
        again = m.empty_listing(source(), plan, ctx('ar'), query='  ماك <b>بوك</b> ')
        self.assertEqual(again['children'][0]['children'][0]['children'][0]['id'], node['id'])


class PagingHeadTests(unittest.TestCase):
    def test_page_one_is_canonical_and_later_pages_are_a_series(self):
        meta = {'canonical': 'https://shop.example/site/allwirya/products',
                'titles': {'ar': 'المنتجات', 'en': 'Products'}, 'languages': ['ar'], 'default_language': 'ar'}
        page_one = render_document(source(), meta, lang='ar',
                                   pagination={'page': 1, 'pages': 8, 'prev': None, 'next': '/site/s/p?p=2'})
        self.assertIn('<link rel="canonical" href="https://shop.example/site/allwirya/products">', page_one)
        self.assertIn('<link rel="next" href="/site/s/p?p=2">', page_one)
        self.assertNotIn('rel="prev"', page_one)
        self.assertIn('<title>المنتجات</title>', page_one)
        page_three = render_document(source(), meta, lang='ar',
                                     pagination={'page': 3, 'pages': 8, 'prev': '/site/s/p?p=2', 'next': '/site/s/p?p=4'})
        self.assertIn('<link rel="canonical" href="https://shop.example/site/allwirya/products">', page_three)
        self.assertIn('<link rel="prev" href="/site/s/p?p=2">', page_three)
        self.assertIn('<link rel="next" href="/site/s/p?p=4">', page_three)
        # The title says which page it is, so the series does not read as duplicates.
        self.assertIn('صفحة 3', page_three)
        last = render_document(source(), meta, lang='ar',
                               pagination={'page': 8, 'pages': 8, 'prev': '/site/s/p?p=7', 'next': None})
        self.assertNotIn('rel="next"', last)
        # The visitor's pager: real links, the position, and nothing at all on a single page.
        self.assertIn('class="mz-pager"', page_three)
        self.assertIn('rel="prev" href="/site/s/p?p=2"', page_three)
        self.assertIn('rel="next" href="/site/s/p?p=4"', page_three)
        self.assertIn('صفحة 3 من 8', page_three)
        self.assertIn('السابق', page_three)
        self.assertIn('التالي', page_three)
        english = render_document(source(), meta, lang='en',
                                  pagination={'page': 2, 'pages': 2, 'prev': '/site/s/p?p=1', 'next': None})
        self.assertIn('Page 2 of 2', english)
        self.assertIn('Previous', english)
        self.assertNotIn('rel="next"', english)
        single = render_document(source(), meta, lang='ar',
                                 pagination={'page': 1, 'pages': 1, 'prev': None, 'next': None})
        self.assertNotIn('class="mz-pager"', single)
        # An unpaged page keeps exactly the head it had.
        plain = render_document(source(), meta, lang='ar')
        self.assertNotIn('rel="prev"', plain)
        self.assertNotIn('rel="next"', plain)
        self.assertIn('<title>المنتجات</title>', plain)


if __name__ == '__main__':
    unittest.main()
