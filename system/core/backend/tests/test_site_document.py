"""The site document (ADR-021 D7): theme, identity, languages, analytics ids, shell defaults and
menus, checked like the section documents. No database; drafting and the one-transaction publish
are in system/erp/backend/tests/test_site_document_storage.py."""
import copy
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.site_document import (
    MAX_LANGUAGES,
    MAX_MENUS,
    default_site_document,
    languages_of,
    site_document_problems,
    site_document_schema,
)

PAGE = '0b6f3c1e-8a3d-4f7e-9a51-2c1d4e5f6a7b'


def full():
    """A site document using every part."""
    doc = default_site_document('متجر تجريبي')
    doc['identity'] = {
        'name': {'ar': 'متجر تجريبي', 'en': 'Example shop'},
        'tagline': {'ar': 'كل اللي محتاجه', 'en': 'All you need'},
        'logo': {'file': '/uploads/site/logo.svg', 'kind': 'image', 'alt': {'ar': 'متجر تجريبي', 'en': 'Example shop'}},
        'icon': {'file': '/uploads/site/icon.png', 'kind': 'image', 'alt': {'ar': 'متجر تجريبي', 'en': 'Example shop'}},
    }
    doc['theme'] = {'id': 'tech', 'overrides': {}}
    doc['analytics'] = {'ga4': 'G-AB12CD34EF', 'meta_pixel': '123456789012345'}
    doc['search_engines'] = True
    doc['shell'] = {
        'home': {'app_bar': 'home', 'bottom_bar': 'tabs', 'tab': 'i_home', 'whatsapp': True},
        'product': {'app_bar': 'inner', 'title': 'record', 'actions': ['share'], 'back': 'history',
                    'bottom_bar': 'buy'},
    }
    doc['menus'] = {
        'main': {'name': {'ar': 'القائمة الرئيسية'}, 'items': [
            {'id': 'i_shop', 'link': {'label': {'ar': 'المتجر', 'en': 'Shop'}, 'to': {'kind': 'template', 'template': 'shop'}},
             'children': [{'id': 'i_about', 'link': {'label': {'ar': 'من نحن', 'en': 'About'},
                                                      'to': {'kind': 'page', 'page': PAGE}}}]},
            {'id': 'i_wa01', 'icon': 'MessageCircle', 'link': {'label': {'ar': 'واتساب', 'en': 'WhatsApp'}, 'to': {'kind': 'whatsapp'}}},
        ]},
        'tabs': {'items': [
            {'id': 'i_home', 'icon': 'Home', 'link': {'label': {'ar': 'الرئيسية', 'en': 'Home'}, 'to': {'kind': 'page', 'page': PAGE}}},
        ]},
        'footer': {'items': []},
    }
    return doc


def problems(doc, publish=False):
    return [str(p) for p in site_document_problems(doc, publish=publish)]


