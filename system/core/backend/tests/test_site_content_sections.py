"""The content blocks (`image-with-text`, `features`, `cta-band`, and the layouts added to `rich-text` and `faq`;
ADR-021 D2, PLAN M1-23b). No database.

Pins: every type here has the same spacing setting, and one that is not set draws as before; a photo that is
missing leaves the words alone; a point or a photo is a link only when it leads somewhere; a call's panel has
its layout's colour until the owner picks one; its small photos come from the shop first, without those that
have no photo; and the accent for large words reads on every surface.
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

from app.platform.site import gallery, themes
from app.platform.site.assemble import PageRender, render_page
from app.platform.site.gallery import CONTACTS
from app.platform.site.sections import registry
from app.platform.site.tokens import contrast, site_surfaces

TYPES = registry().types
CONTENT = ('rich-text', 'image-with-text', 'features', 'cta-band', 'faq')
ROWS = [{'key': 'a', 'name': 'لابتوب', 'href': '/product/a', 'image': {'src': '/uploads/t/a.webp', 'alt': ''}, 'price': None},
        {'key': 'b', 'name': 'من غير صورة', 'href': '/product/b', 'image': None, 'price': None},
        {'key': 'c', 'name': 'من غير صفحة', 'href': None, 'image': {'src': '/uploads/t/c.webp', 'alt': ''}, 'price': None}]


def section(type_id, variant=None, settings=None, **content):
    t = TYPES[type_id]
    s = copy.deepcopy(t.fixtures[t.version])
    s['variant'] = variant or s['variant']
    s['variant_phone'] = None
    s['settings'].update(settings or {})
    s['content'].update(content)
    return s


def draw(*sections, lang='ar', served=None, rows=()):
    data = {s['id']: {'thumbs': list(rows)} for s in sections if s['type'] == 'cta-band'}
    page = PageRender(lang=lang, languages=('ar', 'en'), served=served, contacts=CONTACTS, path='/x', data=data)
    html = render_page({'schema': 2, 'kind': 'page', 'sections': list(sections)}, page, types=TYPES, home='/',
                       title={'ar': 'ص', 'en': 'P'}, site={'identity': {'name': {'ar': 'متجر'}}})
    return html.split('<main')[1].split('</main>')[0]


class HalfWrittenTests(unittest.TestCase):
    def test_a_section_draws_while_the_owner_is_still_writing_it(self):
        """The editor's preview draws every draft: nothing written yet, and an item just added to each list."""
        from app.platform.site.sections.kinds import List

        for t in TYPES.values():
            started = {name: [{'id': f'i_new{n}', **{k: [{'id': f'i_in{n}x'}] for k, inner in kind.item.items() if isinstance(inner, List)}} for n in ('aa', 'bb')]
                       for name, kind in t.content.items() if isinstance(kind, List)}
            for v in t.live_variants:
                for content in ({}, started):
                    with self.subTest(f'{t.id}/{v.id}', started=bool(content)):
                        s = {'id': 's_half000001', 'type': t.id, 'type_version': t.version, 'variant': v.id, 'variant_phone': None,
                             'settings': {}, 'show_on': ['phone', 'computer'], 'content': content}
                        draw(s)


class ExampleTests(unittest.TestCase):
    def test_a_ready_made_section_names_the_words_that_are_only_an_example(self):
        """A field that tells the owner to write must be named in the preset's `example`, or it would go out unnoticed."""
        import json

        from app.platform.site.sections.validate import _words, example_words

        for t in TYPES.values():
            for preset in t.presets:
                for words in _words(preset.get('content') or {}):
                    if words.startswith('اكتب هنا') or words.startswith('اكتبها'):
                        self.assertIn(words, example_words(t), f'{t.id}/{preset["id"]}')
                for path in preset.get('example') or []:
                    self.assertIn(path.split('.')[0], preset['content'], json.dumps(preset['name']))

    def test_the_list_before_publishing_names_a_section_that_still_has_them(self):
        import copy

        from app.platform.site.sections.validate import section_problems

        section = {'id': 's_example00', 'type': 'rich-text', 'type_version': TYPES['rich-text'].version, 'variant': 'split-heading', 'variant_phone': None,
                   'show_on': ['phone', 'computer'], 'languages': ['ar', 'en'], 'settings': {},
                   'content': copy.deepcopy(next(p for p in TYPES['rich-text'].presets if p['id'] == 'about')['content'])}

        def named(**say):
            now = copy.deepcopy(section)
            now['content']['body'].update(say)
            return [(p.path, p.level) for p in section_problems(now, TYPES, site_languages=('ar', 'en'), publish=True, path='sections.0')
                    if p.message == 'still has our example words']
        self.assertEqual(named(), [('sections.0', 'can_wait')])
        self.assertEqual(named(ar='<p>بنصلّح اللابتوبات في السويس.</p>'), [('sections.0', 'can_wait')], 'the English is still ours')
        self.assertEqual(named(ar='<p>بنصلّح اللابتوبات في السويس.</p>', en='<p>We repair laptops in Suez.</p>'), [])
        self.assertFalse([p for p in section_problems(section, TYPES, site_languages=('ar', 'en'), path='sections.0')], 'a save says nothing')


