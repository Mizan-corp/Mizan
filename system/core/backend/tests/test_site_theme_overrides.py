"""The owner's own on top of a theme (ADR-021 D8, PLAN M1-12): themes.customised, tokens.reseeded,
assemble.workspace_seeds. No database.

Pins: an owner who chose nothing gets the theme's shared file, byte for byte; a chosen colour is the one
drawn, and every surface still reads whatever the four are, under every theme; a colour that isn't one
never reaches the page; a family brings its own files and preload; the site's motion goes under a
section's own choice, and «قلّل الحركة لكل الزوار» over it; a site follows its workspace's colours only
when it says so, and its own win; the page changes in its styles only; words over a photo read whatever the
photo and the colours are.
"""
import asyncio
import copy
import os
import re
import sys
import unittest
from itertools import product
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import themes
from app.platform.site.assemble import PageRender, render_page, workspace_seeds
from app.platform.site.runtime_files import stylesheet_url
from app.platform.site.sections import registry
from app.platform.site.tokens import PHOTO_COVER, SEEDS, beside_photo, contrast, mix, over_photo, site_surfaces, surface_contrasts

SHIPPED = themes.themes()
TYPES = registry().types
ROLE = {'primary': 'primary', 'background': 'bg', 'accent': 'accent'}


def draw(theme=None, motion=None, workspace=None):
    hero = copy.deepcopy(TYPES['hero'].fixtures[TYPES['hero'].version])
    hero['motion'] = motion or {}
    page = PageRender(lang='ar', languages=('ar', 'en'), path='/x', workspace=workspace)
    return render_page({'schema': 2, 'kind': 'page', 'sections': [hero]}, page, types=TYPES, title={'ar': 'ص'},
                       site={'theme': {'id': 'tech', 'overrides': {}, **(theme or {})}, 'identity': {'name': {'ar': 'م'}}})


def moves(html):
    return re.search(r'data-mz-type="hero"[^>]*?data-mz-motion="([^"]*)"', html)[1]


class NothingChosenTests(unittest.TestCase):
    def test_the_theme_stays_the_file_every_shop_shares(self):
        for theme_id, theme in SHIPPED.items():
            for own in ({}, None, {'workspace_colors': True}, {'primary': None}, {'arabic': theme['type']['arabic']},
                        {'primary': theme['colors']['primary'].lower()}, {'motion': theme['motion']['personality']}):
                self.assertIs(themes.customised(theme_id, own), theme, (theme_id, own))
        self.assertIn(stylesheet_url('theme-tech'), draw())


class ColourTests(unittest.TestCase):
    def test_the_owners_colour_is_the_one_drawn(self):
        for theme_id in SHIPPED:
            for seed, colour in (('primary', '#7D2438'), ('background', '#FFF3C4'), ('accent', '#8A3B00'), ('ink', '#1F2410')):
                with self.subTest(theme=theme_id, seed=seed):
                    surfaces = site_surfaces(themes.customised(theme_id, {seed: colour.lower()})['colors'])
                    self.assertEqual(surfaces['ink']['bg'] if seed == 'ink' else surfaces['default'][ROLE[seed]], colour)

    def test_every_surface_reads_whatever_the_four_are(self):
        some = ('#000000', '#808080', '#FFFFFF', '#FFFF00', '#0000FF', '#7D2438')
        for theme_id, (primary, ink, background, accent) in product(SHIPPED, product(some, some, some, ('#FF0000', '#FFFFFF', '#000000'))):
            own = {'primary': primary, 'ink': ink, 'background': background, 'accent': accent}
            for name, roles in site_surfaces(themes.customised(theme_id, own)['colors']).items():
                for a, b, has, needs in surface_contrasts(roles):
                    self.assertGreaterEqual(has, needs, (theme_id, own, name, a, b))

    def test_one_colour_leaves_the_others_the_themes(self):
        colours = themes.customised('tech', {'primary': '#7D2438'})['colors']
        for kept in ('ink', 'background', 'heading', 'muted', 'border'):
            self.assertEqual(colours[kept], SHIPPED['tech']['colors'][kept])
        self.assertNotIn('link', colours)  # the theme's blue link: worked out again from the new colour
        tech, own = (site_surfaces(t['colors'])['default'] for t in (SHIPPED['tech'], themes.customised('tech', {'accent': '#8A3B00'})))
        self.assertEqual({k for k in tech if tech[k] != own[k]}, {'accent', 'accent-large'})

    def test_only_a_colour_reaches_the_page(self):
        for bad in ('red', '#fff', '#00a8e8\n', '#00a8e8}</style><script>', 7, ['#00a8e8']):
            self.assertIs(themes.customised('tech', dict.fromkeys(SEEDS, bad)), SHIPPED['tech'], bad)
        self.assertIs(themes.customised('tech', {'arabic': 'x";}', 'latin': 7, 'motion': 'wild', 'smooth_scroll': 'yes'}), SHIPPED['tech'])


