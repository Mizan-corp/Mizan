"""What moves in a section (ADR-021 D9, PLAN M1-15): the theme's motion, the owner's choice, and the stylesheet that
draws it. How the runtime plays it: system/site-runtime/tests/motion.test.ts."""
import copy
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import themes  # noqa: E402
from app.platform.site.assemble import PageRender, render_page  # noqa: E402
from app.platform.site.gallery import example_data  # noqa: E402
from app.platform.site.sections import registry  # noqa: E402
from app.platform.site.sections.declare import MOTION_SLOTS  # noqa: E402

TYPES = registry().types
CSS = (Path(__file__).resolve().parents[1] / 'app/platform/site/sections/_motion.css').read_text(encoding='utf-8')


def draw(theme, *chosen):
    """A page of (type, variant, motion) sections; returns its HTML."""
    sections = []
    for n, (type_id, variant, motion) in enumerate(chosen):
        s = copy.deepcopy(TYPES[type_id].fixtures[1])
        s.update(id=f's_motion{n:04d}', variant=variant, variant_phone=None, motion=motion)
        sections.append(s)
    return render_page({'schema': 2, 'kind': 'page', 'sections': sections}, PageRender(lang='ar', languages=('ar', 'en'), data=example_data(sections, 'ar')), types=TYPES,
                       title={'ar': 'ص'}, site={'theme': {'id': theme}})


def motions(html):
    return re.findall(r'<section[^>]* data-mz-motion="([^"]*)"', html)


def modules(html):
    return re.search(r'<html[^>]*?(?: data-mz-runtime="([^"]*)")?>', html).group(1) or ''


class SmoothScrollTests(unittest.TestCase):
    """The mouse wheel moves the page smoothly where the theme says so, but not a page with a form (PLAN M1-18)."""

    @staticmethod
    def asks(theme, *types, place='home', caption=None, **site):
        sections = [dict(copy.deepcopy(TYPES[t].fixtures[1]), id=f's_smooth{n:04d}') for n, t in enumerate(types)]
        html = render_page({'schema': 2, 'kind': 'page', 'sections': sections}, PageRender(lang='ar', languages=('ar', 'en'), place=place, data=example_data(sections, 'ar')),
                           types=TYPES, title={'ar': 'ص'}, site={'theme': {'id': theme, **site}}, caption=caption)
        return 'smooth-scroll' in modules(html).split(), html

    def test_only_a_theme_that_asks_for_it_has_it(self):
        self.assertEqual([self.asks(t, 'faq')[0] for t in ('tech', 'classic', 'sign')], [True, False, False])
        self.assertTrue(self.asks('classic', 'faq', overrides={'smooth_scroll': True})[0])
        self.assertFalse(self.asks('tech', 'faq', overrides={'smooth_scroll': False})[0])
        self.assertFalse(self.asks('tech', 'faq', reduce_motion=True)[0], 'less motion for every visitor')

    def test_a_page_with_a_form_is_scrolled_by_the_browser(self):
        self.assertFalse(self.asks('tech', 'faq', 'form')[0])
        self.assertEqual([p for p in ('home', 'page', 'service-list', 'cart', 'checkout', 'booking', 'track', 'account') if self.asks('tech', 'faq', place=p)[0]],
                         ['home', 'page', 'service-list'])

    def test_the_gallery_has_none_and_no_page_fetches_it_ahead(self):
        self.assertFalse(self.asks('tech', 'faq', caption=lambda s: '')[0])
        html = self.asks('tech', 'faq')[1]
        self.assertIn('/nav.js">', html)
        self.assertNotIn('/smooth-scroll.js', html)


