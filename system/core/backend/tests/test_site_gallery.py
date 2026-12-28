"""The variant gallery (app/platform/site/gallery.py, PLAN M1-06): every type × variant × state of
the registry, drawn from its fixture as a real section page under each theme and language, one
entry alone for screenshot tests, and the reviewer's page that switches theme, language and width
with links only. A state the gallery cannot draw is listed as missing, never skipped. The route is
in website/backend/tests/test_dev_sections.py."""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import gallery
from app.platform.site.sections import SectionType, Variant, registry
from app.platform.site.sections.kinds import SECTION_ID, Text
from app.platform.site.site_document import THEMES


def types():
    return registry().types


class EntryTests(unittest.TestCase):
    def test_every_type_variant_and_state_has_one_entry_drawn_from_its_fixture(self):
        entries = gallery.entries(types())
        expected = {(t.id, v.id, s) for t in types().values() for v in t.live_variants for s in t.states}
        self.assertEqual({(e.type, e.variant, e.state) for e in entries}, expected)
        self.assertEqual(len(entries), len(expected))
        self.assertEqual([e for e in entries if e.section is None], [], 'every declared state has a fixture')
        self.assertEqual(len({e.anchor for e in entries}), len(entries))
        ids = [e.section['id'] for e in entries]
        self.assertEqual(len(set(ids)), len(ids))
        for e in entries:
            t = types()[e.type]
            with self.subTest(entry=e.anchor):
                self.assertTrue(SECTION_ID.match(e.section['id']))
                self.assertEqual((e.section['type'], e.section['type_version'], e.section['variant']),
                                 (e.type, t.version, e.variant))
                self.assertIsNone(e.section['variant_phone'])
                self.assertEqual(e.section['content'], t.fixtures[t.version]['content'])


class FrameTests(unittest.TestCase):
    def test_every_entry_is_drawn_and_labelled_in_each_language_and_theme(self):
        entries = gallery.entries(types())
        for theme in THEMES:
            for lang, direction in (('ar', 'rtl'), ('en', 'ltr')):
                with self.subTest(theme=theme, lang=lang):
                    html = gallery.frame(types(), theme=theme, lang=lang)
                    self.assertIn(f'<html lang="{lang}" dir="{direction}"', html)
                    self.assertIn(f'class="mz-site mz-theme-{theme}"', html)
                    self.assertEqual(html.count('<section '), len(entries))
                    for e in entries:
                        label = html[html.index(f'id="{e.anchor}"'):]
                        self.assertIn(f'<code dir="ltr">{e.type}</code>', label[:400])
                        self.assertIn(f'<code dir="ltr">{e.variant}</code> · <code dir="ltr">{e.state}</code>', label[:400])
                        section = label[label.index('<section '):]
                        self.assertIn(f'data-mz-type="{e.type}" data-mz-variant="{e.variant}"', section[:300])
                    # The gallery's own title is the h1; every section draws as it does mid-page.
                    self.assertEqual(re.findall(r'<h1[^>]*>', html), ['<h1 class="mz-sr">'])
                    self.assertIn('Section gallery' if lang == 'en' else 'معرض الأقسام', html)
                    self.assertEqual(re.findall(r'<script(?![^>]*\ssrc=)[^>]*>', html), [], 'no inline script')
                    self.assertIn('<meta name="robots" content="noindex">', html)

    def test_an_opener_for_every_overlay_preset(self):
        for lang in ('ar', 'en'):
            html = gallery.frame(types(), lang=lang)
            self.assertRegex(html, r'<html [^>]*data-mz-runtime="[^"]*overlay')
            dialogs = [d for d in re.findall(r'<dialog ([^>]*)>', html) if 'id="ov-' in d]
            self.assertEqual([re.search(r'data-mz-overlay="([^"]+)"', d).group(1) for d in dialogs],
                             ['side-drawer', 'bottom-sheet', 'full-screen', 'menu-stagger', 'lightbox'])
            for attrs in dialogs:
                id_ = re.search(r'id="([^"]+)"', attrs).group(1)
                self.assertNotIn(' open', attrs)  # closed until its opener or its address asks for it
                self.assertIn(f'aria-labelledby="{id_}-title"', attrs)
                self.assertIn(f'<h2 class="mz-ov-title" id="{id_}-title">', html)
                self.assertIn(f'href="#{id_}" data-mz-open="{id_}"', html)
            self.assertEqual(html.count('data-mz-close aria-label="' + {'ar': 'إغلاق', 'en': 'Close'}[lang] + '"'), html.count('<dialog '))
            self.assertIn('id="ov-dropdown" data-mz-overlay="dropdown" hidden', html)

    def test_one_entry_alone(self):
        html = gallery.frame(types(), lang='en', only='faq--accordion--ready')
        self.assertEqual(html.count('<section '), 1)
        self.assertIn('id="faq--accordion--ready"', html)
        self.assertIn('data-mz-variant="accordion"', html)
        with self.assertRaises(KeyError):
            gallery.frame(types(), only='faq--nope--ready')


class MissingStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        folder = Path(self.tmp.name) / 'note'
        folder.mkdir()
        (folder / 'plain.html').write_text('<p class="note">{{ c.heading | tx }}</p>', encoding='utf-8')
        t = SectionType(id='note', version=1, name={'ar': 'ملاحظة', 'en': 'Note'}, group='content',
                        content={'heading': Text(80)}, variants=[Variant('plain', renders=('heading',))],
                        states=('ready', 'empty'), headings={'heading': 'h2'})
        t.folder = folder
        t.fixtures = {1: {'id': 's_note000001', 'type': 'note', 'type_version': 1, 'variant': 'plain',
                          'content': {'heading': {'ar': 'عنوان', 'en': 'A heading'}}, 'settings': {}}}
        self.types = {'note': t}

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_state_the_gallery_cannot_draw_is_listed_as_missing(self):
        entries = gallery.entries(self.types)
        self.assertEqual([(e.anchor, e.section is None) for e in entries],
                         [('note--plain--ready', False), ('note--plain--empty', True)])
        frame = gallery.frame(self.types, lang='en')
        self.assertEqual(frame.count('<section '), 1)
        self.assertIn('<p class="note">A heading</p>', frame)
        page = gallery.page(self.types, lang='en')
        self.assertIn('<li class="missing"><strong>Note</strong> <code dir="ltr">note</code> · <code dir="ltr">plain'
                      '</code> · <code dir="ltr">empty</code> (no fixture for this state)</li>', page)


class PageTests(unittest.TestCase):
    def test_links_switch_theme_language_and_width_and_keep_the_other_two(self):
        html = gallery.page(types(), theme='classic', lang='ar', width='390')
        self.assertNotIn('<script', html)
        links = re.findall(r'<a href="(/_dev/sections\?[^"]+)"( aria-current="true")?>([^<]+)</a>', html)
        current = {}
        for href, is_current, text in links:
            query = {k: v[0] for k, v in parse_qs(urlsplit(href.replace('&amp;', '&')).query).items()}
            changed = {k: v for k, v in query.items() if v != {'theme': 'classic', 'lang': 'ar', 'width': '390'}[k]}
            self.assertLessEqual(len(changed), 1, href)
            self.assertEqual(sorted(query), ['lang', 'theme', 'width'])
            if is_current:
                current[text] = href
        self.assertEqual({text for _, _, text in links}, {*THEMES, *gallery.LANGUAGES, *gallery.WIDTHS})
        self.assertEqual(sorted(current), ['390', 'ar', 'classic'])
        self.assertIn('<iframe name="mz-gallery" title="معرض الأقسام" src="/_dev/sections/frame?theme=classic&amp;lang=ar" '
                      'style="inline-size:390px" lang="ar" dir="rtl">', html)
        self.assertIn('style="inline-size:100%"', gallery.page(types(), width='full'))
        for e in gallery.entries(types()):
            self.assertIn(f'href="/_dev/sections/frame?theme=classic&amp;lang=ar#{e.anchor}" target="mz-gallery"', html)


if __name__ == '__main__':
    unittest.main()
