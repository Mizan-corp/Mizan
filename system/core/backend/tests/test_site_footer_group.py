"""The footer, the trust strip and the base overlays (`footer`, `trust-strip`, `nav-drawer`, `toasts`,
`back-to-top`; ADR-021 D6, PLAN M1-22). No database.

Pins: the groups take them; the footer leaves out what leads nowhere and fills {year} and {shop.name}; the
menus open from the header and the category bar only on a site that has them; and the messages carry the
site's own words, else the platform's.
"""
import copy
import os
import re
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.assemble import PageRender, render_page
from app.platform.site.documents import document_problems, new_document
from app.platform.site.gallery import CONTACTS, MENUS
from app.platform.site.icons import SOCIAL_ICONS, icon
from app.platform.site.outside_links import allowed_outside
from app.platform.site.sections import registry
from app.platform.tenancy import clock

TYPES = registry().types
ROWS = [{'key': 'a', 'name': 'لابتوبات', 'href': '/category/1'}, {'key': 'b', 'name': 'شاشات', 'href': '/category/2'}]


def section(type_id, variant=None, settings=None, **content):
    s = copy.deepcopy(TYPES[type_id].fixtures[1])
    s['variant'] = variant or s['variant']
    s['settings'].update(settings or {})
    s['content'].update(content)
    return s


def draw(lang='ar', served=None, contacts=CONTACTS, data=None, **groups):
    page = PageRender(lang=lang, languages=('ar', 'en'), served=served, contacts=contacts, path='/', data=data or {})
    return render_page({'schema': 2, 'kind': 'page', 'sections': []}, page, types=TYPES, title={'ar': 'ص'}, home='/',
                       site={'identity': {'name': {'ar': 'متجر <نور>', 'en': 'Nour'}}, 'menus': MENUS},
                       groups={k: {'sections': v if isinstance(v, list) else [v]} for k, v in groups.items()})


class GroupTests(unittest.TestCase):
    def test_the_groups_take_them(self):
        for name, types in (('footer', ('trust-strip', 'footer')), ('overlays', ('nav-drawer', 'toasts', 'back-to-top'))):
            group = {**new_document('group', name), 'sections': [section(t) for t in types]}
            self.assertEqual(document_problems(group, kind='group', template=name, types=TYPES, publish=True), [], name)
        page = {**new_document('page'), 'sections': [section('trust-strip')]}
        self.assertEqual(document_problems(page, kind='page', template=None, types=TYPES, publish=True), [])


class FooterTests(unittest.TestCase):
    def test_only_links_that_lead_somewhere_and_the_columns_that_keep_some(self):
        html = draw(served=frozenset({'shop', 'cart'}), footer=section('footer'))
        columns = re.findall(r'<div class="mz-ft-col"><h2 [^>]*>([^<]+)</h2>', html)
        self.assertEqual(columns, ['المتجر', 'مناطق التوصيل'])  # the services' links lead nowhere here
        self.assertEqual(re.findall(r'<li><a href="([^"]+)"', html), ['/shop', '/cart'])
        self.assertIn('class="mz-link mz-link--whatsapp" href="https://wa.me/201000000000"', html)
        self.assertNotIn('احجز صيانة', html)

    def test_how_to_reach_the_shop_takes_its_own_links(self):
        self.assertIn('href="mailto:shop@example.com"', draw(footer=section('footer')))
        without = draw(footer=section('footer'), contacts={})
        self.assertIn('١٢ شارع المثال، القاهرة', without)
        self.assertNotIn('mailto:', without)

    def test_the_last_line_knows_the_year_and_the_name(self):
        year = clock.today().year
        for footer in (section('footer'), section('footer', bottom_text=None), section('footer', 'stacked')):
            self.assertIn(f'<p>© {year} متجر &lt;نور&gt;</p>', draw(footer=footer))
        self.assertIn(f'<p>© {year} Nour</p>', draw('en', footer=section('footer')))

    def test_the_year_is_new_from_midnight_in_cairo(self):
        for hour, minute, day, year in ((23, 59, datetime(2026, 12, 31), 2026), (0, 30, datetime(2027, 1, 1), 2027)):
            with patch.object(clock, 'now', lambda at=day.replace(hour=hour, minute=minute, tzinfo=clock.TZ): at):
                self.assertIn(f'<p>© {year} Nour</p>', draw('en', footer=section('footer')))

    def test_the_shops_pages(self):
        html = draw(footer=section('footer'))
        self.assertIn('href="https://www.facebook.com/example" rel="noopener" title="فيسبوك"', html)
        for name in SOCIAL_ICONS:
            self.assertIn('<svg', str(icon(name)))
        elsewhere = [{'id': 'i_other', 'network': 'facebook', 'link': {'to': {'kind': 'outside', 'url': 'https://evil.example/'}}}]
        self.assertFalse(allowed_outside('https://evil.example/'))
        self.assertNotIn('evil.example', draw(footer=section('footer', socials=elsewhere)))

    def test_the_short_one(self):
        html = draw(footer=section('footer', 'stacked'))
        self.assertEqual(html.count('<ul class="mz-ft-links">'), 1)  # one row of links
        self.assertNotIn('mz-ft-title', html)


