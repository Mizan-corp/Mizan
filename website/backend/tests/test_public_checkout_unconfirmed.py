"""A confirmation address confirms only the order it belongs to (E1-01 follow-up, sf5 trial).

`/checkout?ordered=<any code>` without the order's token or the cart that placed it said «تم استلام
طلبك بنجاح!» and printed the code, so a crafted link confirmed an order that does not exist. The
route now looks the order up for every site with a checkout, with the storefront chrome or
without: the browser whose cart placed it, or the holder of its token, gets the confirmation; any
other visitor gets a neutral note with no code and no claim that an order arrived.
"""
import os
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.platform.tenancy.context import current_tenant_id  # noqa: E402
from website_api.routers import public_pages as pp  # noqa: E402

TID = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
CODE = 'ORD-202612-4383-2'


def checkout_tree():
    return {'id': 'n_root01', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
        {'id': 'n_cols01', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
            {'id': 'n_col001', 'type': 'column', 'settings': {}, 'content': {}, 'children': [
                {'id': 'n_chk001', 'type': 'checkout', 'settings': {'desktop': {}}, 'content': {}}]}]}]}


class TheCheckoutAddress(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.token = current_tenant_id.set(TID)

    def tearDown(self):
        current_tenant_id.reset(self.token)

    async def render(self, lang, found, token=None):
        page = types.SimpleNamespace(slug='checkout', titles={'ar': 'إتمام الطلب', 'en': 'Checkout'},
                                     published_tree=checkout_tree())
        look = AsyncMock(return_value=found)
        with patch.object(pp, 'get_active_modules', AsyncMock(return_value=['inventory'])), \
                patch.object(pp, '_order_confirmation', look):
            html = await pp._render_public(
                AsyncMock(), page, {}, TID, 'https://sites.example/site/wirya/checkout',
                link_base='/site/wirya', lang_override=lang, site_root='/site/wirya',
                cart_cookie='c' * 43, cart_allow_data=True,
                checkout={'post_base': '/cart/wirya/checkout/checkout', 'ordered': CODE, 'order_token': token,
                          'prefill': None})
        return html, look

    async def test_a_code_alone_is_looked_up_and_neither_repeated_nor_confirmed(self):
        for lang, note, claim in (
                ('ar', 'لو طلبت من المحل، هنكلمك على رقمك نأكد الطلب.', 'تم استلام طلبك'),
                ('en', 'If you ordered from this shop, we will call you on your number to confirm it.', 'Thank you')):
            with self.subTest(lang=lang):
                html, look = await self.render(lang, None)
                look.assert_awaited_once()
                self.assertEqual(look.await_args.args[1:4], ('c' * 43, CODE, lang))
                self.assertIn(note, html)
                self.assertNotIn(CODE, html)
                self.assertNotIn(claim, html)

    async def test_the_order_found_for_this_browser_is_confirmed_with_its_number(self):
        html, look = await self.render('en', {'number': CODE, 'lines': []}, token='t' * 43)
        self.assertEqual(look.await_args.args[4], 't' * 43)
        self.assertIn('Thank you! We will call you to confirm your order.', html)
        self.assertIn(f'Order number: {CODE}', html)


if __name__ == '__main__':
    unittest.main()