class SiteDocumentTests(unittest.TestCase):
    def assertProblem(self, doc, fragment, publish=False):
        found = problems(doc, publish)
        self.assertTrue(any(fragment in p for p in found), f'{fragment!r} not in {found}')

    def test_a_new_site_saves_and_publishes(self):
        doc = default_site_document('متجر')
        self.assertEqual(problems(doc), [])
        self.assertEqual(doc['languages'], {'list': ['ar', 'en'], 'default': 'ar'})
        self.assertFalse(doc['search_engines'], 'a new site is hidden from search engines (D11)')
        found = site_document_problems(doc, publish=True)
        self.assertEqual([(str(p), p.level) for p in found],
                         [('identity.name.en: is empty; the main language\'s name is shown', 'can_wait')])

    def test_every_part(self):
        self.assertEqual(problems(full(), publish=True), [])

    def test_the_shape(self):
        doc = full()
        doc['css'] = 'body{}'
        self.assertProblem(doc, "css: isn't a field of the site document")
        self.assertProblem({**full(), 'schema': 1}, 'schema: must be 2')
        self.assertProblem({**full(), 'theme': {'id': 'neon', 'overrides': {}}}, 'theme.id: must be one of classic, tech, sign')
        own = lambda **over: {**full(), 'theme': {'id': 'tech', 'overrides': over}}
        self.assertProblem(own(link='#ff0000'), "theme.overrides.link: isn't a field here")
        self.assertProblem(own(primary='red'), 'theme.overrides.primary: must look like')
        self.assertProblem(own(primary='#ff0000\n'), 'theme.overrides.primary: must look like')
        self.assertProblem(own(arabic='exo-2'), 'theme.overrides.arabic: must be one of')  # it has no Arabic letters
        self.assertProblem(own(motion='wild'), 'theme.overrides.motion: must be one of lively, calm, none')
        self.assertProblem({**full(), 'theme': {'id': 'tech', 'overrides': {}, 'reduce_motion': 'yes'}},
                           'theme.reduce_motion: must be true or false')
        self.assertEqual(site_document_problems({**own(
            primary='#7D2438', ink='#1F2410', background='#FFF3C4', accent='#0000FF', workspace_colors=True, arabic='cairo',
            latin='exo-2', motion='calm', smooth_scroll=False)}), [])
        self.assertProblem({**full(), 'search_engines': 'yes'}, 'search_engines: must be true or false')
        self.assertEqual(problems([]), ['the site document must be a JSON object'])

    def test_languages(self):
        for value, fragment in ((['ar'], 'languages: must be {"list"'),
                                ({'list': [], 'default': 'ar'}, 'languages.list: must list language codes'),
                                ({'list': ['ar', 'ar'], 'default': 'ar'}, 'each once'),
                                ({'list': ['AR'], 'default': 'AR'}, 'languages.list: must list language codes'),
                                ({'list': ['ar', 'en'], 'default': 'fr'}, "languages.default: must be one of the site's languages"),
                                ({'list': ['ar', 'en', 'fr', 'it', 'de', 'es', 'tr'], 'default': 'ar'},
                                 f'holds at most {MAX_LANGUAGES} languages')):
            self.assertProblem({**full(), 'languages': value}, fragment)
        four = {**full(), 'languages': {'list': ['it', 'ar', 'en', 'fr'], 'default': 'ar'}}
        self.assertEqual(languages_of(four), ('ar', 'it', 'en', 'fr'), 'any language code; the default first')
        self.assertIsNone(languages_of({'languages': {'list': ['ar'], 'default': 'en'}}))

    def test_copy_is_checked_in_the_sites_languages(self):
        doc = full()
        doc['languages'] = {'list': ['ar', 'en', 'fr'], 'default': 'ar'}
        found = site_document_problems(doc, publish=True)
        self.assertIn(('menus.main.items.0.link.label.fr', 'must'), {(p.path, p.level) for p in found})
        self.assertIn(('identity.name.fr', 'can_wait'), {(p.path, p.level) for p in found})
        self.assertIn(('identity.logo.alt.fr', 'can_wait'), {(p.path, p.level) for p in found})
        doc['languages'] = {'list': ['ar'], 'default': 'ar'}
        doc['identity']['name'] = {'en': 'Example shop'}
        self.assertEqual([(str(p), p.level) for p in site_document_problems(doc, publish=True)],
                         [("identity.name.ar: is empty in the site's main language", 'must')])
        self.assertEqual(problems(doc), [], 'a draft may be unfinished')

    def test_identity_media_and_analytics(self):
        doc = full()
        doc['identity']['logo'] = {'file': 'https://cdn.example.com/logo.png', 'kind': 'image'}
        doc['identity']['slogan'] = {'ar': 'x'}
        doc['analytics'] = {'ga4': 'UA-1234', 'meta_pixel': '12ab', 'gtm': 'GTM-1'}
        found = problems(doc)
        for fragment in ('identity.logo.file: must be a file uploaded to this site',
                         "identity.slogan: isn't a field here",
                         'analytics.ga4: must look like G-AB12CD34EF',
                         'analytics.meta_pixel: must look like 123456789012345',
                         "analytics.gtm: isn't a field here"):
            self.assertTrue(any(fragment in p for p in found), (fragment, found))

    def test_shell_defaults(self):
        doc = full()
        doc['shell'] = {'sidebar': {}, 'cart': {'bottom_bar': 'float', 'actions': ['share', 'share']},
                        'shop': {'actions': ['search', 'filter', 'share']}, 'search': {'tab': 'home'}}
        found = problems(doc)
        for fragment in ("shell.sidebar: isn't a kind of page", 'shell.cart.bottom_bar: must be one of tabs',
                         'shell.cart.actions: must list some of search, share, filter, each once',
                         'shell.shop.actions: holds at most 2', 'shell.search.tab: must look like i_home'):
            self.assertTrue(any(fragment in p for p in found), (fragment, found))

    def test_menus(self):
        doc = full()
        menu = doc['menus']['main']
        menu['items'][0]['children'].append(copy.deepcopy(menu['items'][0]))
        menu['items'][1]['link']['to'] = {'kind': 'outside', 'url': 'https://evil.example/'}
        menu['items'][1]['id'] = 'i_shop'
        doc['menus']['Main Menu'] = {'items': []}
        found = problems(doc)
        for fragment in ("menus.main.items.0.children.1.children: isn't a field of this item",
                         "menus.main.items.1.link.to: the outside target isn't on the list",
                         'menus.main.items.1.id: is used twice in this list',
                         "menus.Main Menu: isn't a menu name"):
            self.assertTrue(any(fragment in p for p in found), (fragment, found))
        many = {**full(), 'menus': {f'menu_{n}': {'items': []} for n in range(MAX_MENUS + 1)}}
        self.assertProblem(many, f'menus: holds at most {MAX_MENUS} menus')
        unlabelled = full()
        unlabelled['menus']['tabs']['items'][0]['link'].pop('label')
        self.assertEqual(problems(unlabelled), [])
        self.assertProblem(unlabelled, 'menus.tabs.items.0.link.label.ar: has no label in this language', publish=True)

    def test_what_the_editor_offers_for_the_whole_site(self):
        from app.platform.site.site_document import describe

        out = describe()
        self.assertEqual(['classic', 'tech', 'sign'], [t['id'] for t in out['themes']])
        self.assertEqual(('#00A8E8', None), (out['themes'][1]['colors']['primary'], out['themes'][1]['colors']['accent']))
        self.assertIn({'id': 'exo-2', 'name': 'Exo 2', 'scripts': ['latin']}, out['typefaces'])
        for name, field in {**out['identity']['properties'], **out['menu']['items']['properties']}.items():
            if name != 'id':
                self.assertEqual({'ar', 'en'}, set(field['x-label']), name)

    def test_size(self):
        doc = full()
        doc['menus']['main']['items'][0]['children'] = [
            {'id': f'i_c{n:04d}', 'link': {'label': {'ar': 'ك' * 40, 'en': 'w' * 40}, 'to': {'kind': 'page', 'page': PAGE}}}
            for n in range(24)]
        doc['menus'] = {f'menu_{n}': copy.deepcopy(doc['menus']['main']) for n in range(MAX_MENUS)}
        for menu in doc['menus'].values():
            menu['items'] = [copy.deepcopy(menu['items'][0]) | {'id': f'i_top{n:03d}'} for n in range(12)]
        self.assertProblem(doc, 'the site document holds at most 200 KB')

    def test_schema(self):
        schema = site_document_schema()
        self.assertEqual(schema['properties']['schema'], {'const': 2})
        self.assertEqual(schema['properties']['theme']['properties']['id']['enum'], ['classic', 'tech', 'sign'])
        self.assertEqual(schema['properties']['menus']['additionalProperties']['properties']['items']['maxItems'], 12)
        self.assertIn('product', schema['properties']['shell']['propertyNames']['enum'])


if __name__ == '__main__':
    unittest.main()
