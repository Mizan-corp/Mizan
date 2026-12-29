"""The page assembler for schema-2 documents (ADR-021 D2, D3, D11, D17; PLAN M1-04): every type's
variants drawn in Arabic and English, the page skeleton (skip link, <main>, one h1), what a variant
draws, languages, devices, links, escaping, the shared partials and data through providers. No
database; the public route is in website/backend/tests/test_public_schema2_pages.py."""
import asyncio
import copy
import os
import re
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.assemble import (
    PageRender,
    environment,
    has_data_bindings,
    render_page,
    resolve_data,
)
from app.platform.site.gallery import example_data
from app.platform.site.runtime_files import module_url, stylesheet_url, stylesheets
from app.platform.site.sections import SectionType, Variant, registry
from app.platform.site.sections.kinds import List, RichText, Text

PAGE_ID = '0b6f3c1e-8a3d-4f7e-9a51-2c1d4e5f6a7b'
SITE = {'schema': 2, 'theme': {'id': 'classic', 'overrides': {}},
        'identity': {'name': {'ar': 'متجر تجريبي', 'en': 'Example shop'}},
        'languages': {'list': ['ar', 'en'], 'default': 'ar'}}
TITLE = {'ar': 'عن المتجر', 'en': 'About us'}


def fixture(type_id, **changes):
    t = registry().types[type_id]
    out = copy.deepcopy(t.fixtures[t.version])
    out.update(changes)
    return out


def doc(*sections, kind='page', template=None):
    return {'schema': 2, 'kind': kind, 'template': template, 'sections': list(sections)}


def page(lang='ar', **kw):
    kw.setdefault('languages', ('ar', 'en'))
    kw.setdefault('link_base', '/site/acme')
    kw.setdefault('path', '/site/acme/about')
    kw.setdefault('contacts', {'whatsapp': 'https://wa.me/201000000000'})
    return PageRender(lang=lang, **kw)


def draw(d, lang='ar', types=None, **kw):
    p = kw.pop('page', None) or page(lang)
    return render_page(d, p, types=types or registry().types, title=TITLE, site=SITE, home='/site/acme', **kw)


class Outline(HTMLParser):
    """Headings, the first focusable element and ids, read the way a browser would."""
    def __init__(self):
        super().__init__()
        self.tags, self.ids, self.first_focusable = [], [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        if a.get('id'):
            self.ids.append(a['id'])
        if self.first_focusable is None and (tag == 'a' and 'href' in a or tag in ('button', 'input', 'summary')):
            self.first_focusable = (tag, a)


def outline(html):
    o = Outline()
    o.feed(html)
    return o


def main_of(html):
    return html[html.index('<main'):]


def body_text(html):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html[html.index('<body'):]))


class FakeTypes:
    """Section types with templates written to a temporary folder."""
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def add(self, t: SectionType, templates: dict[str, str]):
        folder = self.root / t.id
        folder.mkdir()
        for name, source in templates.items():
            (folder / f'{name}.html').write_text(source, encoding='utf-8')
        t.folder = folder
        return t


class EveryVariantTests(unittest.TestCase):
    def test_every_type_draws_every_variant_in_both_languages(self):
        for t in registry().types.values():
            for v in t.live_variants:
                for lang in ('ar', 'en'):
                    with self.subTest(type=t.id, variant=v.id, lang=lang):
                        s = fixture(t.id, variant=v.id, variant_phone=None)
                        html = draw(doc(s), lang, page=page(lang, data=example_data([s], lang)))
                        sid = t.fixtures[t.version]['id']
                        self.assertIn(f'id="{sid}"', html)
                        self.assertIn(f'data-mz-variant="{v.id}"', html)
                        o = outline(html)
                        self.assertEqual(len([x for x in o.tags if x[0] == 'h1']), 1)
                        self.assertEqual(len(o.ids), len(set(o.ids)), 'ids are unique')

    def test_every_template_only_draws_its_variants_fields(self):
        """A variant receives only the fields it renders: open-list draws no eyebrow and no button."""
        html = draw(doc(fixture('faq', variant='open-list')), 'en')
        self.assertNotIn('Before you order', html)
        self.assertNotIn('Ask on WhatsApp', html)
        self.assertIn('Do you check the device first?', html)
        html = draw(doc(fixture('faq')), 'en')
        self.assertIn('Before you order', html)
        self.assertIn('Ask on WhatsApp', html)


