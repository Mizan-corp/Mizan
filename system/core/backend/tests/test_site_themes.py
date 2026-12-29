"""Shop site themes (app/platform/site/themes.py, tokens.site_surfaces, manifest.site_theme_problems;
ADR-021 D8, PLAN M1-10). No database.

Pins: every shipped theme passes its checks and keeps the colours its designer chose; on every surface of
every theme, and of palettes picked to break it, each pair of SURFACE_PAIRS has the contrast it needs;
nothing but a colour, a length or a listed word gets into the CSS; every token the base and the
section types read is set by every theme; each theme is one hashed file, linked after the base, and an
unknown theme falls back to the first one; themes differ in tokens only, never in the page's markup.
"""
import copy
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.framework.manifest import SITE_THEME_CHOICES, SITE_THEME_COLORS, SITE_TYPEFACES, theme_problems
from app.platform.site import themes, typefaces
from app.platform.site.assemble import PageRender, render_page
from app.platform.site.fonts import FONT_DIR, FONT_FILES
from app.platform.site.runtime_files import APP_DIR, lookup, stylesheet_url, stylesheets
from app.platform.site.sections import registry
from app.platform.site.tokens import SURFACES, contrast, site_surfaces, surface_contrasts

SHIPPED = themes.themes()


def page_html(theme_id):
    types = registry().types
    sections = [copy.deepcopy(t.fixtures[t.version]) for t in types.values()]
    return render_page({'schema': 2, 'kind': 'page', 'sections': sections},
                       PageRender(lang='ar', languages=('ar', 'en'), path='/x'), types=types, title={'ar': 'ص'},
                       site={'theme': {'id': theme_id, 'overrides': {}}, 'identity': {'name': {'ar': 'م'}}})


class ShippedThemeTests(unittest.TestCase):
    def test_the_three_themes_in_the_order_an_owner_sees_them(self):
        self.assertEqual([(t, SHIPPED[t]['name']) for t in SHIPPED],
                         [('classic', 'ميزان الأساسي'), ('tech', 'تقني داكن'), ('sign', 'يافطة')])
        self.assertEqual(themes.FIRST, 'classic')
        for path in themes.THEMES_DIR.glob('*/theme.json'):
            self.assertEqual(theme_problems(json.loads(path.read_text(encoding='utf-8'))), [], path.parent.name)

    def test_the_colours_the_designer_chose_are_kept(self):
        roles = {'background': 'bg', 'card': 'surface-2', 'foreground': 'fg', 'heading': 'heading', 'muted': 'muted',
                 'border': 'border', 'link': 'link', 'primary': 'primary'}
        for theme_id, theme in SHIPPED.items():
            default = site_surfaces(theme['colors'])['default']
            for name, role in roles.items():
                with self.subTest(theme=theme_id, colour=name):
                    self.assertEqual(default[role], theme['colors'][name].upper())

    def test_every_surface_reads(self):
        for theme_id, theme in SHIPPED.items():
            surfaces = site_surfaces(theme['colors'])
            self.assertEqual(tuple(surfaces), SURFACES)
            for name, roles in surfaces.items():
                for a, b, has, needs in surface_contrasts(roles):
                    with self.subTest(theme=theme_id, surface=name, pair=f'{a}/{b}'):
                        self.assertGreaterEqual(has, needs)

    def test_a_button_on_the_brand_surface_is_seen(self):
        for theme_id, theme in SHIPPED.items():
            brand = site_surfaces(theme['colors'])['brand']
            self.assertGreaterEqual(contrast(brand['primary'], brand['bg']), 4.5, theme_id)


class HostilePaletteTests(unittest.TestCase):
    def test_no_palette_makes_unreadable_text(self):
        greys = ['#000000', '#404040', '#767676', '#808080', '#BFBFBF', '#FFFFFF']
        hues = ['#FF0000', '#FFFF00', '#00FF00', '#0000FF', '#7D2438', '#FFC0CB']
        for primary in greys + hues:
            for ink in ('#000000', '#1F2410', '#444444'):
                for background in ('#FFFFFF', '#FFF3C4', '#D8E6F0'):
                    colors = {'primary': primary, 'ink': ink, 'background': background, 'muted': '#CCCCCC', 'link': background}
                    for name, roles in site_surfaces(colors).items():
                        for a, b, has, needs in surface_contrasts(roles):
                            self.assertGreaterEqual(has, needs, (primary, ink, background, name, a, b))


