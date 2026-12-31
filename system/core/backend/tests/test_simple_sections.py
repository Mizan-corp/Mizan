"""The on-page editor's ready sections (ADR-017 D5, Phase 4): every kind builds a valid, bounded
section with fresh ids, the engine's limits are said in plain words, and the routes write nothing.

Pure functions plus a mocked route, like tests/test_simple_page_preview.py.
"""
import os
import re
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
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db.base import get_db  # noqa: E402
from app.dependencies import get_current_user  # noqa: E402
from app.framework.manifest import page_card_problems, page_problems  # noqa: E402
from app.platform.site import service as site_service  # noqa: E402
from app.platform.site.simple import kit, sections  # noqa: E402
from app.platform.site.simple.site_kit import site_kit  # noqa: E402
from app.platform.tenancy.context import current_tenant_id  # noqa: E402

T = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
PAGE = uuid.UUID('00000000-0000-4000-8000-0000000000bb')
P = [str(uuid.UUID(int=i + 1)) for i in range(8)]
C1, C2 = str(uuid.UUID(int=101)), str(uuid.UUID(int=102))


def facts(**extra):
    out = {'languages': ['ar', 'en'], 'activity': 'retail', 'has_inventory': True, 'has_helpdesk': True, 'strips': {}, 'module_pages': set(),
           'whatsapp': '01012345678', 'header_whatsapp': False,
           'products': [{'id': pid, 'name': f'منتج {i}', 'name_en': f'Product {i}', 'price': '100.00', 'image_url': None,
                         'category_id': C1 if i < 5 else C2} for i, pid in enumerate(P)],
           'categories': [{'id': C1, 'name': 'لابتوبات', 'count': 5}, {'id': C2, 'name': 'ماوسات', 'count': 3}],
           'services': [{'name': 'صيانة', 'name_en': 'Repair', 'price': '100.00', 'currency': 'EGP'}],
           'pages': ['/', '/home', '/shop', '/product', '/category', '/services', '/contact', '/policies']}
    out.update(extra)
    return out


ANSWERS = {'name': {'ar': 'وريا', 'en': 'Wirya'}, 'whatsapp': '01012345678', 'logo': {'kind': 'none'},
           'colors': {'primary': '#0B6CF0', 'dark': '#0E2240', 'background': '#FFFFFF', 'card': '#F5F6F8', 'foreground': '#111111'},
           'languages': ['ar', 'en'], 'activity': 'retail',
           'sells': {'products': True, 'services': True, 'track': False, 'accounts': False}}


def kit_pages():
    pages, _ = kit.build_pages(ANSWERS, site_kit('retail'), {'has_inventory': True, 'has_helpdesk': True, 'has_tracking': True,
                                                            'categories': [{'id': C1, 'name': 'لابتوبات'}]})
    return {p['role']: p['tree'] for p in pages}


def ids(node):
    yield node['id']
    for child in node.get('children') or []:
        yield from ids(child)


def build(kind, options=None, f=None):
    f = f or facts()
    return sections.build(kind, sections.options_for(kind, options or {}, f, 12), f)


