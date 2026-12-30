"""The `reviews` block (ADR-021 D2, PLAN M4-03b's first part). No database.

Pins: a card for each customer with the words and whose they are; a customer's words are shown in the language they were
said in, on every page of the site, marked as such, and publishing asks for no translation of them; the ready-made
section's own words can't be published as somebody's; nothing is counted or marked up for search results.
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
from app.platform.site.sections import registry
from app.platform.site.sections.validate import section_problems

TYPES = registry().types


def reviews(*items, **settings):
    t = TYPES['reviews']
    s = copy.deepcopy(t.fixtures[t.version])
    s['content'] = {'title': {'ar': 'قالوا عننا', 'en': 'What customers say'}, 'items': [{'id': f'i_said{n:02d}', **i} for n, i in enumerate(items)]}
    s['settings'].update(settings)
    return s


def said(name, ar=None, en=None, **more):
    return {'quote': {k: f'<p>{v}</p>' for k, v in (('ar', ar), ('en', en)) if v}, 'name': {'ar': name}, **more}


def draw(s, lang='ar'):
    html = render_page({'schema': 2, 'kind': 'page', 'sections': [s]}, PageRender(lang=lang, languages=('ar', 'en'), path='/x'), types=TYPES,
                       home='/', title={'ar': 'ص', 'en': 'P'}, site={'identity': {'name': {'ar': 'متجر'}}})
    return html


def problems(s):
    return [str(p) for p in section_problems(s, TYPES, site_languages=('ar', 'en'), publish=True)]


class ReviewsTests(unittest.TestCase):
    def test_a_card_for_each_customer_with_the_words_first(self):
        html = draw(reviews(said('منى', 'رجع زي الجديد', about={'ar': 'تصليح لابتوب'}), said('كريم', 'وصل بسرعة')))
        cards = re.findall(r'<figure class="mz-rv"[^>]*>(.*?)</figure>', html, re.S)
        self.assertEqual([re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', c)).strip() for c in cards], ['رجع زي الجديد منى تصليح لابتوب', 'وصل بسرعة كريم'])
        self.assertIn('mz-rv-cards--2', html)
        self.assertIn('mz-rv-cards--1', draw(reviews(said('منى', 'تمام'))))

    def test_what_a_customer_said_stays_in_its_language_on_every_page(self):
        s = reviews(said('منى', 'رجع زي الجديد'), said('Tom', en='Fast and honest'))
        self.assertEqual(problems(s), [])
        arabic, english = draw(s), draw(s, 'en')
        for html in (arabic, english):
            self.assertIn('رجع زي الجديد', html)
            self.assertIn('Fast and honest', html)
            self.assertIn('dir="ltr"><blockquote class="mz-rv-quote mz-prose" lang="en"><p>Fast and honest</p>', html)
            self.assertIn('dir="rtl"><blockquote class="mz-rv-quote mz-prose" lang="ar"><p>رجع زي الجديد</p>', html)
            self.assertIn('<bdi lang="en">Tom</bdi>', html)

    def test_a_card_reads_the_way_its_words_do_whichever_box_they_were_typed_in(self):
        """A shop types a customer's Arabic in the English box too, so the English page isn't empty."""
        html = draw(reviews(said('منى', 'اشتريت HP ProBook ورجعت تاني', 'اشتريت HP ProBook ورجعت تاني'), said('Tom', 'Fast', 'Fast')), 'en')
        self.assertEqual(re.findall(r'<figure class="mz-rv" dir="(\w+)"><blockquote class="mz-rv-quote mz-prose" lang="(\w+)">', html), [('rtl', 'ar'), ('ltr', 'en')])

    def test_a_review_needs_its_words_and_its_name(self):
        for wrong, where in (({'quote': {'ar': '<p> </p>'}, 'name': {'ar': 'منى'}}, 'quote'), ({'quote': {'ar': '<p>تمام</p>'}, 'name': {}}, 'name')):
            with self.subTest(where=where):
                self.assertEqual(len([p for p in problems(reviews(wrong)) if where in p and 'is required' in p]), 1)
        # A value that isn't words at all is refused while it is a draft, too.
        for bad in ('text', ['x'], {'ar': 5}):
            self.assertTrue(section_problems(reviews({'quote': bad, 'name': bad}), TYPES), bad)

    def test_the_ready_made_words_are_never_published_as_a_customers(self):
        preset = TYPES['reviews'].presets[0]
        s = {**reviews(), 'content': copy.deepcopy(preset['content'])}
        self.assertTrue([p for p in problems(s) if 'still has our example words' in p])

    def test_nothing_is_counted_or_marked_up_for_search_results(self):
        html = draw(reviews(said('منى', 'تمام'), said('كريم', 'تمام'), said('هدى', 'تمام')))
        self.assertNotIn('AggregateRating', html)
        self.assertNotIn('mz-rating', html)


if __name__ == '__main__':
    unittest.main()