class ValidatorTests(unittest.TestCase):
    def broken(self, change):
        t = copy.deepcopy(SHIPPED['tech'])
        change(t)
        return theme_problems(t)

    def test_only_colours_lengths_and_listed_words_get_through(self):
        for change, problem in (
                (lambda t: t['colors'].update(primary='red;}body{display:none'), 'colors.primary must be a colour'),
                (lambda t: t['colors'].update(primary='#00a8e8\n'), 'colors.primary must be a colour'),
                (lambda t: t['space'].update(wrap='1px;}*{color:red'), 'space.wrap must be a length'),
                (lambda t: t['space'].update(wrap='calc(100% - 1px)'), 'space.wrap must be a length'),
                (lambda t: t['type'].update(h1='clamp(1rem, url(x), 2rem)'), 'type.h1 must be a length'),
                (lambda t: t['depth'].update(shadow='url(//x)'), 'depth.shadow must be one of'),
                (lambda t: t['motion'].update(personality='wild'), 'motion.personality must be one of'),
                (lambda t: t['motion'].update(smooth_scroll='yes'), 'motion.smooth_scroll must be true or false'),
                (lambda t: t['type'].update(heading_weight=950), 'type.heading_weight must be'),
                (lambda t: t['type'].update(arabic='exo-2'), 'type.arabic must be one of'),  # it has no Arabic letters
                (lambda t: t['type'].update(latin="x';}"), 'type.latin must be one of'),
                (lambda t: t.update(css='x'), "'css' isn't a site theme field"),
                (lambda t: t['shape'].update(blob='1px'), "shape.blob isn't a token"),
                (lambda t: t['type'].pop('h1'), 'type.h1 is required'),
                (lambda t: t['colors'].pop('ink'), 'colors.ink is required'),
                (lambda t: t.pop('motion'), 'motion is required'),
                (lambda t: t.update(id='Tech!'), 'id must be')):
            with self.subTest(problem=problem):
                self.assertTrue(any(p.startswith(problem) for p in self.broken(change)), self.broken(change))
        self.assertEqual(self.broken(lambda t: None), [])
        self.assertEqual(theme_problems(SHIPPED['tech'], package=True), ["a site theme can't be a package yet"])

    def test_a_broken_theme_is_left_out_and_the_site_still_draws(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in (('classic', json.dumps(SHIPPED['classic'])), ('bad', '{"kind": "site_theme"}'), ('worse', '{'),
                               ('moved', json.dumps(SHIPPED['tech']))):
                (Path(tmp) / name).mkdir()
                (Path(tmp) / name / 'theme.json').write_text(text, encoding='utf-8')
            with patch.object(themes, 'THEMES_DIR', Path(tmp)), self.assertLogs(themes.log, 'ERROR') as logs:
                self.assertEqual(list(themes.themes.__wrapped__()), ['classic'])
        self.assertEqual(len(logs.output), 3)
        for gone in ('retired', None, 7):
            self.assertEqual(themes.known(gone), 'classic')


class TypefaceTests(unittest.TestCase):
    def test_the_validators_list_is_the_library(self):
        self.assertEqual(set(SITE_TYPEFACES), set(typefaces.TYPEFACES))
        arabic = SITE_THEME_CHOICES['type']['arabic']
        self.assertEqual(set(arabic), {i for i, t in typefaces.TYPEFACES.items() if 'arabic' in t.scripts})

    def test_every_file_ships_once_with_its_licence(self):
        seen = {}
        for face in typefaces.TYPEFACES.values():
            self.assertTrue((FONT_DIR / f'OFL-{face.stem}.txt').is_file(), face.family)
            for script in face.scripts:
                for _, name in face.files(script):
                    self.assertIn(name, FONT_FILES)
                    data = (FONT_DIR / name).read_bytes()
                    self.assertEqual(data[:4], b'wOF2')
                    self.assertLess(len(data), 60_000, name)
                    self.assertNotIn(data, seen, f'{name} is {seen.get(data)} again')  # one file per face (R14)
                    seen[data] = name

    def test_the_approved_faces(self):
        stacks = {t: re.search(r'--mz-font:([^;]+);', themes.stylesheet(SHIPPED[t])).group(1) for t in SHIPPED}
        self.assertEqual(stacks, {'classic': "'IBM Plex Sans Arabic',system-ui,sans-serif",
                                  'tech': "'Exo 2','Cairo',system-ui,sans-serif", 'sign': "'Alexandria',system-ui,sans-serif"})
        self.assertEqual(re.findall(r'url\(([^)]+)\)', themes.faces(SHIPPED['tech'])),
                         ['/site/assets/fonts/Exo2-var-latin.woff2', '/site/assets/fonts/Cairo-var-arabic.woff2'])

    def test_the_first_views_font_is_preloaded_in_the_pages_language(self):
        def files(theme_id, lang):
            return [u.rsplit('/', 1)[1] for u in themes.preloads(SHIPPED[theme_id], lang)]

        self.assertEqual((files('tech', 'ar'), files('tech', 'en')), (['Cairo-var-arabic.woff2'], ['Exo2-var-latin.woff2']))
        self.assertEqual(files('sign', 'ar'), ['Alexandria-var-arabic.woff2'])
        self.assertEqual(files('classic', 'ar'), ['IBMPlexSansArabic-400-arabic.woff2', 'IBMPlexSansArabic-700-arabic.woff2'])
        html = page_html('tech')
        self.assertIn('<link rel="preload" as="font" type="font/woff2" href="/site/assets/fonts/Cairo-var-arabic.woff2" crossorigin>', html)
        self.assertLess(html.index('rel="preload" as="font"'), html.index('<style>'))


class StylesheetTests(unittest.TestCase):
    def test_every_theme_sets_every_token_the_pages_read(self):
        read, own = set(), set()  # own: what the sections' CSS sets for itself, such as --mz-header-h
        for path in APP_DIR.glob('**/site/sections/**/*'):
            if path.suffix in ('.css', '.html'):
                read |= set(re.findall(r'var\((--mz-[a-z0-9-]+)\)', path.read_text(encoding='utf-8')))
                own |= set(re.findall(r'(--mz-[a-z0-9-]+):', path.read_text(encoding='utf-8')))
        base = stylesheets()['base'][1].decode()
        elsewhere = own | set(re.findall(r'(--mz-[a-z0-9-]+):', base)) | {'--mz-rating', '--mz-focal'}  # set on the element
        self.assertGreater(len(read), 30)
        for theme_id, theme in SHIPPED.items():
            root = re.search(r':root\{(.*?)\}', themes.stylesheet(theme)).group(1)
            self.assertEqual(read - elsewhere - set(re.findall(r'(--mz-[a-z0-9-]+):', root)), set(), theme_id)

    def test_each_theme_is_one_hashed_file_after_the_base(self):
        urls = {t: stylesheet_url(f'theme-{t}') for t in SHIPPED}
        self.assertEqual(len(set(urls.values())), 3)
        for theme_id, url in urls.items():
            version, name = url.removeprefix('/_m/').split('/')
            data, media, exact = lookup(version, name)
            self.assertEqual((data.decode(), media, exact), (themes.stylesheet(SHIPPED[theme_id]), 'text/css; charset=utf-8', True))
            html = page_html(theme_id)
            links = re.findall(r'<link rel="stylesheet" href="([^"]+)"', html)
            self.assertEqual(links[:2], [stylesheet_url('base'), url])
            self.assertIn(f'<body class="mz-site mz-theme-{theme_id}">', html)
        self.assertIn(urls['classic'], page_html('no-such-theme'))

    def test_a_theme_changes_nothing_in_the_page_but_its_name_its_file_its_fonts_and_what_moves(self):
        def rest(theme_id):
            html = page_html(theme_id).replace(stylesheet_url(f'theme-{theme_id}'), 'THEME').replace(f'mz-theme-{theme_id}', 'NAME')
            return re.sub(r'<link rel="preload" as="font"[^>]*>\n|<style>@font-face.*?</style>| data-mz-(motion|runtime)="[^"]*"', '', html)

        self.assertEqual(len({rest(t) for t in SHIPPED}), 1)

    def test_the_theme_says_how_one_page_gives_way_to_the_next(self):
        """The runtime's `nav` reads --mz-page and _nav.css moves by it; a page the browser loads whole
        crosses over only in a theme with motion, and for a visitor who hasn't asked for less."""
        whole = '@media (prefers-reduced-motion:no-preference){@view-transition{navigation:auto}}'
        for personality, page in (('none', 'none'), ('calm', 'fade'), ('lively', 'app')):
            theme = copy.deepcopy(SHIPPED['tech'])
            theme['motion']['personality'] = personality
            css = themes.stylesheet(theme)
            self.assertIn(f'--mz-page:{page};', css)
            self.assertEqual(whole in css, personality != 'none', personality)
        css = (APP_DIR / 'platform/site/sections/_nav.css').read_text(encoding='utf-8')
        self.assertEqual(set(re.findall(r'data-mz-swap=([a-z]+)', css)), {'app'}, 'fade is what every swap starts from')

    def test_a_theme_without_motion_opens_and_closes_at_once(self):
        def durations(theme_id):
            root = re.search(r':root\{(.*?)\}', themes.stylesheet(SHIPPED[theme_id])).group(1)
            return dict(re.findall(r'--mz-(dur-[a-z]+|motion):([^;]+)', root))

        self.assertEqual(durations('sign'), {'dur-fast': '0ms', 'dur-base': '0ms', 'dur-sheet': '0ms', 'motion': '0'})
        self.assertEqual(durations('tech'), {'dur-fast': '180ms', 'dur-base': '250ms', 'dur-sheet': '360ms', 'motion': '1'})
        # A time the overlays' own rules spell out, other than a token's fallback, follows the theme's motion.
        css = (APP_DIR / 'platform/site/sections/_overlay.css').read_text(encoding='utf-8')
        timed = [d for d in re.findall(r'[a-z-]+:[^;{}]+', re.sub(r',\d+ms\)', ')', css)) if re.search(r'\dms', d)]
        self.assertGreater(len(timed), 5)
        for declaration in timed:
            self.assertIn('var(--mz-motion)', declaration)

    def test_colour_keys_have_a_use(self):
        """Every colour a theme may name changes the CSS, so none is a promise nothing keeps."""
        for key in SITE_THEME_COLORS:
            theme = copy.deepcopy(SHIPPED['tech'])
            before = themes.stylesheet(theme)
            theme['colors'][key] = {'on_ink': '#FFEEDD', 'on_ink_muted': '#FFEEDD'}.get(key, '#5A3A10')
            self.assertNotEqual(themes.stylesheet(theme), before, key)


if __name__ == '__main__':
    unittest.main()