class BuildTests(unittest.TestCase):
    def test_every_kind_is_a_valid_bounded_section_on_the_kit_home(self):
        home = kit_pages()['home']
        options = {'banner': {'background': 'photo', 'photo': '/uploads/t/x/site_image/a.webp', 'link': '/shop'},
                   'hours': {'address': 'شارع الجيش، السويس', 'hours': '', 'map': 'https://maps.app.goo.gl/AbC123'}}
        for kind in sections.KINDS:
            with self.subTest(kind=kind):
                rows = build(kind, options.get(kind))
                self.assertTrue(1 <= len(rows) <= 2)
                tree = {**home, 'children': home['children'][:1] + rows + home['children'][1:]}
                self.assertEqual(page_problems(tree, ('ar', 'en')), [])
                every = list(ids(tree))
                self.assertEqual(len(every), len(set(every)), 'fresh ids only')
                self.assertEqual(site_service.synthetic_scope_violations(tree, 'shop.example', include_bound=False), [],
                                 'no address off the site inside a page, except the trusted outside links')

    def test_two_builds_never_share_an_id(self):
        a, b = build('why'), build('why')
        self.assertFalse(set(ids(a[0])) & set(ids(b[0])))

    def test_product_sections_are_fixed_cards_with_their_title_band(self):
        title, cards = build('products', {'count': 6})
        self.assertEqual(title['children'][0]['children'][0]['type'], 'heading')
        card = cards['children'][0]['card']
        self.assertEqual(page_card_problems(card, 'column', ('ar', 'en')), [])
        self.assertEqual(card['content']['ar']['limit'], 6)
        # «الأحدث»: the six newest on the site, in the gallery's own order, pinned (round 6)
        self.assertEqual(card['content']['ar']['products'], P[:6])
        _, cards = build('products', {'count': 4, 'pick': P[:2]})
        self.assertEqual(cards['children'][0]['card']['content']['en']['products'], P[:2])
        self.assertEqual(cards['children'][0]['card']['content']['en']['limit'], 2)
        title, cards = build('category', {'category_id': C2, 'count': 6})
        self.assertEqual(title['children'][0]['children'][0]['content']['en']['text'], 'ماوسات')
        self.assertEqual(cards['children'][0]['card']['content']['ar']['products'], P[5:8])

    def test_texts_owners_replace_are_the_starter_lines(self):
        starter = set(sections.starter_lines())
        banner = build('banner', {'background': 'brand', 'link': '/contact'})[0]
        texts = [n['content'][lang].get('text') or n['content'][lang].get('html') for n in kit_walk(banner)
                 for lang in ('ar', 'en') if n['type'] in ('heading', 'text')]
        self.assertTrue(any(t in starter or any(s in (t or '') for s in starter) for t in texts))
        self.assertEqual(kit_walk(banner)[-1]['content']['ar']['href'], '/contact')
        hours = build('hours', {'address': 'شارع الجيش', 'hours': ''})[0]
        address = [n for n in kit_walk(hours) if n['type'] == 'text'][0]
        self.assertEqual(address['content']['ar']['html'], '<p>شارع الجيش</p>')
        self.assertEqual(address['content']['en']['html'], '', 'English shows the Arabic until written')

    def test_the_whatsapp_section_has_a_real_chat_button(self):
        from urllib.parse import parse_qs, urlsplit

        from app.platform.site.outside_links import trusted_web_link
        rows = build('whatsapp', {'number': '+20 101 234 5678'})
        self.assertIn('+20 101 234 5678', str(rows))
        button = [n for n in kit_walk(rows[0]) if n['type'] == 'button']
        self.assertEqual(len(button), 1)
        for lang, label, message in (('ar', 'كلّمنا على واتساب', 'أهلاً، شفت موقعكم وعندي سؤال.'),
                                     ('en', 'Chat with us on WhatsApp', 'Hello, I saw your website and I have a question.')):
            content = button[0]['content'][lang]
            self.assertEqual(content['label'], label)
            url = urlsplit(content['href'])
            self.assertEqual((url.scheme, url.hostname, url.path), ('https', 'wa.me', '/201012345678'))
            self.assertEqual(parse_qs(url.query)['text'], [message])
            self.assertTrue(trusted_web_link(content['href']))
        # A local Egyptian mobile (the shop's own number by default) gets its country code.
        self.assertIn('https://wa.me/201012345678?text=', str(build('whatsapp', {})))
        self.assertNotIn('زرار واتساب فوق', str(build('whatsapp', {}, facts(header_whatsapp=True))))

    def test_the_ask_section_is_a_form_that_always_leaves_a_way_to_answer(self):
        from app.platform.site.render import render_page
        for activity, title in (('electronics', 'اطلب أي جهاز أو قطعة'), ('fashion', 'اطلب أي موديل أو مقاس'), ('grocery', 'مش لاقي اللي بتدور عليه؟')):
            with self.subTest(activity=activity):
                rows = sections.build('ask', {}, facts(activity=activity))
                html = render_page({'id': 'n_root', 'type': 'section', 'settings': {}, 'content': {}, 'children': rows}, 'ar',
                                   form_action_base='/forms')
                self.assertIn(title, html)
                self.assertEqual(re.findall(r'<input class="mz-form-input"[^>]* name="(\w+)"', html), ['name', 'phone', 'message'])
                phone = re.search(r'<input[^>]* name="phone"[^>]*>', html).group(0)
                self.assertIn(' required', phone)
                self.assertIn('ابعت الطلب', html)
        self.assertEqual(sections.starter_lines().count('اكتب اللي بتدور عليه وسيب رقمك.'), 0, 'finished words, not an example to replace')

    def test_the_hours_section_opens_the_map_only_with_a_google_maps_link(self):
        self.assertFalse([n for n in kit_walk(build('hours', {'address': 'x'})[0]) if n['type'] == 'button'])
        for link in ('https://maps.app.goo.gl/AbC123', 'https://www.google.com/maps/place/Suez',
                     'https://maps.google.com/?q=30.0,32.5', 'https://goo.gl/maps/xyz'):
            with self.subTest(link=link):
                rows = build('hours', {'address': 'شارع الجيش', 'map': link})
                button = [n for n in kit_walk(rows[0]) if n['type'] == 'button']
                self.assertEqual([button[0]['content'][lang] for lang in ('ar', 'en')],
                                 [{'label': 'افتح الخريطة', 'href': link}, {'label': 'Open the map', 'href': link}])
        for link in ('https://evil.test/maps', 'http://maps.app.goo.gl/x', 'https://www.google.com/search?q=x',
                     'https://wa.me/2010', 'javascript:alert(1)', 5):
            with self.subTest(link=link):
                with self.assertRaises(HTTPException) as ctx:
                    sections.options_for('hours', {'map': link}, facts(), 12)
                self.assertEqual(ctx.exception.status_code, 422)