class SkeletonTests(unittest.TestCase):
    def setUp(self):
        self.html = draw(doc(fixture('faq'), fixture('rich-text', variant_phone=None)), 'ar')
        self.o = outline(self.html)

    def test_document_language_direction_and_title(self):
        self.assertTrue(self.html.startswith('<!doctype html>\n<html lang="ar" dir="rtl"'))
        self.assertIn('<title>عن المتجر · متجر تجريبي</title>', self.html)
        en = draw(doc(fixture('faq')), 'en')
        self.assertTrue(en.startswith('<!doctype html>\n<html lang="en" dir="ltr"'))
        self.assertIn('<meta name="description" content="If your question isn', en)

    def test_the_skip_link_is_the_first_thing_a_tab_reaches(self):
        tag, attrs = self.o.first_focusable
        self.assertEqual((tag, attrs.get('href'), attrs.get('class')), ('a', '#mz-main', 'mz-skip'))
        self.assertIn('>انتقل إلى المحتوى</a>', self.html)
        self.assertIn('<main id="mz-main" tabindex="-1">', self.html)
        self.assertEqual(self.html.count('<main'), 1)

    def test_one_h1_the_first_sections_title(self):
        headings = [(t, a.get('class')) for t, a in self.o.tags if re.fullmatch(r'h[1-6]', t)]
        self.assertEqual(headings[0], ('h1', 'mz-title'))
        self.assertEqual(len([h for h in headings if h[0] == 'h1']), 1)
        # The h1 section's item titles move up one level with it; the next section keeps h2 and h3.
        self.assertIn('<h2 class="mz-faq-qtext">', self.html)
        self.assertIn('<h2 class="mz-title" id="s_richtextfix01-title">', self.html)

    def test_without_a_title_first_the_page_title_is_the_h1(self):
        untitled = fixture('rich-text', variant_phone=None)
        untitled['content'].pop('title')
        html = draw(doc(untitled, fixture('faq')), 'en')
        self.assertIn('<h1 class="mz-sr">About us</h1>', html)
        self.assertEqual(html.count('<h1'), 1)
        self.assertIn('<h2 class="mz-title" id="s_faqfixture01-title">Common questions</h2>', html)

    def test_sections_are_labelled_regions_with_their_motion(self):
        self.assertIn('aria-labelledby="s_faqfixture01-title"', self.html)
        self.assertIn('data-mz-motion="entrance:rise stagger:items"', self.html)
        self.assertIn('class="mz-s mz-s--faq mz-v--accordion mz-surface-soft"', self.html)

    def test_the_header_without_a_header_group(self):
        self.assertIn('<a class="mz-brand" href="/site/acme">متجر تجريبي</a>', self.html)
        self.assertIn('<a href="/site/acme/about?lang=en" hreflang="en" lang="en" dir="ltr">English</a>', self.html)
        en = draw(doc(fixture('faq')), 'en')
        self.assertIn('<a href="/site/acme/about" hreflang="ar" lang="ar" dir="rtl">العربية</a>', en)

    def test_search_engines(self):
        self.assertIn('<meta name="robots" content="noindex">', self.html, '«يظهر في جوجل» is off by default')
        html = draw(doc(fixture('faq')), indexable=True)
        self.assertIn('<meta name="robots" content="index, follow, max-image-preview:large">', html)
        self.assertNotIn('noindex', html)

    def test_canonical_and_languages(self):
        html = draw(doc(fixture('faq')), 'en', canonical='https://acme.example/site/acme/about')
        self.assertIn('<link rel="canonical" href="https://acme.example/site/acme/about?lang=en">', html)
        self.assertIn('<link rel="alternate" hreflang="ar" href="https://acme.example/site/acme/about">', html)
        self.assertIn('<link rel="alternate" hreflang="en" href="https://acme.example/site/acme/about?lang=en">', html)
        self.assertIn('<link rel="alternate" hreflang="x-default" href="https://acme.example/site/acme/about">', html)
        self.assertIn('<meta property="og:title" content="About us · Example shop">', html)

    def test_styles_are_the_base_and_the_types_on_the_page_as_files(self):
        """Hashed files on the site's host (PLAN M1-13): the base, the site's theme (M1-10), then one per
        section type in the order the page uses them. Inline, only the font faces."""
        links = re.findall(r'<link rel="stylesheet" href="([^"]+)">', self.html)
        self.assertEqual(links, [stylesheet_url('base'), stylesheet_url('theme-classic'), stylesheet_url('faq'),
                                 stylesheet_url('rich_text')])
        for url in links:
            self.assertRegex(url, r'^/_m/[0-9a-f]{16}/(base|theme-classic|faq|rich_text)\.css$')
        sheets = {name: data.decode() for name, (_, data) in stylesheets().items()}
        self.assertIn('.mz-skip{', sheets['base'])
        self.assertIn('.mz-faq-items{', sheets['faq'])
        self.assertIn('.mz-rt-card{', sheets['rich_text'])
        inline = re.findall(r'<style>(.*?)</style>', self.html, re.S)
        self.assertEqual(len(inline), 1)
        self.assertIn("@font-face{font-family:'IBM Plex Sans Arabic'", inline[0])
        self.assertEqual(re.sub(r'@font-face\{[^}]*\}', '', inline[0]), '', 'nothing but font faces inline')

    def test_the_runtime_is_a_module_file_and_no_script_is_inline(self):
        """Every <script> is a runtime file from the site's own host (ADR-021 D10); core loads the
        modules the variants name, and `nav` on every page a visitor opens."""
        self.assertIn('data-mz-runtime="core motion nav"', self.html)
        self.assertEqual(re.findall(r'<script[^>]*>', self.html),
                         [f'<script type="module" src="{module_url("core")}">'])
        self.assertRegex(module_url('core'), r'^/_m/[0-9a-f]{16}/core\.js$')
        self.assertEqual(re.findall(r'<script[^>]*>([^<]+)</script>', self.html), [])

    def test_the_exclusive_accordion_needs_no_script(self):
        self.assertEqual(self.html.count('name="s_faqfixture01-q"'), 3)
        loose = fixture('faq')
        loose['settings']['exclusive'] = False
        self.assertNotIn(' name="s_faqfixture01-q"', draw(doc(loose)))


