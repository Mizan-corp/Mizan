"""The product rows and the categories with photos on a page (`product-rail`, `category-nav`): what a visitor can do with each
product, and what is drawn when there is nothing to show."""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import copy

from app.platform.site.assemble import PageRender, render_page
from app.platform.site.gallery import CONTACTS, example_data
from app.platform.site.sections import registry

TYPES = registry().types


def section(type_id, **content):
    s = copy.deepcopy(TYPES[type_id].fixtures[TYPES[type_id].version])
    s['content'] = content
    return s


def draw(s, rows=None, lang='ar', cart='/cart/shop/home', served=None, contacts=CONTACTS, **page):
    data = example_data([s], lang)
    if rows is not None:
        data = {s['id']: {slot: rows for slot in s['data']}}
    page = PageRender(lang=lang, languages=('ar', 'en'), contacts=contacts, path='/x', data=data, cart_base=cart, served=served, **page)
    html = render_page({'schema': 2, 'kind': 'page', 'sections': [s]}, page, types=TYPES, home='/', title={'ar': 'الصفحة', 'en': 'Page'})
    return html.split('<main')[1].split('</main>')[0]


def product(n, **more):
    return {'key': f'p{n}', 'name': f'منتج {n}', 'href': f'/product/{n}', 'price': {'amount': '100.00', 'currency': 'EGP'}, 'compare_at': None,
            'image': None, 'stock': 'in_stock', 'offer': 'add', 'tag': None, 'category': None, 'category_path': None, **more}


class ProductRowTests(unittest.TestCase):
    def test_a_product_on_sale_posts_to_the_cart(self):
        html = draw(section('product-rail'), [product(1)], lang='en')
        form = re.search(r'<form class="mz-mini-add".*?</form>', html, re.S).group(0)
        self.assertIn('method="post" action="/cart/shop/home/add?lang=en"', form)
        self.assertIn('name="product" value="p1"', form)
        self.assertIn('aria-label="Add to cart: منتج 1"', form)

    def test_no_button_where_a_visitor_cannot_open_a_cart(self):
        for page in ({'cart': None}, {'served': frozenset({'shop'})}):
            html = draw(section('product-rail'), [product(1)], **page)
            self.assertNotIn('mz-mini-go', html)
            self.assertNotIn('data-mz-cart', html)
            self.assertIn('100', html)

    def test_a_product_without_a_price_is_asked_about_and_never_sold(self):
        rows = [product(1, price=None, offer='ask')]
        html = draw(section('product-rail'), rows)
        self.assertNotIn('<form', html)
        self.assertIn('اسأل عن السعر', html)
        self.assertRegex(html, r'href="https://wa\.me/201000000000\?text=[^"]+"')
        without = draw(section('product-rail'), rows, contacts={})
        self.assertIn('اسأل عن السعر', without)
        self.assertNotIn('mz-mini-go', without)

    def test_a_prescription_medicine_shows_its_price_and_no_way_to_order(self):
        for lang, words in (('ar', 'بيتصرف بروشتة من الصيدلية'), ('en', 'with a prescription')):
            html = draw(section('product-rail'), [product(1, offer='rx')], lang=lang)
            self.assertIn(words, html)
            self.assertIn('100', html)
            self.assertNotIn('mz-mini-go', html)

    def test_a_sold_out_product_says_so_and_has_no_button(self):
        html = draw(section('product-rail'), [product(1, stock='out_of_stock', offer='none')])
        self.assertIn('مش متوفر دلوقتي', html)
        self.assertNotIn('mz-mini-go', html)

    def test_a_used_products_card_says_so(self):
        html = draw(section('product-rail'), [product(1, tag='مستعمل <b>'), product(2)])
        self.assertEqual(re.findall(r'class="mz-mini-tag">([^<]*)<', html), ['مستعمل &lt;b&gt;'])

    def test_a_row_for_each_category_with_its_lowest_price_and_the_way_to_all_of_it(self):
        phones, cables = {'category': 'موبايلات', 'category_path': '/category/phones'}, {'category': 'كابلات', 'category_path': '/category/cables'}
        rows = [product(1, **phones), product(2, **phones, price={'amount': '250.00', 'currency': 'EGP'}), product(3, **cables, price=None, offer='ask')]
        html = draw(section('product-rail'), rows, lang='en', link_base='/site/shop')
        self.assertEqual(re.findall(r'<h\d class="mz-pr-name">([^<]+)<', html), ['موبايلات', 'كابلات'])
        self.assertEqual(re.findall(r'class="mz-pr-from">([^<]+)<', html), ['From 100 EGP'])
        self.assertIn('href="/site/shop/category/phones?sort=price_asc&amp;lang=en"', html)
        self.assertIn('href="/site/shop/category/cables?lang=en"', html)

    def test_products_of_no_category_in_particular_are_one_row_without_a_name(self):
        html = draw(section('product-rail', title={'ar': 'وصل حديثًا', 'en': 'Just in'}), [product(1), product(2)])
        self.assertEqual((html.count('data-mz-track'), html.count('mz-pr-head')), (1, 0))

    def test_headings_go_down_one_level_at_a_time(self):
        rows = [product(1, category='موبايلات', category_path='/category/phones')]
        self.assertEqual(re.findall(r'<(h\d)', draw(section('product-rail', title={'ar': 'منتجاتنا', 'en': 'Ours'}), rows)), ['h1', 'h2', 'h3'])
        self.assertEqual(re.findall(r'<(h\d)', draw(section('product-rail'), rows)), ['h1', 'h2', 'h3'])

    def test_with_nothing_to_show_there_is_no_heading_over_nothing(self):
        for type_id in ('product-rail', 'category-nav'):
            html = draw(section(type_id, title={'ar': 'منتجاتنا', 'en': 'Ours'}), [])
            self.assertNotIn('<section', html)
            self.assertIn('<h1 class="mz-sr">الصفحة</h1>', html)

    def test_coming_back_without_script_the_page_says_what_became_of_the_add(self):
        for said, words in (('added', 'اتضاف للسلة'), ('stock', 'أكتر من المتاح'), ('price', 'من غير سعر')):
            self.assertRegex(draw(section('product-rail'), [product(1)], cart_said=said), f'role="status">[^<]*{words}')
        self.assertNotIn('role="status"', draw(section('product-rail'), [product(1)], cart_said='<b>'))


class CategoryTests(unittest.TestCase):
    ROWS = [{'key': 'c1', 'name': 'موبايلات', 'href': '/category/phones', 'count': '1', 'image': {'src': '/uploads/a.webp', 'alt': ''}},
            {'key': 'c2', 'name': 'كابلات', 'href': '/category/cables', 'count': '12', 'image': None}]

    def test_each_leads_to_its_page_with_how_many_it_holds(self):
        html = draw(section('category-nav'), self.ROWS)
        self.assertEqual(re.findall(r'class="mz-cn-item mz-tap" href="([^"]+)"', html), ['/category/phones', '/category/cables'])
        self.assertEqual(re.findall(r'mz-cn-count">([^<]+)<', html), ['منتج واحد', '12 منتج'])
        self.assertEqual((html.count('src="/uploads/a.webp"'), html.count('<svg')), (1, 1))  # no photo: an icon

    def test_the_count_can_go(self):
        s = section('category-nav')
        s['settings']['count'] = False
        self.assertNotIn('mz-cn-count', draw(s, self.ROWS))


if __name__ == '__main__':
    unittest.main()
