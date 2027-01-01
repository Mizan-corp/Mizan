"""An older page as sections (app/platform/site/older_pages.py) and the site a try-out makes of it (tryout.py): the owner's
own words come over, and what no section shows is named, never dropped."""
import json
import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import older_pages, tryout  # noqa: E402
from app.platform.site.documents import document_problems  # noqa: E402
from app.platform.site.sections import registry  # noqa: E402
from app.platform.site.simple import kit, sections  # noqa: E402
from app.platform.site.simple.site_kit import site_kit  # noqa: E402
from app.platform.site.site_document import site_document_problems  # noqa: E402
from tests.test_simple_sections import ANSWERS, C1, C2, P, facts  # noqa: E402

TYPES = registry().types
LANGS = ('ar', 'en')
SHOP = older_pages.Shop(LANGS, {s: str(uuid.uuid4()) for s in ('home', 'shop', 'category', 'services', 'contact')}, True)
PHOTO = '/uploads/t/x/site_image/file-1.jpg'


def read(rows, home=True):
    page, _ = older_pages.page({'type': 'section', 'children': rows}, SHOP, TYPES, home=home)
    problems = [str(p) for p in document_problems(page.document, kind='page', template=None, types=TYPES, site_languages=LANGS)
                if 'must name a target kind' not in str(p)]
    return page, problems


def built(kind, **options):
    o = {'count': 3, 'title': {}, 'pick': None, 'button': True, 'background': 'brand', 'link': '/shop', 'number': '01012345678',
         'digits': '201012345678', 'address': '', 'hours': '', 'map': None, 'categories': facts()['categories'], **options}
    return sections.build(kind, o, facts())


class OlderRows(unittest.TestCase):
    def one(self, rows, **kw):
        page, problems = read(rows, **kw)
        self.assertEqual((problems, page.missing, len(page.document['sections'])), ([], [], 1))
        return page.document['sections'][0]

    def test_a_sentence_mizan_wrote_before_comes_over_as_it_is_said_now(self):
        said = older_pages.words({'content': {'ar': {'a': 'أخبرنا بما تحتاجه وسنتصل بك.', 'b': 'أخبرنا بما تحتاجه'}}}, 'a', LANGS)
        self.assertEqual({'ar': 'قول لنا محتاج إيه وهنكلمك.'}, said)
        self.assertEqual({'ar': 'أخبرنا بما تحتاجه'}, older_pages.words({'content': {'ar': {'b': 'أخبرنا بما تحتاجه'}}}, 'b', LANGS))

    def test_what_the_owner_adds_from_the_gallery_comes_over_in_his_words(self):
        s = self.one(built('products', pick=P[:2]))
        self.assertEqual((s['type'], s['data']['products']['ids'], s['content']['title']['ar']), ('product-rail', P[:2], 'منتجات مختارة'))
        s = self.one(built('categories'))
        self.assertEqual((s['type'], s['data']['categories']['ids'], s['content']['title']['en']), ('category-nav', [C1, C2], 'Shop by category'))
        s = self.one(built('faq'))
        self.assertEqual((s['type'], len(s['content']['items']), s['content']['title']['ar']), ('faq', 3, 'أسئلة بتتسأل كتير'))
        s = self.one(built('reviews'))
        first = s['content']['items'][0]
        self.assertEqual((s['type'], len(s['content']['items']), s['content']['title']['ar'], first['name']['ar'], first['quote']['en']),
                         ('reviews', 3, 'قالوا عننا', 'اسم العميل الأول', '<p>Write the customer’s words here, as they said them.</p>'))
        s = self.one(built('why'))
        self.assertEqual((s['type'], s['content']['items'][0]['title']['ar']), ('features', site_kit('retail')['why'][0]['ar']))
        s = self.one(built('banner'))
        self.assertEqual((s['type'], s['content']['actions'][0]['link']['to']), ('cta-band', {'kind': 'template', 'template': 'shop'}))
        s = self.one(built('banner', background='photo', photo=PHOTO))
        self.assertEqual((s['type'], s['variant'], s['content']['photo']['file']), ('image-with-text', 'panel', PHOTO))
        s = self.one(built('whatsapp'))
        self.assertEqual(s['content']['actions'][0]['link']['to']['text']['en'], 'Hello, I saw your website and I have a question.')

    def test_what_has_no_section_is_named_as_the_owner_knows_it(self):
        for rows, name in (([node('columns', [node('column', [node('gallery', images=[])])])], 'معرض صور'),
                           ([title('صور المحل'), node('columns', [node('column', [node('gallery', images=[])])])], 'صور المحل')):
            with self.subTest(name=name):
                page, _ = read(rows)
                self.assertEqual(([m['ar'] for m in page.missing], page.document['sections']), ([name], []))

    def test_copy_that_does_not_fit_is_named_and_never_cut(self):
        long = 'كلام ' * 40
        page, problems = read([node('columns', [node('column', [node('heading', text=long), node('text', html='<p>x</p>'),
                                                                node('button', label='يلا', href='/shop')])])])
        self.assertEqual((problems, page.document['sections'], [m['ar'] for m in page.missing]), ([], [], [long.strip()]))

    def test_a_button_that_leads_nowhere_is_named(self):
        page, problems = read([node('columns', [node('column', [node('heading', text='عرض'), node('text', html='<p>x</p>'), node('button', label='يلا', href='/gone')])])])
        self.assertEqual((problems, [m['ar'] for m in page.missing], page.document['sections'][0]['type']), ([], ['زرار «يلا»'], 'cta-band'))

    def test_a_hidden_row_stays_hidden(self):
        row = built('faq')[0]
        row['settings']['desktop']['visible'] = False
        page, _ = read([row])
        self.assertEqual((page.document['sections'], page.missing), ([], []))

    def test_only_the_home_page_shows_the_shops_records(self):
        page, _ = read(built('products', pick=P[:2]), home=False)
        self.assertEqual((page.document['sections'], [m['ar'] for m in page.missing]), ([], ['منتجات مختارة']))