class LanguageTests(unittest.TestCase):
    def test_missing_english_shows_the_arabic_marked(self):
        s = fixture('faq')
        s['content']['items'][0]['q'].pop('en')
        s['content']['items'][0]['a'].pop('en')
        html = draw(doc(s), 'en')
        self.assertIn('<span lang="ar" dir="rtl">بتفحصوا الجهاز الأول؟</span>', html)
        self.assertIn('<div lang="ar" dir="rtl"><p>أيوه، وبنقولك السعر قبل أي تصليح.</p></div>', html)

    def test_english_only_copy_is_not_shown_on_the_arabic_page(self):
        s = fixture('faq')
        s['content']['eyebrow'].pop('ar')
        html = main_of(draw(doc(s), 'ar'))
        self.assertNotIn('Before you order', html)
        self.assertNotIn('mz-eyebrow', html)

    def test_a_section_in_one_language(self):
        s = fixture('faq', languages=['ar'])
        self.assertIn('s_faqfixture01', draw(doc(s), 'ar'))
        self.assertNotIn('s_faqfixture01', draw(doc(s), 'en'))

    def test_internal_links_keep_the_language(self):
        html = draw(doc(fixture('rich-text', variant_phone=None), fixture('faq')), 'en')
        self.assertIn('href="/site/acme/book?lang=en"', html)
        self.assertIn('<a href="/site/acme/warranty?lang=en" rel="noopener">', html, 'a link inside the text, under the site')
        self.assertIn('href="/site/acme/book"', draw(doc(fixture('rich-text', variant_phone=None)), 'ar'))