def kit_walk(node):
    out = [node]
    for child in node.get('children') or []:
        out += kit_walk(child)
    return out


class OptionsAndLimitsTests(unittest.TestCase):
    def test_options_are_checked_and_bounded(self):
        f = facts()
        bad = [('products', {'count': 5}), ('products', {'pick': [str(uuid.uuid4())]}), ('products', {'extra': 1}),
               ('category', {'category_id': str(uuid.uuid4())}), ('banner', {'background': 'photo', 'photo': 'https://x.test/a.png'}),
               ('banner', {'background': 'brand', 'link': 'https://evil.test'}), ('whatsapp', {'number': 'call me'}),
               ('faq', {'count': 9}), ('categories', {'ids': ['nope']})]
        for kind, options in bad:
            with self.subTest(kind=kind, options=options):
                with self.assertRaises(HTTPException) as ctx:
                    sections.options_for(kind, options, f, 12)
                self.assertEqual(ctx.exception.status_code, 422)
                self.assertRegex(ctx.exception.detail, '[\u0600-\u06FF]')
        self.assertEqual(sections.options_for('products', {'count': 6}, f, 2)['count'], 2, 'capped by the cards left')
        self.assertEqual(sections.options_for('products', {'count': 4}, f, 12)['pick'], P[:4], 'the preview\'s rule: the newest first')

    def test_room_on_a_page_in_the_owners_words(self):
        pages = kit_pages()
        self.assertEqual(sections.product_room(pages['category'])[2], 'repeat')
        self.assertEqual(sections.product_room(pages['policies']), (4, 12, None))
        home = pages['home']
        # Kit v3's home draws its products with the product rail (ADR-020 P2-D6), not a card section.
        self.assertEqual(sections.product_room(home), (4, 12, None))
        crowded = {**home, 'children': home['children'] + build('products', {'count': 6}) + build('products', {'count': 6})
                   + build('products', {'count': 2})}
        self.assertEqual(sections.product_room(crowded)[2], 'cards')
        four = {**pages['policies'], 'children': pages['policies']['children'] + sum((build('products', {'count': 2}) for _ in range(4)), [])}
        self.assertEqual(sections.product_room(four)[2], 'sections')
        for reason in sections.ROOM_REASON.values():
            self.assertRegex(reason, '[\u0600-\u06FF]')

    def test_products_on_the_site_are_read_from_the_stored_record(self):
        self.assertEqual(sections.on_site_ids('{"products": ["%s"], "show_price": true}' % P[0]), [P[0]])
        self.assertEqual(sections.on_site_ids({'products': [P[1]]}), [P[1]])
        self.assertEqual(sections.on_site_ids(None), [])
        self.assertEqual(sections.on_site_ids('not json'), [])

    def test_what_a_workspace_cannot_add_and_why(self):
        self.assertIsNone(sections.availability('products', facts()))
        self.assertIn('المخزن', sections.availability('products', facts(has_inventory=False)))
        self.assertIn('منتجات', sections.availability('category', facts(products=[])))
        self.assertIn('صفحة الفئة', sections.availability('categories', facts(pages=['/', '/shop'])))
        self.assertIn('الدعم الفني', sections.availability('services', facts(has_helpdesk=False)))
        for kind in ('banner', 'why', 'reviews', 'faq', 'ask', 'hours', 'whatsapp'):
            self.assertIsNone(sections.availability(kind, facts(has_inventory=False, has_helpdesk=False, products=[])))


