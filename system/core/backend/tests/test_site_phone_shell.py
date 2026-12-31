"""The phone shell (app/platform/site/shell.py) and the two bars it drives, `phone-app-bar` and `tab-bar`
(ADR-021 D6, PLAN M1-21). No database.

Pins: the defaults follow allwirya.live's rules for each kind of page, and the site document changes them per
kind; the app bar sits above the page and its layout follows the shell, whatever the section stores; back
leads to the page above, else home; the lit tab; the tabs give way where the page has another bar; and a
bar never draws what this site has no page for.
"""
import copy
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.assemble import PageRender, render_page
from app.platform.site.documents import TEMPLATES, document_problems, new_document
from app.platform.site.gallery import CONTACTS
from app.platform.site.icons import TAB_ICONS, icon
from app.platform.site.sections import registry
from app.platform.site.shell import DEFAULTS, PARENTS, TABS, place_of, shell_for
from app.platform.site.site_document import SHELL
from app.platform.site.sections.kinds import Check

TYPES = registry().types


def bars():
    return [copy.deepcopy(TYPES[t].fixtures[1]) for t in ('phone-app-bar', 'tab-bar')]


def draw(place='page', shell=None, served=None, path='/x', sections=None, lang='ar', languages=('ar', 'en'), **page):
    page = PageRender(lang=lang, languages=languages, served=served, contacts=CONTACTS, path=path, place=place, **page)
    return render_page({'schema': 2, 'kind': 'page', 'sections': []}, page, types=TYPES, title={'ar': 'تتبع جهازك', 'en': 'Track a repair'},
                       site={'identity': {'name': {'ar': 'متجر'}}, 'shell': shell or {}}, home='/', canonical='https://shop.example/x',
                       groups={'phone': {'sections': sections or bars()}})


def lit(html):
    return re.findall(r'<a class="mz-tab mz-tap" href="([^"]+)"[^>]*aria-current="([^"]+)"', html)


class ShellTests(unittest.TestCase):
    def test_allwiryas_rules_are_the_defaults(self):
        self.assertEqual([p for p in ('home', 'page', *TEMPLATES) if shell_for(p)['app_bar'] == 'home'], ['home'])
        self.assertEqual({p: shell_for(p)['bottom_bar'] for p in TEMPLATES if shell_for(p)['bottom_bar'] != 'tabs'},
                         {'product': 'buy', 'digital-product': 'buy', 'checkout': 'submit'})
        self.assertEqual([p for p in TEMPLATES if not shell_for(p)['whatsapp']], ['product', 'cart', 'checkout', 'order', 'digital-product'])
        self.assertEqual(shell_for('category')['actions'], ('search', 'filter'))
        self.assertEqual(shell_for('checkout')['actions'], ())

    def test_every_default_could_be_stored(self):
        check = Check(languages=('ar',))
        for place in ('home', 'page', *TEMPLATES):
            stored = {k: list(v) if isinstance(v, tuple) else v for k, v in shell_for(place).items()}
            self.assertEqual(SHELL.problems(stored, 'shell', check), [], place)
        for rules in (DEFAULTS, PARENTS, TABS):
            self.assertLessEqual(set(rules), {'home', 'page', *TEMPLATES})

    def test_the_site_document_changes_one_kind_of_page(self):
        stored = {'cart': {'bottom_bar': 'none', 'whatsapp': True, 'tab': None}}
        self.assertEqual((shell_for('cart', stored)['bottom_bar'], shell_for('cart', stored)['whatsapp']), ('none', True))
        self.assertEqual(shell_for('shop', stored), shell_for('shop'))

    def test_a_page_at_a_system_address_follows_its_rules(self):
        self.assertEqual([place_of('x', True), place_of('shop'), place_of('services'), place_of('about'), place_of(None)],
                         ['home', 'shop', 'service-list', 'page', 'page'])


