"""The Simple Studio's page preview (POST /site/simple/preview): the saved page drawn the way a
visitor gets it, with the site's own styles, for the sandboxed frame in the Studio. And the inert
samples those previews show speak the page's language.

Mocked session, like tests/test_simple_studio_opt_in.py.
"""
import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models  # noqa: E402

load_all_models()
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db.base import get_db  # noqa: E402
from app.dependencies import get_current_user  # noqa: E402
from app.platform.site.render import _BASE_CSS, render_page  # noqa: E402
from app.platform.tenancy.context import current_tenant_id  # noqa: E402

T = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
PAGE = uuid.UUID('00000000-0000-4000-8000-0000000000aa')


def heading_tree(text_ar, text_en):
    return {'id': 'n_root000000000001', 'type': 'section', 'settings': {}, 'content': {}, 'children': [
        {'id': 'n_rows000000000001', 'type': 'columns', 'settings': {}, 'content': {}, 'children': [
            {'id': 'n_cols000000000001', 'type': 'column', 'settings': {}, 'content': {}, 'children': [
                {'id': 'n_head000000000001', 'type': 'heading', 'settings': {'desktop': {'level': 1}},
                 'content': {'ar': {'text': text_ar}, 'en': {'text': text_en}}}]}]}]}


class PreviewRouteTests(unittest.TestCase):
    def setUp(self):
        from app.platform.site.simple.preview import router

        self.perms = {'site.design'}
        self.flag = True
        self.page = SimpleNamespace(id=PAGE, status='published', titles={'ar': 'المتجر', 'en': 'Shop'},
                                    draft_tree=heading_tree('مسودة', 'Draft'), published_tree=heading_tree('منشور', 'Live'))
        self.db = MagicMock()
        self.db.get = AsyncMock(side_effect=lambda model, pid: self.page if pid == PAGE else None)
        app = FastAPI()

        @app.middleware('http')
        async def bind(request, call_next):
            token = current_tenant_id.set(T)
            try:
                return await call_next(request)
            finally:
                current_tenant_id.reset(token)

        async def user():
            return SimpleNamespace(id=uuid.uuid4(), full_name='Owner', tenant_id=T, effective_permissions=frozenset(self.perms))

        async def db():
            yield self.db

        app.dependency_overrides[get_current_user] = user
        app.dependency_overrides[get_db] = db
        app.include_router(router)
        self.client = TestClient(app)

        async def enabled(*_):
            return self.flag

        async def identity(tree, *a, **k):
            return tree

        theme = {'colors': {'light': {'primary': '#0B6CF0'}}, 'header': {'brand': 'Wirya', 'icons': [
            {'icon': 'cart', 'label': 'Cart', 'href': '/cart', 'badge': True}]}}
        self.patches = [
            patch('app.platform.site.simple_flag.simple_studio_enabled', enabled),
            patch('app.platform.site.service.check_bound_tree', AsyncMock()),
            patch('app.platform.site.service.resolved_settings', AsyncMock(return_value=theme)),
            # The Simple Studio's menu draft (Phase 3) is read through here; none in these tests.
            patch('app.platform.site.simple.menu.preview_settings', AsyncMock(return_value=theme)),
            patch('app.platform.site.storefront.router.context', AsyncMock(return_value=SimpleNamespace())),
            patch('app.platform.site.storefront.router._sample_route_item', AsyncMock(side_effect=lambda db, ctx, tree: ctx)),
            patch('app.platform.site.storefront.bindings.resolve_tree', identity),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def post(self, **body):
        return self.client.post('/site/simple/preview', json={'page_id': str(PAGE), **body})

    def test_the_draft_is_drawn_as_a_whole_visitor_page_with_the_site_styles(self):
        r = self.post(language='ar')
        self.assertEqual(r.status_code, 200)
        out = r.json()
        self.assertEqual((out['status'], out['draft']), ('published', True))
        html = out['html']
        self.assertIn('<!DOCTYPE html>'.lower(), html.lower())
        self.assertIn('مسودة', html)
        self.assertNotIn('منشور<', html)
        self.assertIn('.mz-link-plain{color:inherit;text-decoration:none}', html)
        self.assertIn('Wirya', html)
        self.assertIn('dir="rtl"', html)
        # No made-up cart count: a preview has no cart.
        self.assertNotIn('mz-header-icon-count', html.split('</style>')[-1])

    def test_english_and_a_page_without_a_draft(self):
        self.page.draft_tree = None
        out = self.post(language='en', device='mobile').json()
        self.assertEqual(out['draft'], False)
        self.assertIn('Live', out['html'])
        self.assertIn('dir="ltr"', out['html'])

    def test_a_video_and_a_map_are_a_still_box_in_the_frame_that_runs_no_scripts(self):
        def embed(n, url, aspect):
            return {'id': n, 'type': 'video_embed', 'settings': {'desktop': {'aspect': aspect}}, 'content': {'ar': {'url': url}, 'en': {'url': url}}}
        tree = heading_tree('مسودة', 'Draft')
        tree['children'][0]['children'][0]['children'] += [embed('n_vid1', 'https://www.youtube.com/embed/aqz-KE-bpKQ', '16:9'),
                                                           embed('n_map1', 'https://www.google.com/maps/embed?pb=1&z=2', '4:3')]
        self.page.draft_tree = tree
        for lang, words in (('ar', ('الفيديو بيظهر هنا', 'الخريطة بتظهر هنا')), ('en', ('see the video here', 'see the map here'))):
            html = self.post(language=lang).json()['html']
            self.assertNotIn('<iframe', html)
            for w in words:
                self.assertEqual(html.count(w), 1)
            self.assertIn('aspect-ratio:4/3;padding', html)

    def test_off_missing_archived_and_permissions(self):
        self.flag = False
        self.assertEqual(self.post().status_code, 404)
        self.flag = True
        self.assertEqual(self.client.post('/site/simple/preview', json={'page_id': str(uuid.uuid4())}).status_code, 404)
        self.page.status = 'archived'
        self.assertEqual(self.post().status_code, 404)
        self.page.status = 'draft'
        self.perms = {'inventory'}
        self.assertEqual(self.post().status_code, 403)
        self.perms = {'site.design'}
        self.assertEqual(self.post(language='fr').status_code, 422)
        self.assertEqual(self.post(extra=1).status_code, 422)

    def test_the_editor_draws_its_unsaved_tree_through_the_same_check(self):
        """The on-page editor (ADR-017 Phase 4) sends the draft it is editing; it is checked like
        a saved draft, drawn, and written nowhere."""
        from app.platform.site import service
        edited = heading_tree('عنوان جديد', 'New title')
        out = self.post(language='ar', tree=edited).json()
        self.assertIn('عنوان جديد', out['html'])
        self.assertNotIn('مسودة', out['html'])
        self.assertTrue(out['draft'])
        service.check_bound_tree.assert_awaited_with(self.db, edited)
        self.db.commit.assert_not_called()
        self.assertEqual(self.page.draft_tree['children'][0]['children'][0]['children'][0]['content']['ar']['text'], 'مسودة')
        self.assertEqual(self.post(language='ar', tree=self.page.published_tree).json()['draft'], False)
        self.assertEqual(self.post(tree=[1]).status_code, 422)

    def test_each_drawn_product_card_names_its_product(self):
        from app.platform.site.simple.preview import card_products
        resolved = {'id': 'n_root', 'type': 'section', 'children': [
            {'id': 'n_row', 'type': 'columns', 'children': [
                {'id': 'n_card1', 'type': 'column', 'children': [
                    {'id': 'n_name1', 'type': 'heading', 'content': {'ar': {'text': 'ماوس'}}},
                    {'id': 'n_add1', 'type': 'add_to_cart', 'content': {'en': {'label': 'Add', 'product': 'p-1'},
                                                                         'ar': {'label': 'أضف', 'product': 'p-1'}}}]},
                {'id': 'n_card2', 'type': 'column', 'children': [
                    {'id': 'n_add2', 'type': 'add_to_cart', 'content': {'ar': {'label': 'أضف', 'product': 'p-2'}}}]},
                {'id': 'n_plain', 'type': 'column', 'children': [{'id': 'n_t', 'type': 'text', 'content': {}}]}]}]}
        self.assertEqual(card_products(resolved), {'n_card1': 'p-1', 'n_card2': 'p-2'})
        self.assertEqual(self.post().json()['products'], {})


class SampleLanguageTests(unittest.TestCase):
    """The inert samples previews show are in the page's language, never English on an Arabic page."""

    def block(self, kind, content):
        return {'id': 'n_blk0000000000001', 'type': kind, 'settings': {}, 'content': content}

    def test_arabic_samples(self):
        html = render_page(self.block('account_addresses', {'ar': {'title': 'عناويني'}}), lang='ar', validate=False)
        self.assertIn('اسم المستلم', html)
        self.assertNotIn('Sample', html)
        html = render_page(self.block('account_wishlist', {'ar': {'title': 'محفوظاتي'}}), lang='ar', validate=False)
        self.assertIn('منتج للتجربة', html)
        html = render_page(self.block('services_catalog', {'ar': {'title': 'خدماتنا'}}), lang='ar', validate=False)
        self.assertIn('خدمة للتجربة', html)
        self.assertNotIn('Sample', html)
        html = render_page(self.block('cart', {'ar': {'title': 'السلة'}}), lang='ar', validate=False)
        self.assertIn('منتج تاني للتجربة', html)

    def test_english_samples_are_unchanged(self):
        html = render_page(self.block('account_addresses', {'en': {'title': 'Addresses'}}), lang='en', validate=False)
        self.assertIn('Sample recipient &middot; Sample address', html)

    def test_order_rows_have_room_between_their_parts(self):
        self.assertIn('.mz-order-row{display:flex', _BASE_CSS)


if __name__ == '__main__':
    unittest.main()
