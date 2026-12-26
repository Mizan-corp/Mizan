"""Photos on a schema-2 page (app/platform/site/assemble.py, PLAN M1-08a). No database.

Pins: a photo the media pipeline knows is drawn with its AVIF widths in a <picture>, its WebP
widths in `srcset`, the `sizes` its variant gives, its `width` and `height` and the photo's focal
point when the use sets none; a photo it does not know is drawn as before; the logo of the
fallback header asks for the width it is drawn at; and `media_files` finds every uploaded file a
document names.
"""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.assemble import PageRender, environment, media_files, render_page
from app.platform.site.sections import registry

FILE = '/uploads/t/abc/site_image/shop-0123456789ab.jpg'
WIDTHS = [{'w': w, 'h': w * 3 // 4, 'type': t, 'url': f'/uploads/t/abc/site_image_width/x-{w}{e}', 'size': 1}
          for w in (2560, 320, 1280) for t, e in (('image/avif', '.avif'), ('image/webp', '.webp'))]
FACTS = {FILE: {'width': 4000, 'height': 3000, 'focal': [0.5, 0.5], 'widths': WIDTHS}}


def page(lang='en', media=None):
    return PageRender(lang=lang, languages=('ar', 'en'), link_base='/site/acme', path='/site/acme/about',
                      media=FACTS if media is None else media)


def media(m, lang='en', facts=None, **kw):
    args = ''.join(f', {k}={v!r}' for k, v in kw.items()).replace('True', 'true')
    source = '{% from "partials/media.html" import media with context %}{{ media(m' + args + ') }}'
    return environment().from_string(source).render(P=page(lang, facts), m=m)


class PhotoTests(unittest.TestCase):
    def test_a_photo_from_the_pipeline_gets_its_widths_size_and_sizes(self):
        html = media({'file': FILE, 'kind': 'image', 'alt': {'en': 'The shop', 'ar': 'المحل'}},
                     sizes='(min-width: 768px) 50vw, 100vw')
        avif = ', '.join(f'/uploads/t/abc/site_image_width/x-{w}.avif {w}w' for w in (320, 1280, 2560))
        webp = avif.replace('.avif', '.webp')
        self.assertEqual(html, (
            f'<picture class="mz-picture"><source type="image/avif" srcset="{avif}" sizes="(min-width: 768px) 50vw, 100vw">'
            f'<img class="mz-media" src="{FILE}" srcset="{webp}" sizes="(min-width: 768px) 50vw, 100vw" width="4000" '
            'height="3000" alt="The shop" loading="lazy" decoding="async"></picture>'))

    def test_the_focal_point_is_the_uses_or_else_the_photos(self):
        facts = {FILE: {**FACTS[FILE], 'focal': [0.2, 0.7]}}
        self.assertIn('style="--mz-focal:20.0% 70.0%"', media({'file': FILE, 'kind': 'image'}, facts=facts))
        own = media({'file': FILE, 'kind': 'image', 'focal': [0.9, 0.1]}, facts=facts)
        self.assertIn('style="--mz-focal:90.0% 10.0%"', own)
        self.assertNotIn('--mz-focal', media({'file': FILE, 'kind': 'image'}), 'the centre is the default')

    def test_the_first_large_photo_is_fetched_first_and_decorative_ones_have_no_alt(self):
        html = media({'file': FILE, 'kind': 'image', 'alt': {'en': 'The shop'}}, eager=True, decorative=True)
        self.assertIn('alt="" fetchpriority="high" decoding="async"', html)
        self.assertNotIn('loading=', html)

    def test_webp_only_widths_need_no_picture(self):
        facts = {FILE: {**FACTS[FILE], 'widths': [w for w in WIDTHS if w['type'] == 'image/webp']}}
        html = media({'file': FILE, 'kind': 'image'}, facts=facts)
        self.assertTrue(html.startswith('<img class="mz-media" src="' + FILE + '" srcset="'), html)
        self.assertNotIn('<picture', html)

    def test_a_photo_the_pipeline_never_saw_is_drawn_as_before(self):
        html = media({'file': '/uploads/old.png', 'kind': 'image', 'focal': [0.4, 0.6]})
        self.assertEqual(html, '<img class="mz-media" src="/uploads/old.png" alt="" loading="lazy" decoding="async" '
                               'style="--mz-focal:40.0% 60.0%">')
        self.assertEqual(media({'file': 'https://evil.example/x.png', 'kind': 'image'}), '')

    def test_a_per_language_file_uses_its_own_facts(self):
        en_file = '/uploads/t/abc/site_image/shop-en.jpg'
        facts = {**FACTS, en_file: {'width': 800, 'height': 400, 'focal': [0.5, 0.5], 'widths': []}}
        m = {'file': FILE, 'kind': 'image', 'by_lang': {'en': {'file': en_file}}}
        self.assertIn(f'src="{en_file}" width="800" height="400"', media(m, 'en', facts))
        self.assertIn('width="4000" height="3000"', media(m, 'ar', facts))


class LogoTests(unittest.TestCase):
    def test_the_logo_asks_for_the_width_it_is_drawn_at(self):
        site = {'schema': 2, 'theme': {'id': 'classic', 'overrides': {}}, 'languages': {'list': ['ar', 'en'], 'default': 'ar'},
                'identity': {'name': {'ar': 'المحل', 'en': 'The shop'}, 'logo': {'file': FILE, 'kind': 'image'}}}
        html = render_page({'schema': 2, 'kind': 'page', 'template': None, 'sections': []}, page('en'),
                           types=registry().types, title={'en': 'About'}, site=site, home='/site/acme')
        logo = re.search(r'<a class="mz-brand"[^>]*>(.*?)</a>', html).group(1)
        self.assertIn('sizes="48px" width="4000" height="3000" alt="The shop" decoding="async">', logo)
        self.assertNotIn('loading=', logo)
        self.assertNotIn('class="mz-media"', logo)


class MediaFilesTests(unittest.TestCase):
    def test_every_uploaded_file_a_document_names(self):
        doc = {'sections': [{'content': {'photo': {'file': '/uploads/a.jpg', 'kind': 'image',
                                                   'by_lang': {'en': {'file': '/uploads/a-en.jpg'}}},
                                         'items': [{'media': {'file': '/uploads/b.png'}}, {'text': 'not /uploads/c'}]}}]}
        site = {'identity': {'logo': {'file': '/uploads/logo.png', 'kind': 'image'}, 'name': {'en': '/uploads/../x'}}}
        self.assertEqual(media_files(doc, site, None), {'/uploads/a.jpg', '/uploads/a-en.jpg', '/uploads/b.png',
                                                        '/uploads/logo.png'})


if __name__ == '__main__':
    unittest.main()