class PhotoTests(unittest.TestCase):
    """A photo can be anything from black to white, and none of it is known when the colours are chosen."""

    def test_words_over_a_photo_read_whatever_the_photo_is(self):
        extreme = ('#000000', '#FFFFFF', '#FFE600', '#808080', '#7D2438')
        looks = [{}, *(dict.fromkeys(SEEDS, c) for c in extreme),
                 *({'primary': p, 'ink': i, 'background': i, 'accent': a} for p, i, a in product(extreme[:4], repeat=3))]
        for theme_id, own in product(SHIPPED, looks):
            for name, surface in site_surfaces(themes.customised(theme_id, own)['colors']).items():
                if beside_photo(surface['bg']):  # the words are on the plain surface, which already reads
                    self.assertEqual(over_photo(surface), {})
                    continue
                roles = {**surface, **over_photo(surface)}
                for photo in ('#000000', '#808080', '#FFFFFF'):
                    behind = mix(photo, roles['bg'], PHOTO_COVER)
                    for role, needs in (('fg', 4.5), ('heading', 4.5), ('muted', 4.5), ('link', 4.5), ('accent', 4.5), ('accent-large', 3)):
                        self.assertGreaterEqual(contrast(roles[role], behind), needs, (theme_id, own, name, role, photo))
                self.assertGreaterEqual(contrast(roles['primary-fg'], roles['primary']), 4.5, (theme_id, own, name))

    def test_a_mid_grey_gives_way_and_a_dark_theme_keeps_its_colour(self):
        grey = site_surfaces(themes.customised('sign', dict.fromkeys(SEEDS, '#808080'))['colors'])['ink']
        self.assertEqual(over_photo(grey)['heading'], '#FFFFFF')
        self.assertNotIn('bg', over_photo(site_surfaces(SHIPPED['tech']['colors'])['ink']))

    def test_the_cover_is_the_one_the_colours_were_worked_out_for(self):
        for theme in SHIPPED.values():
            self.assertIn(f'--mz-photo-cover:{PHOTO_COVER:.0%}', themes.stylesheet(theme))
        here = Path(themes.__file__).parent / 'sections'
        for block in ('hero', 'page_header'):
            self.assertIn('var(--mz-bg) var(--mz-photo-cover)', (here / block / 'section.css').read_text(encoding='utf-8'))

    def places(self, type_id, variant, own=None, photo=True):
        """surface -> where the photo is: 'over' (the words are over it), 'beside' or None."""
        out = {}
        for surface in ('default', 'paper', 'soft', 'ink', 'brand'):
            s = copy.deepcopy(TYPES[type_id].fixtures[TYPES[type_id].version])
            s['variant'], s['settings']['surface'] = variant, surface
            if not photo:
                s['content']['photo'] = None
            page = PageRender(lang='ar', languages=('ar', 'en'), path='/x')
            html = render_page({'schema': 2, 'kind': 'page', 'sections': [s]}, page, types=TYPES, title={'ar': 'ص'},
                               site={'theme': {'id': 'tech', 'overrides': own or {}}, 'identity': {'name': {'ar': 'م'}}}).split('<main')[1]
            out[surface] = 'over' if 'mz-over-photo' in html else 'beside' if re.search(r'mz-(hero-stage--|ph-)beside', html) else None
        return out

    def test_a_light_surface_puts_the_photo_beside_the_words(self):
        for block in (('hero', 'banner'), ('page-header', 'band-photo')):
            self.assertEqual(self.places(*block), {'default': 'beside', 'paper': 'beside', 'soft': 'beside', 'ink': 'over', 'brand': 'over'}, block)
            self.assertEqual(set(self.places(*block, photo=False).values()), {None}, block)
        self.assertEqual(set(self.places('hero', 'split').values()), {None})

    def test_the_owners_colours_decide_which_surface_is_light(self):
        self.assertEqual(set(self.places('hero', 'banner', dict.fromkeys(SEEDS, '#FFE600')).values()), {'beside'})
        self.assertEqual(set(self.places('hero', 'banner', dict.fromkeys(SEEDS, '#808080')).values()), {'over'})