class SpacingTests(unittest.TestCase):
    def test_every_content_type_has_it_and_the_themes_own_is_the_default(self):
        for type_id in CONTENT:
            self.assertEqual(TYPES[type_id].settings_defaults()['spacing'], 'l', type_id)
            drawn = {room: draw(section(type_id, settings={'spacing': room})) for room in ('s', 'm', 'l')}
            self.assertIn('mz-room-s', drawn['s'])
            self.assertIn('mz-room-m', drawn['m'])
            self.assertNotIn('mz-room', drawn['l'])

    def test_a_type_without_the_setting_ignores_a_stored_one(self):
        self.assertNotIn('mz-room', draw(section('hero', settings={'spacing': 's'})))


class TextTests(unittest.TestCase):
    def test_the_heading_beside_the_text_with_its_links_below(self):
        links = [{'id': 'i_one1', 'link': {'label': {'ar': 'الخدمات'}, 'to': {'kind': 'template', 'template': 'service-list'}, 'style': 'link'}},
                 {'id': 'i_two2', 'link': {'label': {'ar': 'احجز'}, 'to': {'kind': 'template', 'template': 'booking'}, 'style': 'primary'}}]
        html = draw(section('rich-text', 'split-heading', links=links))
        self.assertIn('class="mz-wrap mz-rt mz-rt--split mz-split"', html)
        self.assertRegex(html, r'<a class="mz-link mz-link--link mz-arrow" href="/services">الخدمات<svg')
        self.assertIn('<a class="mz-link mz-link--primary" href="/book">احجز</a>', html)  # a button has no arrow

    def test_the_link_sits_beside_the_title(self):
        html = draw(section('faq'))
        self.assertRegex(html, r'<div class="mz-head mz-head--row"><div class="mz-head-words">.*</div><a class="mz-link mz-link--link mz-arrow mz-head-link"')
        self.assertNotIn('mz-head--row', draw(section('faq', link=None)))
        self.assertNotIn('mz-head--row', draw(section('faq'), served=frozenset()))  # nor when it leads nowhere


class PhotoTests(unittest.TestCase):
    def test_without_a_photo_the_words_stand_alone(self):
        for variant in ('side-by-side', 'panel', 'portrait-quote'):
            with_photo, without = draw(section('image-with-text', variant)), draw(section('image-with-text', variant, photo=None))
            self.assertRegex(with_photo, r'<img [^>]*src="/uploads/gallery/dark\.webp"')
            self.assertNotIn('mz-iwt--alone', with_photo)
            self.assertIn('mz-iwt--alone', without)
            self.assertNotIn('<img', without)
            self.assertNotIn('mz-iwt-photo', without)

    def test_the_owners_choices(self):
        html = draw(section('image-with-text', 'panel', settings={'side': 'start', 'ratio': 'portrait', 'panel': 'ink'}))
        self.assertIn('mz-panel mz-surface-ink mz-iwt mz-iwt--panel mz-iwt--start', html)
        self.assertIn('mz-iwt-photo--portrait', html)

    def test_a_persons_words(self):
        html = draw(section('image-with-text', 'portrait-quote'))
        self.assertRegex(html, r'<blockquote>[^<]+</blockquote><figcaption><strong>اسم الشخص</strong><span>صاحب المحل</span></figcaption>')
        self.assertNotIn('<figcaption', draw(section('image-with-text', 'portrait-quote', quote_name=None, quote_role=None)))