class DeviceTests(unittest.TestCase):
    def test_show_on(self):
        self.assertIn('mz-only-phone', draw(doc(fixture('faq', show_on=['phone']))))
        self.assertIn('mz-only-computer', draw(doc(fixture('faq', show_on=['computer']))))
        self.assertNotIn('mz-only-', main_of(draw(doc(fixture('faq')))))

    def test_a_header_without_a_name_draws_no_empty_link(self):
        site = copy.deepcopy(SITE)
        site['identity'] = {}
        html = render_page(doc(fixture('faq')), page('ar'), types=registry().types, title=TITLE, site=site,
                           home='/site/acme')
        self.assertNotIn('class="mz-brand"', html)
        self.assertIn('<title>عن المتجر</title>', html)

    def test_a_phone_variant_is_drawn_beside_the_computer_one(self):
        html = draw(doc(fixture('rich-text')), 'en')  # prose, clamp-on-phone below 768 px
        self.assertIn('<div class="mz-v-computer"><div class="mz-wrap mz-rt mz-rt--narrow">', html)
        self.assertIn('<div class="mz-v-phone"><div class="mz-wrap mz-rt mz-rt--clamp">', html)
        self.assertIn('id="s_richtextfix01-p-more"', html)
        o = outline(html)
        self.assertEqual(len(o.ids), len(set(o.ids)))
        # One h1 per device: the computer copy and the phone copy each carry the title.
        self.assertIn('<div class="mz-v-computer"><div class="mz-wrap mz-rt mz-rt--narrow">\n<div class="mz-head">'
                      '<p class="mz-eyebrow">Warranty</p><h1 class="mz-title" id="s_richtextfix01-title">', html)
        self.assertIn('<h1 class="mz-title" id="s_richtextfix01-p-title">Warranty policy</h1>', html)
        self.assertIn(stylesheet_url('base'), html)
        self.assertIn('@media (max-width:767.98px){.mz-only-computer,.mz-v-computer{display:none!important}}',
                      stylesheets()['base'][1].decode())


class LinkTests(unittest.TestCase):
    def link(self, to, lang='ar', label=None, **page_kw):
        p = page(lang, **page_kw)
        return p.link({'label': label or {'ar': 'رابط', 'en': 'Link'}, 'to': to})

    def test_targets(self):
        pages = {PAGE_ID: 'about'}
        self.assertEqual(self.link({'kind': 'page', 'page': PAGE_ID}, pages=pages)['href'], '/site/acme/about')
        self.assertEqual(self.link({'kind': 'page', 'page': PAGE_ID}, pages={PAGE_ID: ''})['href'], '/site/acme')
        self.assertIsNone(self.link({'kind': 'page', 'page': PAGE_ID}), 'an unpublished page is not linked')
        self.assertEqual(self.link({'kind': 'template', 'template': 'cart'}, 'en')['href'], '/site/acme/cart?lang=en')
        self.assertEqual(self.link({'kind': 'template', 'template': 'cart'}, served=frozenset({'cart'}))['href'],
                         '/site/acme/cart')
        self.assertIsNone(self.link({'kind': 'template', 'template': 'cart'}, served=frozenset({'about'})),
                          'a route that does not answer yet is not linked')
        self.assertEqual(self.link({'kind': 'anchor', 'section': 's_faqfixture01'})['href'], '#s_faqfixture01')
        wa = self.link({'kind': 'whatsapp', 'text': {'ar': 'عندي سؤال', 'en': 'A question'}}, 'en')
        self.assertEqual((wa['href'], wa['external']), ('https://wa.me/201000000000?text=A%20question', True))
        self.assertIsNone(self.link({'kind': 'whatsapp'}, contacts={}), 'no number, no link')
        self.assertEqual(self.link({'kind': 'phone', 'number': '+20 100 000 0000'})['href'], 'tel:+201000000000')
        self.assertEqual(self.link({'kind': 'email', 'address': 'shop@example.com'})['href'], 'mailto:shop@example.com')
        self.assertIsNone(self.link({'kind': 'outside', 'url': 'https://evil.example/'}))
        self.assertTrue(self.link({'kind': 'outside', 'url': 'https://www.facebook.com/allwirya'})['external'])
        found = self.link({'kind': 'record', 'source': 'inventory.products', 'id': 'p1'},
                          record_href=lambda source, rid: f'/site/acme/product/{rid}')
        self.assertEqual(found['href'], '/site/acme/product/p1')
        self.assertIsNone(self.link({'kind': 'page', 'page': PAGE_ID}, pages=pages, label={'en': 'Only English'}),
                          'a link with no label in this language is not drawn')

    def test_an_unresolved_button_is_not_drawn(self):
        s = fixture('faq')
        html = draw(doc(s), 'en', page=page('en', contacts={}))
        self.assertNotIn('Ask on WhatsApp', html)