class AppBarTests(unittest.TestCase):
    def test_it_sits_above_the_page_in_the_layout_of_its_kind(self):
        for place, variant in (('home', 'home'), ('track', 'inner'), ('page', 'inner')):
            html = draw(place)
            self.assertIn(f'data-mz-type="phone-app-bar" data-mz-variant="{variant}"', html)  # it stores `home`
            self.assertLess(html.index('mz-s--phone-app-bar'), html.index('<main'))
            self.assertLess(html.index('mz-s--phone-app-bar'), html.index('</header>'))  # it is the header on phones
            self.assertEqual(html.count('<header'), 1)
            self.assertGreater(html.index('mz-s--tab-bar'), html.index('</main>'))

    def test_back_leads_to_the_page_above(self):
        def back(place, **kw):
            return re.search(r'href="([^"]+)" data-nav="back"( data-mz-back)?', draw(place, **kw)).groups()

        self.assertEqual(back('track'), ('/services', ' data-mz-back'))
        self.assertEqual(back('ticket'), ('/track', ' data-mz-back'))
        self.assertEqual(back('ticket', served=frozenset({'services'}))[0], '/services')
        self.assertEqual(back('track', served=frozenset()), ('/', ' data-mz-back'))
        self.assertEqual(back('page')[0], '/')
        self.assertEqual(back('track', shell={'track': {'back': 'parent'}}), ('/services', None))

    def test_the_title_and_the_actions(self):
        html = draw('track')
        self.assertIn('<p class="mz-ab-title" dir="auto">تتبع جهازك</p>', html)
        self.assertIn('class="mz-tool mz-tap mz-ab-wa"', html)
        self.assertNotIn('data-mz-share', html)
        shared = draw('product', lang='en')
        self.assertIn('data-mz-share="https://shop.example/x?lang=en"', shared)
        self.assertNotIn('mz-ab-wa', shared)
        self.assertIn('<p class="mz-ab-title" dir="auto">متجر</p>', draw('page', shell={'page': {'title': 'site'}}))
        self.assertIn('<p class="mz-ab-title" dir="auto"></p>', draw('page', shell={'page': {'title': 'none'}}))
        self.assertNotIn('href="/search"', draw('page', shell={'page': {'actions': []}}))
        self.assertIn('data-mz-runtime="core nav overlay share"', html)

    def test_the_other_language_is_one_tap_away_on_every_page(self):
        def other(place, **kw):
            return re.findall(r'<a class="mz-tool mz-tool--language" href="([^"]+)" hreflang="(\w+)"', draw(place, **kw))

        for place in ('home', 'page', 'product', 'cart'):
            self.assertEqual([code for _, code in other(place)], ['en'], place)
            self.assertEqual([code for _, code in other(place, lang='en')], ['ar'], place)
        self.assertEqual(other('home', languages=('ar',)), [])  # a shop in one language has nothing to switch


class TabBarTests(unittest.TestCase):
    def test_the_lit_tab(self):
        for place, path, expected in (('home', '/', [('/', 'page')]), ('shop', '/shop', [('/shop', 'page')]),
                                      ('category', '/category/x', [('/shop', 'true')]), ('track', '/track', [('/services', 'true')]),
                                      ('wishlist', '/wishlist', [('/account', 'true')]), ('page', '/about', [])):
            self.assertEqual(lit(draw(place, path=path)), expected, place)
        self.assertEqual(lit(draw('page', path='/about', shell={'page': {'tab': 'i_shop'}})), [('/shop', 'true')])
        self.assertEqual(lit(draw('page', path='/about', shell={'page': {'tab': 'i_gone'}})), [])

    def test_only_tabs_that_lead_somewhere_and_their_numbers(self):
        html = draw('home', path='/', served=frozenset({'shop', 'cart'}), counts={'cart': 120})
        self.assertEqual(re.findall(r'<a class="mz-tab mz-tap" href="([^"]+)"', html), ['/', '/shop', '/cart'])
        self.assertIn('data-mz-count="cart">99+</span>', html)
        self.assertIn('data-mz-count="cart" hidden></span>', draw('home', path='/'))

    def test_they_give_way_to_another_bar(self):
        for place in ('product', 'checkout'):
            self.assertNotIn('<nav class="mz-tabs"', draw(place))
        self.assertNotIn('<nav class="mz-tabs"', draw('page', shell={'page': {'bottom_bar': 'none'}}))

    def test_every_tab_icon_is_drawn(self):
        for name in TAB_ICONS:
            self.assertIn('<svg', str(icon(name)), name)

    def test_the_group_takes_them(self):
        group = {**new_document('group', 'phone'), 'sections': bars()}
        self.assertEqual(document_problems(group, kind='group', template='phone', types=TYPES, publish=True), [])


if __name__ == '__main__':
    unittest.main()
