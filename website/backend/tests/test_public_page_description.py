"""Ordinary public pages carry a meta description in their own language.

Pages have no written description field, so the visitor route describes a page with an excerpt
of its own words in the served language: its visible paragraphs, or its headings when it has
none, cut near 160 characters. Before this, every ordinary page went out with no description
at all (meta "descriptions" was always {}). The product page keeps its own description
(render._shop_head replaces this one).
"""
import os
import re
import sys
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'system' / 'core' / 'backend'))

from app.platform.tenancy.context import current_tenant_id  # noqa: E402
from website_api.routers import public_pages as pp  # noqa: E402

TID = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')


def node(i, t, children=None, content=None, settings=None):
    d = {'id': i, 'type': t, 'settings': {'desktop': settings or {}}, 'content': content or {}}
    if children is not None:
        d['children'] = children
    return d


def page_tree(*kids):
    return node('n_root01', 'section', [node('n_cols01', 'columns', [node('n_col001', 'column', list(kids))],
                                             settings={'columns': 1})])


H1 = node('n_head01', 'heading', content={'ar': {'text': 'صيانة <mark>اللابتوب</mark>'},
                                          'en': {'text': 'Laptop <mark>repair</mark>'}}, settings={'level': 1})
TEXT = node('n_text01', 'text', content={
    'ar': {'html': '<p>نصلح اللابتوب في نفس اليوم &amp; بضمان.</p>'},
    'en': {'html': '<p>We fix laptops the same day &amp; with a warranty.</p>'}})


class TheExcerpt(unittest.TestCase):
    def test_the_paragraphs_in_the_served_language_without_markup(self):
        tree = page_tree(H1, TEXT)
        self.assertEqual(pp._page_description(tree, 'ar'), 'نصلح اللابتوب في نفس اليوم & بضمان.')
        self.assertEqual(pp._page_description(tree, 'en'), 'We fix laptops the same day & with a warranty.')

    def test_list_items_and_paragraphs_stay_apart(self):
        items = node('n_list01', 'text', content={'en': {'html': '<ul><li>Free check-up</li><li>3-month warranty</li></ul>'}},
                     settings={'variant': 'check_list'})
        self.assertEqual(pp._page_description(page_tree(TEXT, items), 'en'),
                         'We fix laptops the same day & with a warranty. Free check-up · 3-month warranty')

    def test_never_the_other_language(self):
        arabic_only = page_tree(node('n_text02', 'text', content={'ar': {'html': '<p>بالعربي بس</p>'}}))
        self.assertEqual(pp._page_description(arabic_only, 'en'), '')

    def test_headings_when_the_page_has_no_paragraph(self):
        sub = node('n_head02', 'heading', content={'en': {'text': 'Same-day service'}}, settings={'level': 2})
        self.assertEqual(pp._page_description(page_tree(H1, sub), 'en'), 'Laptop repair · Same-day service')

    def test_hidden_blocks_are_not_read(self):
        hidden = node('n_text03', 'text', content={'en': {'html': '<p>Secret draft line.</p>'}},
                      settings={'visible': False})
        self.assertEqual(pp._page_description(page_tree(hidden, TEXT), 'en'),
                         'We fix laptops the same day & with a warranty.')

    def test_a_long_page_is_cut_at_a_word(self):
        words = ' '.join(['repair'] * 60)
        long = node('n_text04', 'text', content={'en': {'html': f'<p>{words}</p>'}})
        out = pp._page_description(page_tree(long), 'en')
        self.assertLessEqual(len(out), 160)
        self.assertTrue(out.endswith('repair…'), out)

    def test_an_empty_page_has_none(self):
        self.assertEqual(pp._page_description(page_tree(), 'ar'), '')


class TheServedPage(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.token = current_tenant_id.set(TID)

    def tearDown(self):
        current_tenant_id.reset(self.token)

    async def render(self, lang):
        page = types.SimpleNamespace(slug='repair', titles={'ar': 'الصيانة', 'en': 'Repair'},
                                     published_tree=page_tree(H1, TEXT))
        with patch.object(pp, 'get_active_modules', AsyncMock(return_value=[])):
            return await pp._render_public(AsyncMock(), page, {}, TID, 'https://sites.example/site/wirya/repair',
                                           link_base='/site/wirya', lang_override=lang, site_root='/site/wirya')

    async def test_each_language_gets_its_own_description(self):
        for lang, text in (('ar', 'نصلح اللابتوب في نفس اليوم &amp; بضمان.'),
                           ('en', 'We fix laptops the same day &amp; with a warranty.')):
            with self.subTest(lang=lang):
                html = await self.render(lang)
                self.assertEqual(re.findall(r'<meta name="description" content="([^"]*)">', html), [text])
                self.assertIn(f'<meta property="og:description" content="{text}">', html)


if __name__ == '__main__':
    unittest.main()