class MenuTests(unittest.TestCase):
    def test_the_buttons_only_where_there_is_something_to_open(self):
        header = [section('header'), section('category-bar')]
        data = {header[1]['id']: {'nav': ROWS}}
        without = draw(header=header, data=data)
        self.assertNotIn('data-mz-open="mz-', without)
        html = draw(header=header, data=data, overlays=[section('nav-drawer'), {**section('nav-drawer', 'category-sheet'), 'id': 's_categories1'}])
        for name in ('mz-menu', 'mz-categories'):
            self.assertIn(f'href="#{name}" data-mz-open="{name}"', html)
            self.assertIn(f'id="{name}" data-mz-overlay=', html)

    def test_the_menu(self):
        html = draw(overlays=section('nav-drawer')).split('<dialog')[1]
        self.assertEqual(re.findall(r'<a class="mz-nd-link" href="([^"]+)"', html), ['/shop', '/services', '/blog', '/compare'])
        self.assertIn('<ul class="mz-nd-more"><li><a href="/book">', html)
        self.assertEqual(html.count('data-mz-item'), 6)  # four links, the two buttons, the last row
        self.assertIn('<h2 class="mz-ov-title mz-sr" id="mz-menu-title">القائمة</h2>', html)
        bare = draw(overlays=section('nav-drawer', settings={'show_contact': False, 'show_account': False})).split('<dialog')[1]
        self.assertNotIn('wa.me', bare)
        self.assertNotIn('hreflang', bare)

    def test_the_categories(self):
        s = section('nav-drawer', 'category-sheet')
        html = draw(overlays=s, data={s['id']: {'categories': ROWS}}).split('mz-nd-cats">')[1]
        self.assertEqual(re.findall(r'<li><a href="([^"]+)">([^<]+)', html), [('/category/1', 'لابتوبات'), ('/category/2', 'شاشات')])
        self.assertIn('mz-nd-all" href="/shop"', html)


class SmallTests(unittest.TestCase):
    def test_the_messages_words(self):
        html = draw(overlays=section('toasts', added={'ar': 'اتضاف "للسلة"', 'en': 'In the bag'}))
        self.assertIn('data-text-added="اتضاف &#34;للسلة&#34;"', html)
        self.assertIn('data-text-saved="أُضيف إلى المفضلة"', html)
        self.assertIn('data-text-added="In the bag"', draw('en', overlays=section('toasts', added={'ar': 'x', 'en': 'In the bag'})))

    def test_back_to_top_is_a_link_to_the_content(self):
        self.assertRegex(draw(overlays=section('back-to-top')), r'<a class="mz-top mz-surface-ink" href="#mz-main" data-mz-top title="ارجع لأول الصفحة">')

    def test_a_fact_is_a_link_when_it_leads_somewhere(self):
        html = draw(footer=section('trust-strip'))
        self.assertEqual(html.count('class="mz-trust-icon"'), 4)
        self.assertIn('mz-trust--strip" data-mz-items aria-label="وعودنا"', html)
        self.assertEqual(re.findall(r'<a class="mz-trust-title" href="([^"]+)"', html), ['https://wa.me/201000000000'])
        self.assertNotIn('<a class="mz-trust-title"', draw(footer=section('trust-strip', 'grid-2'), contacts={}))


if __name__ == '__main__':
    unittest.main()