def node(kind, children=None, **content):
    return {'id': 'n_' + uuid.uuid4().hex[:12], 'type': kind, 'settings': {'desktop': {}}, 'content': {'ar': content} if content else {},
            **({'children': children} if children is not None else {})}


def title(words):
    return node('columns', [node('column', [node('heading', text=words)])])


class TheSiteItMakes(unittest.TestCase):
    def setUp(self):
        self.pages, _ = kit.build_pages(ANSWERS, site_kit('retail'), {'has_inventory': True, 'has_helpdesk': True, 'has_tracking': True,
                                                                      'categories': [{'id': C1, 'name': 'لابتوبات'}]})
        roles = [p['role'] for p in self.pages]
        self.theme = kit.build_settings(ANSWERS, site_kit('retail'), roles, {'categories': []})

    def make(self, **over):
        rows = [SimpleNamespace(id=uuid.uuid4(), slug=p['slug'], is_home=p['role'] == 'home', titles=p['titles'], tree=over.get(p['slug'], p['tree']))
                for p in self.pages]
        return tryout.make(rows, over.get('theme', self.theme), served={r.slug for r in rows}, whatsapp=True, details={}, types=TYPES)

    def test_a_shop_the_kit_built_is_whole_and_valid(self):
        site = self.make()
        self.assertEqual(site.missing, ())
        self.assertEqual({'home', 'contact', 'policies'}, set(site.pages))
        self.assertEqual({'shop', 'product', 'category', 'cart', 'checkout', 'services'}, set(site.today))
        for name, doc in site.pages.items():
            self.assertEqual([], document_problems(doc, kind='page', template=None, types=TYPES, site_languages=LANGS, publish=True), name)
        for name, doc in site.groups.items():
            self.assertEqual([], document_problems(doc, kind='group', template=name, types=TYPES, site_languages=LANGS, publish=True), name)
        self.assertEqual([], [p for p in site_document_problems(site.site) if p.level != 'can_wait'])
        ids = [s['id'] for d in (*site.pages.values(), *site.groups.values()) for s in d['sections']]
        self.assertEqual(len(ids), len(set(ids)))
        hero = site.pages['home']['sections'][0]
        self.assertEqual(('hero', ['الخدمات', 'المتجر']), (hero['type'], [c['title']['ar'] for c in hero['content']['cards']]))
        self.assertEqual(3, len(hero['content']['cards'][0]['points']))
        # The header has the shop's name: the title says what the shop does.
        self.assertEqual('وريا', hero['content']['eyebrow']['ar'])
        self.assertNotIn('lead', hero['content'])
        self.assertGreater(len(hero['content']['title']['ar']), 20)

    def test_a_title_of_the_owner_stays_the_title(self):
        page = next(p['tree'] for p in self.pages if p['slug'] == 'home')
        tree = json.loads(json.dumps(page, ensure_ascii=False).replace('"title": "وريا"', '"title": "أحسن صيانة في السويس"'))
        content = self.make(home=tree).pages['home']['sections'][0]['content']
        self.assertEqual('أحسن صيانة في السويس', content['title']['ar'])
        self.assertIn('lead', content)

    def test_a_page_it_cannot_show_whole_stays_as_it_is(self):
        contact = next(p['tree'] for p in self.pages if p['slug'] == 'contact')
        site = self.make(contact={**contact, 'children': [*contact['children'], node('columns', [node('column', [node('gallery', images=[])])])]})
        self.assertNotIn('contact', site.pages)
        self.assertIn('contact', site.today)

    def test_the_shops_logo_is_shown_and_one_for_a_light_header_gets_a_light_plate(self):
        header = {**self.theme['header'], 'logo': PHOTO}
        for surface, plate in (('dark', False), ('light', True)):
            site = self.make(theme={**self.theme, 'header': {**header, 'surface': surface}})
            self.assertEqual((site.site['identity']['logo_on_dark']['file'], site.missing, site.light_logo), (PHOTO, (), plate))
            self.assertEqual('.mz-brand img{' in tryout.bar(site, 'ar', 'home', '/_try/off'), plate)
        self.assertFalse(self.make().light_logo)

    def test_there_is_none_without_a_home_page_or_on_a_site_of_sections(self):
        self.assertIsNone(self.make(home={'schema': 2, 'kind': 'page', 'template': None, 'sections': []}))
        self.pages = [p for p in self.pages if p['role'] != 'home']
        self.assertIsNone(self.make())

    def test_the_bar_says_who_sees_it_and_what_is_not_there(self):
        home = next(p['tree'] for p in self.pages if p['slug'] == 'home')
        site = self.make(home={**home, 'children': [*home['children'], title('صور المحل'), node('columns', [node('column', [node('gallery', images=[])])])]})
        bar = tryout.bar(site, 'ar', 'home', '/_try/off')
        for words in ('تجربة، إنت بس اللي شايفها', 'زوارك شايفين موقعك زي ما هو', 'لسه بشكلها الحالي', 'صور المحل', 'السلة', 'حقيقية وبتوصل لمحلك'):
            self.assertIn(words, bar)
        self.assertIn('Still in today&#x27;s look', tryout.bar(site, 'en', 'shop', '/_try/off'))
        shut = tryout.bar(site, 'en', 'home', '/_try/off', closed=True)
        self.assertIn('Your site is closed to visitors', shut)
        self.assertNotIn('is real and reaches your shop', shut)


if __name__ == '__main__':
    unittest.main()
