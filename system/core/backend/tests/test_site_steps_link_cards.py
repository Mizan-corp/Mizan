"""The `steps` and `link-cards` blocks (ADR-021 D2, PLAN M3-14 and M4-03a). No database.

Pins: a card for each kind of work, numbered from one, whatever the order the steps are in; without names
it is one card; a step's words stay in order for a screen reader; a card leads somewhere only when its
address resolves, and its other links stay links of their own; a row with nowhere to go shows no arrow;
and the small word in the corner reads on every surface.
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
from app.platform.site.gallery import CONTACTS
from app.platform.site.sections import registry
from app.platform.site.tokens import contrast, mix, site_surfaces

TYPES = registry().types


def section(type_id, variant, **content):
    t = TYPES[type_id]
    s = copy.deepcopy(t.fixtures[t.version])
    s['variant'] = variant
    s['content'].update(content)
    return s


def draw(s, lang='ar', contacts=CONTACTS):
    page = PageRender(lang=lang, languages=('ar', 'en'), contacts=contacts, path='/x')
    html = render_page({'schema': 2, 'kind': 'page', 'sections': [s]}, page, types=TYPES, home='/',
                       title={'ar': 'ص', 'en': 'P'}, site={'identity': {'name': {'ar': 'متجر'}}})
    return html.split('<main')[1].split('</main>')[0]


def step(n, group=None, **more):
    return {'id': f'i_step{n}', 'title': {'ar': f'خطوة {n}', 'en': f'Step {n}'}, 'group': group and {'ar': group, 'en': group}, **more}


class StepsTests(unittest.TestCase):
    def cards(self, html):
        return [(re.findall(r'class="mz-st-group">(?:<svg.*?</svg>)?([^<]+)<', card), re.findall(r'mz-st-number" aria-hidden="true">(\d+)<', card), re.findall(r'خطوة \d', card))
                for card in html.split('<div class="mz-st-col">')[1:]]

    def test_a_card_for_each_kind_of_work_numbered_from_one(self):
        html = draw(section('steps', 'numbered-columns', steps=[step(1, 'صيانة'), step(2), step(3, 'طلب'), step(4), step(5, 'صيانة')]))
        self.assertEqual(self.cards(html), [(['صيانة'], ['1', '2', '3'], ['خطوة 1', 'خطوة 2', 'خطوة 5']),
                                            (['طلب'], ['1', '2'], ['خطوة 3', 'خطوة 4'])])

    def test_without_names_it_is_one_card(self):
        html = draw(section('steps', 'numbered-columns', steps=[step(1), step(2)]))
        self.assertEqual(self.cards(html), [([], ['1', '2'], ['خطوة 1', 'خطوة 2'])])
        self.assertIn('mz-st-cols--1', html)
        self.assertRegex(html, r'<h\d class="mz-st-title"')  # under a card's name they are plain words
        self.assertIn('<p class="mz-st-title"', draw(section('steps', 'numbered-columns')))

    def test_every_layout_is_an_ordered_list_with_every_step(self):
        for variant in ('numbered-columns', 'numbered-cards', 'hairline-grid', 'timeline'):
            html = draw(section('steps', variant))
            self.assertIn('<ol class="mz-st-', html, variant)
            self.assertEqual(html.count('mz-st-title'), 7, variant)

    def test_a_date_shows_only_where_there_is_one(self):
        self.assertEqual(draw(section('steps', 'timeline', steps=[step(1, date={'ar': '2019', 'en': '2019'}), step(2)])).count('mz-st-date'), 1)


class LinkCardsTests(unittest.TestCase):
    ASK = {'id': 'i_askit', 'icon': 'Search', 'title': {'ar': 'اسألنا', 'en': 'Ask us'}, 'link': {'to': {'kind': 'whatsapp'}}}

    def test_a_card_leads_somewhere_only_when_its_address_resolves(self):
        for variant in ('intent-grid', 'two-up', 'link-bar', 'icon-rows'):
            there, nowhere = (draw(section('link-cards', variant, items=[self.ASK]), contacts=contacts) for contacts in (CONTACTS, {}))
            self.assertIn('href="https://wa.me/', there, variant)
            self.assertIn('mz-tap', there, variant)
            self.assertIn('اسألنا', nowhere, variant)
            for gone in ('<a ', 'mz-tap', 'mz-lc-go'):
                self.assertNotIn(gone, nowhere, variant)

    def test_a_cards_other_links_are_links_of_their_own(self):
        card = draw(section('link-cards', 'intent-grid')).split('<li ')[4]
        self.assertEqual(len(re.findall('<a ', card)), 3)
        self.assertNotRegex(card, r'<a [^>]*>(?:(?!</a>).)*<a ')

    def test_only_the_cards_with_a_hint_or_a_word_draw_them(self):
        html = draw(section('link-cards', 'intent-grid', items=[self.ASK]))
        self.assertNotIn('mz-lc-badge', html)
        self.assertNotIn('mz-lc-hint', html)

    def test_the_word_in_the_corner_reads_on_every_surface(self):
        for theme_id, theme in themes.themes().items():
            for name, r in site_surfaces(theme['colors']).items():
                for tone in ('link', 'success', 'warning'):
                    words, behind = mix(r['heading'], r[tone], .8), mix(r['surface-2'], r[tone], .12)
                    self.assertGreaterEqual(round(contrast(words, behind), 2), 4.5, (theme_id, name, tone))


if __name__ == '__main__':
    unittest.main()