class EscapingTests(unittest.TestCase):
    """Copy is data, never markup or template code, wherever it is drawn."""
    CORPUS = ['<script>alert(1)</script>', '"><img src=x onerror=alert(1)>', "'; alert(1); '",
              '{{ 7*7 }}', '{% raw %}x', '</style><script>x</script>', 'javascript:alert(1)']

    def test_text_fields(self):
        for bad in self.CORPUS:
            s = fixture('faq')
            s['content']['title']['ar'] = bad
            s['content']['items'][0]['q']['ar'] = bad
            s['content']['cta']['label']['ar'] = bad
            html = draw(doc(s))
            main = html[html.index('<main'):]
            self.assertNotIn('<script>', main)
            self.assertNotIn('<img src=x', main)
            self.assertNotIn('49', main.replace('s_faqfixture01', ''))

    def test_rich_text_stored_unclean_is_cleaned_again(self):
        s = fixture('faq')
        s['content']['items'][0]['a']['ar'] = ('<p onclick="x()">نص<script>alert(1)</script>'
                                               '<a href="javascript:alert(1)">رابط</a><img src=x></p>')
        main = draw(doc(s))
        main = main[main.index('<main'):]
        self.assertIn('<p>نص<a rel="noopener">رابط</a></p>', main, 'javascript: is not a link')
        self.assertNotIn('onclick', main)
        self.assertNotIn('<img', main)

    def test_names_and_titles(self):
        site = copy.deepcopy(SITE)
        site['identity']['name']['ar'] = '<script>x</script>'
        p = page('ar')
        html = render_page(doc(fixture('faq')), p, types=registry().types, title={'ar': '</title><script>x</script>'},
                           site=site, home='/site/acme')
        self.assertNotIn('<script>', html)
        self.assertIn('<title>&lt;/title&gt;&lt;script&gt;x&lt;/script&gt; · &lt;script&gt;x&lt;/script&gt;</title>', html)


class TypeHandlingTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeTypes()

    def tearDown(self):
        self.fake.tmp.cleanup()

    def test_unknown_types_are_skipped_and_old_versions_upgraded_in_memory(self):
        def up(section):
            section['content']['heading'] = section['content'].pop('title')
            return section

        t = self.fake.add(SectionType(
            id='note', version=2, name={'ar': 'ن', 'en': 'N'}, group='content',
            content={'heading': Text(80, optional=True)}, variants=[Variant('plain', renders=('heading',))],
            headings={'heading': 'h2'}, migrations={1: up}),
            {'plain': '<p class="note">{{ c.heading | tx }}</p>'})
        old = {'id': 's_note000001', 'type': 'note', 'type_version': 1, 'variant': 'plain',
               'content': {'title': {'ar': 'قديم', 'en': 'Old'}}}
        stored = copy.deepcopy(old)
        html = draw(doc(old, {'id': 's_gone000001', 'type': 'gone', 'type_version': 1, 'variant': 'x'}), 'en',
                    types={'note': t})
        self.assertIn('<p class="note">Old</p>', html)
        self.assertNotIn('s_gone000001', html)
        self.assertEqual(old, stored, 'the stored section is never changed')

    def test_a_templates_core_section_holds_the_h1(self):
        types = {**registry().types, 'cart': self.fake.add(SectionType(
            id='cart', version=1, name={'ar': 'س', 'en': 'C'}, group='commerce',
            content={'title': Text(80, optional=True)}, variants=[Variant('lines', renders=('title',))],
            headings={'title': 'h2'}, allowed_in=('template:cart',)),
            {'lines': '<{{ h.title }} id="{{ ids.title }}">{{ c.title | tx }}</{{ h.title }}>'})}
        cart = {'id': 's_cartcore01', 'type': 'cart', 'type_version': 1, 'variant': 'lines',
                'content': {'title': {'ar': 'سلتك', 'en': 'Your cart'}}}
        html = draw(doc(fixture('faq'), cart, kind='template', template='cart'), 'en', types=types)
        self.assertIn('<h1 id="s_cartcore01-title">Your cart</h1>', html)
        self.assertIn('<h2 class="mz-title" id="s_faqfixture01-title">', html)

    def test_list_capacity_and_groups(self):
        t = self.fake.add(SectionType(
            id='strip', version=1, name={'ar': 'ش', 'en': 'S'}, group='chrome',
            content={'items': List({'text': Text(40)}, max=10)},
            variants=[Variant('row', renders=('items',), items_max=2)], allowed_in=('group:header',)),
            {'row': '<ul class="strip">{% for it in c["items"] %}<li>{{ it.text | tx }}</li>{% endfor %}</ul>'})
        bar = {'id': 's_strip00001', 'type': 'strip', 'type_version': 1, 'variant': 'row',
               'content': {'items': [{'id': f'i_it0{n}', 'text': {'ar': f'بند {n}', 'en': f'Item {n}'}} for n in range(4)]}}
        types = {**registry().types, 'strip': t}
        html = draw(doc(fixture('faq')), 'en', types=types,
                    groups={'header': {'schema': 2, 'kind': 'group', 'template': 'header', 'sections': [bar]}})
        self.assertIn('<header class="mz-g mz-g--header"><section id="s_strip00001"', html)
        self.assertIn('<li>Item 1</li></ul>', html)
        self.assertNotIn('Item 2', html)
        self.assertNotIn('class="mz-brand"', html, 'the header group replaces the fallback header')


class PartialTests(unittest.TestCase):
    def render(self, source, lang='ar'):
        return environment().from_string(source).render(P=page(lang))

    def test_price(self):
        html = self.render('{% from "partials/price.html" import price with context %}{{ price("43200", "EGP", "45000") }}')
        self.assertIn('<bdi class="mz-price-now">43,200 ج.م</bdi>', html)
        self.assertIn('<s class="mz-price-was"><span class="mz-sr">بدلًا من </span><bdi>45,000 ج.م</bdi></s>', html)
        self.assertEqual(self.render('{% from "partials/price.html" import price with context %}{{ price("x", "EGP") }}'), '')

    def test_rating_and_status_rail(self):
        html = self.render('{% from "partials/rating.html" import rating with context %}{{ rating(4.5, 12) }}', 'en')
        self.assertIn('style="--mz-rating:4.5"', html)
        self.assertIn('Rated 4.5 out of 5', html)
        rail = self.render('{% from "partials/status_rail.html" import status_rail with context %}'
                           '{{ status_rail([{"label": {"ar": "استلمنا", "en": "Received"}}, {"label": {"ar": "بنصلّح", "en": "Repairing"}},'
                           ' {"label": {"ar": "جاهز", "en": "Ready"}}], 1) }}', 'en')
        self.assertIn('mz-rail-step--done', rail)
        self.assertIn('<li class="mz-rail-step mz-rail-step--current" aria-current="step">', rail)
        self.assertIn('mz-rail-step--todo', rail)

    def test_media_and_product_card(self):
        card = self.render(
            '{% from "partials/product_card.html" import product_card with context %}'
            '{{ product_card({"name": "Logitech M90", "href": "/site/acme/product/m90", "badge": "جديد",'
            ' "media": {"file": "/uploads/t/m90.webp", "kind": "image", "focal": [0.4, 0.6]},'
            ' "price": {"amount": "295", "currency": "EGP"}, "rating": 4, "reviews": 3}) }}')
        self.assertIn('<a class="mz-card-link" href="/site/acme/product/m90">Logitech M90</a>', card)
        self.assertIn('src="/uploads/t/m90.webp" alt="" loading="lazy" decoding="async" style="--mz-focal:40.0% 60.0%"', card)
        self.assertIn('295 ج.م', card)
        self.assertIn('<span class="mz-badge">جديد</span>', card)
        rx = self.render('{% from "partials/product_card.html" import product_card with context %}'
                         '{{ product_card({"name": "أوجمنتين", "href": "/product/a", "price": {"amount": "120", "currency": "EGP"}, "offer": "rx"}) }}')
        self.assertIn('بيتصرف بروشتة من الصيدلية', rx)
        self.assertIn('120 ج.م', rx)
        self.assertNotIn('<form', rx)
        bad = self.render('{% from "partials/media.html" import media with context %}'
                          '{{ media({"file": "https://evil.example/x.png", "kind": "image"}) }}')
        self.assertEqual(bad.strip(), '', 'only files uploaded to the site')
        by_lang = self.render('{% from "partials/media.html" import media with context %}'
                              '{{ media({"file": "/uploads/a.png", "kind": "image", "alt": {"ar": "صورة", "en": "Photo"},'
                              ' "by_lang": {"en": {"file": "/uploads/a-en.png"}}}, eager=true) }}', 'en')
        self.assertIn('src="/uploads/a-en.png" alt="Photo" fetchpriority="high"', by_lang)