class RouteTests(unittest.TestCase):
    def setUp(self):
        from app.platform.site.simple.router import router
        self.flag = True
        self.page = SimpleNamespace(id=PAGE, status='draft')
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
            return SimpleNamespace(id=uuid.uuid4(), full_name='Owner', tenant_id=T, effective_permissions=frozenset({'site.design'}))

        async def db():
            yield self.db

        async def enabled(*_):
            return self.flag

        app.dependency_overrides[get_current_user] = user
        app.dependency_overrides[get_db] = db
        app.include_router(router)
        self.client = TestClient(app)
        self.check = AsyncMock()
        self.patches = [patch('app.platform.site.simple_flag.simple_studio_enabled', enabled),
                        patch('app.platform.site.simple.sections.facts', AsyncMock(return_value=facts())),
                        patch('app.platform.site.service.check_bound_tree', self.check)]
        for p in self.patches:
            p.start()
        self.home = kit_pages()['home']

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def test_gallery_lists_every_kind_with_the_shops_data(self):
        out = self.client.get('/site/simple/sections').json()
        self.assertEqual([k['kind'] for k in out['kinds']], list(sections.KINDS))
        self.assertTrue(all(k['reason'] is None for k in out['kinds']))
        self.assertEqual(len(out['data']['products']), 8)
        self.assertEqual(out['data']['ask'], site_kit('retail')['labels']['ask'])
        self.assertIn('اكتب هنا كلام العميل زي ما قاله.', out['starter'])
        self.flag = False
        self.assertEqual(self.client.get('/site/simple/sections').status_code, 404)

    def test_add_returns_checked_rows_and_writes_nothing(self):
        r = self.client.post('/site/simple/sections/products', json={'page_id': str(PAGE), 'tree': self.home, 'at': 2, 'options': {'count': 2}})
        self.assertEqual(r.status_code, 200)
        out = r.json()
        self.assertEqual(len(out['rows']), 2)
        combined = self.check.await_args.args[1]
        self.assertEqual(combined['children'][2:4], out['rows'])
        self.db.commit.assert_not_called()

    def test_refusals_are_plain(self):
        category = kit_pages()['category']
        r = self.client.post('/site/simple/sections/products', json={'page_id': str(PAGE), 'tree': category, 'at': 1})
        self.assertEqual(r.status_code, 422)
        self.assertIn('صفحة الفئة', r.json()['detail'])
        self.check.side_effect = HTTPException(422, 'engine says no')
        r = self.client.post('/site/simple/sections/why', json={'page_id': str(PAGE), 'tree': self.home, 'at': 1})
        self.assertEqual((r.status_code, r.json()['detail']), (422, 'القسم ده مينفعش يتحط في الصفحة دي.'))
        self.check.side_effect = None
        self.assertEqual(self.client.post('/site/simple/sections/map', json={'page_id': str(PAGE), 'tree': self.home, 'at': 1}).status_code, 404)
        self.assertEqual(self.client.post('/site/simple/sections/why', json={'page_id': str(uuid.uuid4()), 'tree': self.home, 'at': 1}).status_code, 404)
        self.assertEqual(self.client.post('/site/simple/sections/why', json={'page_id': str(PAGE), 'tree': self.home, 'at': 99}).status_code, 422)
        self.assertEqual(self.client.post('/site/simple/sections/why', json={'page_id': str(PAGE), 'tree': self.home, 'at': 1, 'x': 1}).status_code, 422)


if __name__ == '__main__':
    unittest.main()
