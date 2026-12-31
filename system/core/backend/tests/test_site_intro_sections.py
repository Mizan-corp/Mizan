"""The hero and the page header (`hero`, `page-header`; ADR-021 D2, PLAN M1-23a). No database.

Pins: the hero's title is the page's h1 in two tones and its paths' titles follow it; the three layouts read
the same paths; a path's products come from the shop or by hand, and one without a photo is left out; the page
header's empty title is the page's own, and still its h1; the way to a page goes only through pages this site
has; and only a theme with a texture draws one.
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

from app.platform.site import themes
from app.platform.site.assemble import PageRender, render_page
from app.platform.site.gallery import CONTACTS, PHOTOS
from app.platform.site.sections import registry
from app.platform.site.tokens import contrast, site_surfaces

TYPES = registry().types
ROWS = [{'key': 'a', 'name': 'لابتوب', 'href': '/product/a', 'image': {'src': '/uploads/t/a.webp', 'alt': ''}, 'price': None},
        {'key': 'b', 'name': 'من غير صورة', 'href': '/product/b', 'image': None, 'price': None},
        {'key': 'c', 'name': 'من غير صفحة', 'href': None, 'image': {'src': '/uploads/t/c.webp', 'alt': ''}, 'price': None}]


def section(type_id, variant=None, settings=None, **content):
    s = copy.deepcopy(TYPES[type_id].fixtures[1])
    s['variant'] = variant or s['variant']
    s['settings'].update(settings or {})
    s['content'].update(content)
    return s


def draw(*sections, lang='ar', served=None, place='page', title=None, rows=(), services=(), **page):
    data = {s['id']: {'cards.i_shop.products': list(rows), 'cards.i_repair.services': list(services)} for s in sections if s['type'] == 'hero'}
    page = PageRender(lang=lang, languages=('ar', 'en'), served=served, contacts=CONTACTS, path='/x', place=place, data=data, **page)
    html = render_page({'schema': 2, 'kind': 'page', 'sections': list(sections)}, page, types=TYPES, home='/',
                       title=title or {'ar': 'تتبع جهازك', 'en': 'Track a repair'}, site={'identity': {'name': {'ar': 'متجر'}}})
    return html.split('<main')[1].split('</main>')[0]


class HeroTests(unittest.TestCase):
    def test_the_title_is_the_h1_in_two_tones(self):
        for variant in ('split-paths', 'banner', 'split'):
            html = draw(section('hero', variant))
            self.assertRegex(html, r'<h1 class="mz-hero-title" id="[^"]+-title">صيانة أجهزتك، <span class="mz-accent">أو جهاز جديد بسعر واضح\.</span></h1>')
            self.assertEqual(html.count('<h1'), 1, variant)
        self.assertNotIn('mz-accent"', draw(section('hero', accent=None)))
        self.assertEqual(re.findall(r'<(h\d)[^>]*>(?:الصيانة|أجهزة وقطع)<', draw(section('hero'))), ['h2', 'h2'])

    def test_every_layout_reads_the_same_paths(self):
        paths = draw(section('hero'))
        self.assertEqual(re.findall(r'<a class="mz-link mz-link--(\w+)" href="([^"]+)"', paths),
                         [('primary', '/book'), ('secondary', '/track'), ('primary', '/shop')])
        self.assertEqual(re.findall(r'<a class="mz-link mz-link--\w+" href="([^"]+)"', draw(section('hero', 'banner'))), ['/book', '/shop'])
        self.assertEqual(re.findall(r'<a class="mz-card-link" href="([^"]+)"', draw(section('hero', 'split'))), ['/book', '/shop'])
        nowhere = draw(section('hero', 'split'), served=frozenset())
        self.assertNotIn('mz-card-link', nowhere)
        self.assertIn('<h2>الصيانة</h2>', nowhere)  # a path without a page is still said

    def test_a_paths_products(self):
        html = draw(section('hero'), rows=ROWS)
        self.assertEqual(re.findall(r'<(a|span) class="mz-plate', html), ['a', 'span'])  # the one without a photo is left out
        self.assertIn('href="/product/a" aria-label="لابتوب"', html)
        s = section('hero')
        s['content']['cards'][1]['products'] = [{'id': 'i_hand1', 'photo': {'kind': 'image', 'file': '/uploads/t/h.webp', 'alt': {'ar': 'شاشة'}},
                                                 'link': {'to': {'kind': 'template', 'template': 'shop'}}}]
        by_hand = draw(s)
        self.assertIn('href="/shop" aria-label="شاشة"', by_hand)
        self.assertNotIn('/uploads/t/h.webp', draw(s, rows=ROWS))  # the shop's own come first

    def test_a_card_without_a_photo_shows_services_with_their_prices(self):
        def service(name, kind, amount=None):
            return {'key': name, 'name': name, 'icon': None, 'href': None, 'price_kind': kind, 'price': amount and {'amount': amount, 'currency': 'EGP'}}
        three = [service('فحص', 'fixed', '0.00'), service('تنظيف', 'starting_at', '350.00'), service('بوردة', 'quote')]
        self.assertNotIn('mz-path-services', draw(section('hero'), services=three))  # its photo is there
        s = section('hero')
        del s['content']['cards'][0]['photo']
        html = draw(s, rows=ROWS, services=three)
        self.assertRegex(html, r'<li><span>فحص</span>\s*<bdi class="mz-sv-price mz-sv-price--free">مجانًا</bdi></li>')
        self.assertRegex(html, r'<li><span>تنظيف</span>\s*<bdi class="mz-sv-price">من 350')
        self.assertIn('<li><span>بوردة</span><span class="mz-sv-price mz-sv-price--quote">', html)
        self.assertNotIn('mz-path--short', html)
        few = draw(s, rows=ROWS, services=three[:2])
        self.assertEqual((few.count('mz-path--short'), few.count('<li><span>')), (1, 2))
        self.assertNotIn('mz-path-services', draw(s))

    def test_a_card_is_dark_or_light_on_any_background(self):
        on_dark, on_light = draw(section('hero')), draw(section('hero', settings={'surface': 'default'}))
        self.assertIn('<li class="mz-path mz-path--dark mz-path--photo">', on_dark)
        self.assertIn('<li class="mz-path mz-path--dark mz-surface-ink mz-path--photo">', on_light)
        self.assertEqual([on_dark.count('mz-path mz-surface-paper'), on_light.count('mz-path mz-surface-paper')], [1, 1])


class PageHeaderTests(unittest.TestCase):
    def test_an_empty_title_is_the_pages_and_its_h1(self):
        for variant in [v.id for v in TYPES['page-header'].live_variants]:
            html = draw(section('page-header', variant, title=None))
            self.assertRegex(html, r'<h1 class="mz-ph-title" id="[^"]+-title">تتبع جهازك</h1>')
            self.assertEqual(html.count('<h1'), 1, variant)
        self.assertIn('>Track a repair</h1>', draw(section('page-header', title=None), lang='en'))

    def test_the_way_to_the_page(self):
        def way(place, **kw):
            nav = draw(section('page-header'), place=place, **kw).split('<nav class="mz-crumbs"')[1].split('</nav>')[0]
            self.assertEqual(nav.count('<svg'), nav.count('<li>') - 1)  # an arrow between two, none after the last
            return re.findall(r'<a href="([^"]+)">([^<]+)', nav), re.findall(r'aria-current="page">([^<]+)', nav)

        # Under another page it ends there: the heading right below is this page's title.
        self.assertEqual(way('track'), ([('/', 'الرئيسية'), ('/services', 'الخدمات')], []))
        self.assertEqual(way('ticket')[0], [('/', 'الرئيسية'), ('/services', 'الخدمات'), ('/track', 'تتبع الأجهزة')])
        self.assertEqual(way('checkout', served=frozenset({'cart'}))[0], [('/', 'الرئيسية'), ('/cart', 'السلة')])
        self.assertEqual(way('track', served=frozenset()), ([('/', 'الرئيسية')], ['تتبع جهازك']))
        for html in (draw(section('page-header'), place='home'), draw(section('page-header', settings={'breadcrumbs': False}))):
            self.assertNotIn('mz-crumbs', html)

    def test_each_layout_has_its_own_extras(self):
        extras = {v: draw(section('page-header', v)) for v in ('band', 'band-photo', 'band-narrow', 'band-actions')}
        self.assertEqual([v for v, html in extras.items() if 'mz-ph-photo' in html], ['band-photo'])
        self.assertEqual([v for v, html in extras.items() if 'mz-ph-chips' in html], ['band-photo', 'band-narrow'])
        self.assertEqual([v for v, html in extras.items() if 'mz-link--whatsapp' in html], ['band-actions'])


class ThemeTests(unittest.TestCase):
    def test_only_a_theme_with_a_texture_draws_one(self):
        drawn = {t: '--mz-texture:url(' in themes.stylesheet(theme) for t, theme in themes.themes().items()}
        self.assertEqual(drawn, {'classic': False, 'tech': True, 'sign': False})

    def test_the_accent_reads_on_every_surface(self):
        for theme_id, theme in themes.themes().items():
            for name, roles in site_surfaces(theme['colors']).items():
                self.assertGreaterEqual(contrast(roles['accent'], roles['bg']), 4.5, (theme_id, name))
        ink = site_surfaces(themes.themes()['tech']['colors'])['ink']
        self.assertEqual((ink['accent'], ink['link']), ('#00A8E8', '#7FD6F7'))  # allwirya.live's two blues

    def test_the_gallerys_photos_are_small_and_there(self):
        names = {p.name for p in PHOTOS.glob('*.webp')}
        self.assertEqual(names, {'dark.webp', 'product-1.webp', 'product-2.webp', 'product-3.webp'})
        self.assertLess(sum(p.stat().st_size for p in PHOTOS.glob('*.webp')), 80_000)


if __name__ == '__main__':
    unittest.main()