class FakeRuntime:
    def __init__(self, rows, unavailable=()):
        self.rows, self.unavailable = rows, unavailable

    def declaration(self, context, module, source):
        from app.framework.storefront_runtime import SourceUnavailable
        if (module, source) in self.unavailable:
            raise SourceUnavailable('off')
        return {'max_items': 24}

    async def items(self, context, module, source, limit, keys=None):
        from types import SimpleNamespace
        rows = self.rows if keys is None else [r for r in self.rows if r['key'] in keys]
        return tuple(SimpleNamespace(key=r['key'], values={'name': r['name']}) for r in rows[:limit])

    async def item_links(self, context, module, source, items):
        return {i.key: f'/product/{i.key}' for i in items}


class DataTests(unittest.TestCase):
    def test_query_pick_and_an_unavailable_source(self):
        rows = [{'key': k, 'name': k.upper()} for k in ('a1', 'b2', 'c3')]
        sections = [
            {'id': 's_query00001', 'data': {'items': {'source': 'inventory.products', 'mode': 'query', 'limit': 2}}},
            {'id': 's_pick000001', 'data': {'items': {'source': 'inventory.products', 'mode': 'pick', 'ids': ['c3', 'zz', 'a1']}}},
            {'id': 's_off0000001', 'data': {'items': {'source': 'helpdesk.services', 'mode': 'query'}}},
            {'id': 's_route00001', 'data': {'item': {'source': 'inventory.products', 'mode': 'route'}}},
        ]
        out = asyncio.run(resolve_data(FakeRuntime(rows, {('helpdesk', 'services')}), None, sections, '/site/acme'))
        self.assertEqual([r['key'] for r in out['s_query00001']['items']], ['a1', 'b2'])
        self.assertEqual(out['s_query00001']['items'][0], {'key': 'a1', 'name': 'A1', 'href': '/site/acme/product/a1'})
        self.assertEqual([r['key'] for r in out['s_pick000001']['items']], ['c3', 'a1'])
        self.assertEqual(out['s_off0000001']['items'], [])
        self.assertEqual(out['s_route00001']['item'], [])

    def test_has_data_bindings(self):
        self.assertFalse(has_data_bindings(doc(fixture('faq'))))
        self.assertTrue(has_data_bindings(doc({**fixture('faq'), 'data': {'items': {'source': 'x.y', 'mode': 'query'}}})))
        self.assertFalse(has_data_bindings({'type': 'section', 'children': []}))


class RichTextTagTests(unittest.TestCase):
    def test_the_assembler_allows_what_a_save_allows(self):
        self.assertEqual(set(RichText(long=True).tags), {'p', 'br', 'strong', 'b', 'em', 'i', 'a', 'ul', 'ol', 'li',
                                                          'h3', 'h4', 'blockquote'})
        html = draw(doc(fixture('rich-text', variant_phone=None)), 'ar')
        self.assertIn('<blockquote>احتفظ بالفاتورة.</blockquote>', html)
        self.assertIn('سياسة الضمان', body_text(html))


if __name__ == '__main__':
    unittest.main()