class FeatureTests(unittest.TestCase):
    def test_a_point_is_a_link_only_when_it_leads_somewhere(self):
        for variant in [v.id for v in TYPES['features'].live_variants]:
            self.assertEqual(re.findall(r'<a class="mz-card-link" href="([^"]+)">([^<]+)', draw(section('features', variant))),
                             [('/track', 'المتابعة')], variant)
            nowhere = draw(section('features', variant), served=frozenset())
            self.assertNotIn('mz-card-link', nowhere)
            self.assertRegex(nowhere, r'<h\d class="mz-fx-title">المتابعة</h\d>')

    def test_a_big_word_or_a_row_without_one(self):
        s = section('features', 'big-word-rows')
        self.assertEqual(draw(s).count('class="mz-fx-word"'), 4)
        s['content']['items'][0]['word'] = None
        html = draw(s)
        self.assertEqual((html.count('class="mz-fx-word"'), html.count('class="mz-fx-plain"')), (3, 1))
        self.assertIn('mz-head--display', html)

    def test_numbers_or_none(self):
        numbered = draw(section('features', 'numbered-list'))
        self.assertEqual(re.findall(r'<span class="mz-fx-number" aria-hidden="true">(\d+)</span>', numbered), ['01', '02', '03', '04'])
        self.assertIn('<ol class="mz-fx-list" data-mz-items>', numbered)
        plain = draw(section('features', 'numbered-list', settings={'numbers': False}))
        self.assertIn('<ul class="mz-fx-list" data-mz-items>', plain)
        self.assertNotIn('mz-fx-number', plain)


class CallTests(unittest.TestCase):
    def test_each_layout_has_its_colour_until_the_owner_picks_one(self):
        def tone(variant, **settings):
            return re.search(r'mz-panel mz-surface-(\w+) mz-cta', draw(section('cta-band', variant, settings=settings))).group(1)

        layouts = [v.id for v in TYPES['cta-band'].live_variants]
        self.assertEqual([tone(v) for v in layouts], ['ink', 'soft', 'paper'])
        self.assertEqual([tone(v, panel='brand') for v in layouts], ['brand'] * 3)

    def test_only_buttons_that_lead_somewhere(self):
        html = draw(section('cta-band'), served=frozenset({'shop'}))
        self.assertEqual(re.findall(r'<a class="mz-link mz-link--(\w+)"', html), ['secondary', 'whatsapp'])

    def test_the_small_photos_come_from_the_shop_first(self):
        by_hand = [{'id': 'i_hand1', 'photo': {'kind': 'image', 'file': '/uploads/t/h.webp', 'alt': {'ar': 'شاشة'}},
                    'link': {'to': {'kind': 'template', 'template': 'shop'}}}]
        s = section('cta-band', 'thumbs-band', thumbs=by_hand)
        html = draw(s, rows=ROWS)
        self.assertEqual(re.findall(r'<(a|span) class="mz-cta-thumb', html), ['a', 'span'])  # the one without a photo is left out
        self.assertIn('href="/product/a" aria-label="لابتوب"', html)
        self.assertNotIn('/uploads/t/h.webp', html)
        self.assertIn('href="/shop" aria-label="شاشة"', draw(s))
        self.assertNotIn('mz-cta-thumbs"', draw(section('cta-band', 'thumbs-band')))
        self.assertIn('mz-cta-thumb--book', draw(section('cta-band', 'thumbs-band', thumbs=by_hand, settings={'thumb_shape': 'book'})))


class QuestionTests(unittest.TestCase):
    def test_plain_rows_beside_the_title_one_open_at_a_time(self):
        html = draw(section('faq', 'beside-title'))
        self.assertIn('class="mz-wrap mz-faq mz-faq--rows mz-split"', html)
        names = re.findall(r'<details class="mz-faq-row" name="([^"]+)"', html)
        self.assertEqual((len(names), len(set(names))), (len(section('faq')['content']['items']), 1))
        self.assertNotIn('mz-faq-row" name', draw(section('faq', 'beside-title', settings={'exclusive': False})))


class ThemeAndGalleryTests(unittest.TestCase):
    def test_the_accent_for_large_words_reads_and_stays_near_the_brand(self):
        for theme_id, theme in themes.themes().items():
            for name, roles in site_surfaces(theme['colors']).items():
                self.assertGreaterEqual(contrast(roles['accent-large'], roles['bg']), 3, (theme_id, name))
        self.assertEqual(site_surfaces(themes.themes()['tech']['colors'])['default']['accent-large'], '#0097D1')

    def test_a_block_for_pages_is_shown_on_a_page_even_if_a_group_takes_it_too(self):
        html = gallery.frame(TYPES, only='cta-band--centered-buttons--ready')
        self.assertIn('data-mz-variant="centered-buttons"', html.split('<main')[1].split('</main>')[0])


if __name__ == '__main__':
    unittest.main()