class WorkspaceTests(unittest.TestCase):
    def seeds(self, theme):
        light = {'primary': '#7D2438', 'dark': '#1F2410', 'background': '#FFF3C4', 'card': '#FFFFFF'}
        with patch('app.platform.site.service.workspace_theme_base', AsyncMock(return_value={'colors': {'light': light}})) as read:
            return asyncio.run(workspace_seeds(None, {'theme': theme})), read.await_count

    def test_only_a_site_that_follows_it_reads_it(self):
        self.assertEqual(self.seeds({'id': 'tech', 'overrides': {}}), ({}, 0))
        self.assertEqual(self.seeds({'id': 'tech'}), ({}, 0))
        self.assertEqual(self.seeds({'id': 'tech', 'overrides': {'workspace_colors': True}}),
                         ({'primary': '#7D2438', 'ink': '#1F2410', 'background': '#FFF3C4'}, 1))

    def test_the_sites_own_colour_wins(self):
        workspace = {'primary': '#7D2438', 'ink': '#1F2410'}
        colours = themes.customised('tech', {'workspace_colors': True, 'primary': '#0000FF'}, workspace)['colors']
        self.assertEqual((colours['primary'], colours['ink']), ('#0000FF', '#1F2410'))
        self.assertIs(themes.customised('tech', {'primary': None}, workspace), SHIPPED['tech'])  # it doesn't follow it


class MotionTests(unittest.TestCase):
    def test_the_sites_motion_goes_under_a_sections_own(self):
        lively, calm = moves(draw()), moves(draw({'overrides': {'motion': 'calm'}}))
        self.assertNotEqual(lively, calm)
        slot, preset = lively.split()[0].split(':')
        self.assertIn(f'{slot}:{preset}', moves(draw({'overrides': {'motion': 'none'}}, motion={slot: preset})).split())
        self.assertTrue(all(x.endswith(':none') for x in moves(draw({'overrides': {'motion': 'none'}})).split()))

    def test_reduced_for_everyone_goes_over_everything(self):
        slot, preset = moves(draw()).split()[0].split(':')
        html = draw({'overrides': {'motion': 'lively', 'smooth_scroll': True}, 'reduce_motion': True}, motion={slot: preset})
        self.assertTrue(all(x.endswith(':none') for x in moves(html).split()))
        self.assertIn('--mz-motion:0', html)
        self.assertFalse(themes.customised('tech', {'smooth_scroll': True}, still=True)['motion']['smooth_scroll'])


class PageTests(unittest.TestCase):
    def test_only_the_styles_change(self):
        own = draw({'overrides': {'primary': '#7D2438', 'arabic': 'alexandria', 'latin': 'cairo'}})
        self.assertNotIn(stylesheet_url('theme-tech'), own)
        head = own.split('</head>')[0]
        self.assertLess(head.index(stylesheet_url('base')), head.index('--mz-primary:#7D2438'))
        self.assertLess(head.index('--mz-primary:#7D2438'), head.index(stylesheet_url('hero')))
        self.assertIn('Alexandria', re.search(r'rel="preload" as="font"[^>]*', head)[0])
        self.assertNotIn('IBMPlexSansArabic', own)
        self.assertEqual(own.split('</head>')[1], draw().split('</head>')[1])
        self.assertIn('mz-theme-tech', own)  # the theme it sits on


if __name__ == '__main__':
    unittest.main()