class WhatASectionPlaysTests(unittest.TestCase):
    def test_left_to_the_theme_it_plays_the_themes_motion(self):
        cards = ('features', 'icon-cards', {})
        photo = ('image-with-text', 'side-by-side', {})
        self.assertEqual(motions(draw('tech', cards, photo)), [
            'entrance:rise stagger:items hover:lift pointer:spotlight', 'entrance:rise scroll:photo-settle hover:zoom'])
        self.assertEqual(motions(draw('classic', cards, photo)), [
            'entrance:fade stagger:items hover:lift pointer:none', 'entrance:fade scroll:none hover:zoom'])
        self.assertEqual(motions(draw('sign', cards, photo)), [
            'entrance:none stagger:none hover:none pointer:none', 'entrance:none scroll:none hover:none'])

    def test_the_owners_choice_wins_in_any_theme(self):
        chosen = {'entrance': 'scale', 'stagger': 'off', 'hover': 'theme', 'pointer': 'tilt'}
        self.assertEqual(motions(draw('sign', ('features', 'icon-cards', chosen))), ['entrance:scale stagger:none hover:none pointer:tilt'])
        self.assertEqual(motions(draw('tech', ('features', 'icon-cards', {'entrance': 'off'}))),
                         ['entrance:none stagger:items hover:lift pointer:spotlight'])

    def test_a_choice_this_layout_does_not_have_is_the_themes(self):
        # `scale` belongs to the cards; the choice is kept in the document for when they come back.
        self.assertEqual(motions(draw('tech', ('features', 'numbered-list', {'entrance': 'scale'}))), ['entrance:rise stagger:items'])

    def test_the_module_loads_only_where_something_moves(self):
        cards = ('features', 'icon-cards', {})
        self.assertIn('motion', modules(draw('tech', cards)).split())
        self.assertNotIn('motion', modules(draw('sign', cards)).split())
        self.assertIn('motion', modules(draw('sign', ('features', 'icon-cards', {'entrance': 'fade'}))).split())

    def test_every_theme_motion_is_one_the_layout_allows(self):
        for t in TYPES.values():
            for v in t.live_variants:
                for slot, presets in v.motion.slots.items():
                    for personality in ('none', 'calm', 'lively'):
                        got = themes.motion_of(personality, slot, presets)
                        self.assertIn(got, (*presets, 'none'), (t.id, v.id, slot, personality))


class StylesheetTests(unittest.TestCase):
    def test_every_preset_a_layout_offers_is_drawn(self):
        """A preset nothing draws is a choice that does nothing."""
        elsewhere = {'chrome:glass-on-scroll', 'chrome:hide-on-scroll',  # the header's and the app bar's own, on unless `none`
                     'hover:arrow-nudge', 'hover:underline-grow',         # the arrows' and the menu's own, on unless `none`
                     'stagger:items', 'stagger:menu'}                     # the runtime's
        offered = {f'{slot}:{p}' for t in TYPES.values() for v in t.live_variants for slot, ps in v.motion.slots.items() for p in ps}
        for token in sorted(offered - elsewhere):
            slot, preset = token.split(':')
            self.assertTrue(f'"{token}"' in CSS or f'[data-mz-enter={preset}]' in CSS or preset == 'line-reveal' and '.mz-rw' in CSS, token)

    def test_the_presets_named_are_real(self):
        for slot, preset in re.findall(r'data-mz-motion~="([a-z]+):([a-z-]+)"', CSS):
            self.assertIn(preset, MOTION_SLOTS[slot])

    def test_no_section_can_cancel_a_motion_and_less_motion_means_none(self):
        """One layer, all of it inside `prefers-reduced-motion:no-preference` and off paper; what hides is important."""
        body = re.sub(r'/\*.*?\*/', '', CSS, flags=re.S)
        self.assertTrue(body.strip().startswith('@layer mz-motion{\n@media screen and (prefers-reduced-motion:no-preference){'))
        layer, keyframes = body.split('@keyframes', 1)
        self.assertEqual(layer.count('{'), layer.count('}'))
        self.assertNotIn('{opacity', keyframes)
        for rule in re.findall(r'\[data-mz-armed\][^{]*\{([^}]*)\}', body):
            for declaration in rule.split(';'):
                self.assertTrue(declaration.endswith('!important'), declaration)

    def test_a_list_that_comes_in_item_by_item_is_marked(self):
        for t in TYPES.values():
            for v in t.live_variants:
                if v.motion.slots.get('stagger') == ('items',) and t.id != 'contact':
                    html = draw('tech', (t.id, v.id, {}))
                    self.assertIn('data-mz-items', html, (t.id, v.id))
                if 'scroll' in v.motion.slots:
                    self.assertIn('data-mz-photo', draw('tech', (t.id, v.id, {})), (t.id, v.id))


if __name__ == '__main__':
    unittest.main()
