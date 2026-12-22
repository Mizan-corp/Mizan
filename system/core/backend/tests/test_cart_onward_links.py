"""The cart leads on to checkout, and an accepted add says so (acceptance rerun, 22 Dec 2026).

A visitor on /cart had no way to checkout unless the owner had added a button by hand, and an
add brought the visitor back to the product page with no word about it. Both are now the
blocks' own: the cart block links to the site's checkout page when it has something in it,
and the add-to-cart block confirms an accepted add with a link to the cart. Plain links and
text: the site works without JavaScript. Every href goes through _site_link (site prefix,
the visitor's ?lang=); the addresses are chosen by the server, never taken from the request.
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.platform.site.render import render_document, render_page  # noqa: E402

PRODUCT = 'b2c075bd-43bd-5924-a645-d53079717d60'
OTHER = 'c3d186ce-54ce-4a35-b756-e64180828e71'
LINE = {'id': PRODUCT, 'name': 'Mouse', 'qty': 1, 'unit': '265 ج.م', 'total': '265 ج.م'}


def page(*blocks):
    return {'id': 'n_root01', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
        {'id': 'n_cols01', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
            {'id': 'n_col001', 'type': 'column', 'settings': {}, 'content': {}, 'children': list(blocks)}]}]}


CART = {'id': 'n_cart01', 'type': 'cart', 'settings': {'desktop': {}}, 'content': {}}


def add(product):
    return {'id': 'n_add' + product[:3], 'type': 'add_to_cart', 'settings': {'desktop': {}},
            'content': {'en': {'label': 'Add to cart', 'product': product}}}


def cart(**extra):
    return {'lines': [LINE], 'total': '265 ج.م', 'set_base': '/cart/s/cart/set', **extra}


class TheCartLinksOnToCheckout(unittest.TestCase):
    def test_a_cart_with_lines_links_to_the_checkout_page(self):
        html = render_page(page(CART), lang='ar', link_base='/site/s', cart=cart(checkout_href='/checkout'))
        self.assertIn('<a class="mz-button mz-button-primary mz-cart-checkout" href="/site/s/checkout">'
                      'متابعة إتمام الطلب</a>', html)
        # After the total, so it reads as the next step.
        self.assertGreater(html.index('mz-cart-checkout'), html.index('mz-cart-grand'))

    def test_the_link_keeps_the_visitors_language(self):
        html = render_page(page(CART), lang='en', link_base='/site/s', link_lang='en',
                           cart=cart(checkout_href='/checkout'))
        self.assertIn('href="/site/s/checkout?lang=en">Proceed to checkout</a>', html)

    def test_only_a_site_path_becomes_a_link(self):
        for href in ('//evil.example/x', 'https://evil.example/', 'javascript:alert(1)', '', None, 7):
            with self.subTest(href=href):
                html = render_page(page(CART), lang='en', link_base='/site/s', cart=cart(checkout_href=href))
                self.assertNotIn('mz-cart-checkout', html)

    def test_an_empty_cart_has_nowhere_to_go(self):
        html = render_page(page(CART), lang='en', link_base='/site/s',
                           cart={'lines': [], 'total': '', 'set_base': '/x', 'checkout_href': '/checkout'})
        self.assertNotIn('mz-cart-checkout', html)

    def test_the_sample_shows_where_the_link_sits_without_linking(self):
        html = render_page(page(CART), lang='ar')
        self.assertIn('<span class="mz-button mz-button-primary mz-cart-checkout" aria-disabled="true">'
                      'متابعة إتمام الطلب</span>', html)
        self.assertNotIn('<a class="mz-button mz-button-primary mz-cart-checkout"', html)


class AnAcceptedAddSaysSo(unittest.TestCase):
    def render(self, extra, lang='ar', link_lang=None):
        return render_page(page(add(PRODUCT), add(OTHER)), lang=lang, link_base='/site/s', link_lang=link_lang,
                           cart_add_base='/cart/s/shop/add', cart=extra)

    def test_the_pressed_button_says_it_once_with_a_link_to_the_cart(self):
        html = self.render({'added': PRODUCT, 'cart_href': '/cart'})
        notice = ('<p class="mz-form-success mz-addcart-added" role="status">تمت الإضافة إلى السلة.'
                  ' <a class="mz-addcart-viewcart" href="/site/s/cart">عرض السلة</a></p>')
        self.assertEqual(html.count(notice), 1)
        self.assertLess(html.index(notice), html.index(f'value="{PRODUCT}"'))
        self.assertLess(html.index(f'value="{PRODUCT}"'), html.index(f'value="{OTHER}"'))

    def test_english_keeps_the_language(self):
        html = self.render({'added': PRODUCT, 'cart_href': '/cart'}, lang='en', link_lang='en')
        self.assertIn('Added to your cart. <a class="mz-addcart-viewcart" href="/site/s/cart?lang=en">View cart</a>',
                      html)

    def test_no_cart_page_means_the_words_without_the_link(self):
        html = self.render({'added': PRODUCT})
        self.assertIn('تمت الإضافة إلى السلة.</p>', html)
        self.assertNotIn('mz-addcart-viewcart', html)
        for href in ('//evil.example', 'https://evil.example/cart'):
            self.assertNotIn('mz-addcart-viewcart', self.render({'added': PRODUCT, 'cart_href': href}))

    def test_nothing_without_an_add_and_never_on_a_refusal(self):
        self.assertNotIn('mz-addcart-added', self.render(None))
        self.assertNotIn('mz-addcart-added', self.render({'added': 'something-else'}))
        refused = self.render({'error': 'stock'})
        self.assertIn('role="alert"', refused)
        self.assertNotIn('mz-addcart-added', refused)

    def test_an_inert_button_never_confirms(self):
        html = render_page(page(add(PRODUCT)), lang='ar', cart={'added': PRODUCT, 'cart_href': '/cart'})
        self.assertNotIn('mz-addcart-added', html)


class TheNoindexFlag(unittest.TestCase):
    def test_a_document_can_ask_not_to_be_indexed(self):
        self.assertIn('<meta name="robots" content="noindex">',
                      render_document(page(), {'titles': {'en': 'x'}, 'noindex': True}, lang='en'))
        self.assertNotIn('name="robots"', render_document(page(), {'titles': {'en': 'x'}}, lang='en'))


if __name__ == '__main__':
    unittest.main()
