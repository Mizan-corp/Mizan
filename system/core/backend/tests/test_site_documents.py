"""Schema-2 site documents (ADR-021 D2, D6): one shape for pages, templates and groups, checked at
save and at publish. No database; the storage lifecycle is in
system/erp/backend/tests/test_site_documents_storage.py."""
import json
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.documents import (
    MAX_SECTIONS,
    TEMPLATES,
    clean_document,
    document_problems,
    new_document,
    place_problems,
    section_ids,
)
from app.platform.site.sections import SectionType, Variant, registry
from app.platform.site.sections.kinds import MUST, Text

LANGS = ('ar', 'en')


def fixture(type_id, sid=None):
    t = registry().types[type_id]
    out = json.loads(json.dumps(t.fixtures[t.version]))
    if sid:
        out['id'] = sid
    return out


def page(*sections):
    return {**new_document('page'), 'sections': list(sections)}


def fake(type_id, allowed_in):
    return SectionType(id=type_id, version=1, name={'ar': 'س', 'en': 'S'}, group='content',
                       content={'title': Text(80, optional=True)}, variants=[Variant('plain', renders=('title',))],
                       allowed_in=allowed_in)


def bare(type_id, sid):
    return {'id': sid, 'type': type_id, 'type_version': 1, 'variant': 'plain', 'content': {}}


def problems(doc, kind='page', template=None, types=None, **kw):
    return [str(p) for p in document_problems(doc, kind=kind, template=template,
                                              types=types or registry().types, **kw)]


class DocumentTests(unittest.TestCase):
    def assertProblem(self, found, fragment):
        self.assertTrue(any(fragment in p for p in found), f'{fragment!r} not in {found}')

    def test_a_page_of_registered_sections(self):
        doc = page(fixture('faq'), fixture('rich-text'))
        self.assertEqual(problems(doc, site_languages=LANGS, publish=True), [])
        self.assertEqual(section_ids(doc), {'s_faqfixture01', 's_richtextfix01'})

    def test_the_document_shape(self):
        self.assertProblem(problems({'schema': 1, 'kind': 'page', 'sections': []}), 'schema: must be 2')
        self.assertProblem(problems({**page(), 'css': 'x'}), "css: isn't a document field")
        self.assertProblem(problems({**page(), 'sections': {}}), 'sections: must be a list')
        self.assertProblem(problems(page(), kind='group', template='header'), 'kind: must be group')
        self.assertProblem(problems({**page(), 'template': 'cart'}), "template: must be None")

    def test_limits(self):
        many = page(*[fixture('faq', f's_faq{n:08d}') for n in range(MAX_SECTIONS + 1)])
        self.assertProblem(problems(many), f'a page holds at most {MAX_SECTIONS} sections')
        big = fixture('rich-text')
        big['content']['body']['ar'] = '<p>' + 'ك' * 19_000 + '</p>'
        big['content']['body']['en'] = '<p>' + 'w' * 19_000 + '</p>'
        doc = page(*[{**big, 'id': f's_big{n:08d}'} for n in range(4)])
        self.assertProblem(problems(doc), 'a document holds at most 200 KB')

    def test_section_ids_are_unique_in_the_site(self):
        self.assertProblem(problems(page(fixture('faq'), fixture('faq'))),
                           'sections.1.id: is used twice in this document')
        self.assertProblem(problems(page(fixture('faq')), other_ids={'s_faqfixture01'}),
                           'sections.0.id: is already used by another page of the site')

    def test_section_problems_carry_their_place_in_the_document(self):
        s = fixture('faq')
        s['variant'] = 'nope'
        self.assertProblem(problems(page(fixture('rich-text'), s)), "sections.1.variant: isn't a variant of faq")

    def test_publishing_needs_the_pages_languages_only(self):
        s = fixture('faq')
        for item in s['content']['items']:
            item['q'].pop('en')
        self.assertEqual(problems(page(s), site_languages=LANGS), [])
        found = document_problems(page(s), kind='page', template=None, types=registry().types,
                                  site_languages=LANGS, publish=True)
        self.assertEqual({p.level for p in found}, {MUST})
        s.pop('languages')
        self.assertEqual(problems(page(s), site_languages=('ar',), publish=True), [])

    def test_a_type_sits_only_where_it_is_allowed(self):
        types = {**registry().types, 'only-templates': fake('only-templates', ('template:*',))}
        self.assertProblem(problems(page(bare('only-templates', 's_onlytmpl01')), types=types),
                           "sections.0.type: only-templates can't sit in a page")


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.types = {**registry().types, 'product-main': fake('product-main', ('template:product',))}

    def doc(self, *sections):
        return {**new_document('template', 'product'), 'sections': list(sections)}

    def test_a_template_holds_its_core_exactly_once(self):
        core = bare('product-main', 's_prodmain01')
        self.assertEqual(problems(self.doc(fixture('rich-text'), core), 'template', 'product', self.types), [])
        found = problems(self.doc(fixture('rich-text')), 'template', 'product', self.types)
        self.assertIn("sections: the product template holds its product-main section exactly once (it can't be deleted)", found)
        found = problems(self.doc(core, {**core, 'id': 's_prodmain02'}), 'template', 'product', self.types)
        self.assertIn("sections: the product template holds its product-main section exactly once (it can't be duplicated)", found)

    def test_a_core_belongs_to_its_own_template(self):
        found = problems({**new_document('template', 'cart'), 'sections': [bare('product-main', 's_prodmain01')]},
                         'template', 'cart', self.types)
        self.assertIn("sections.0.type: product-main can't sit in the cart template", found)
        self.assertIn("sections: the cart template needs the cart section, which this site doesn't offer", found)

    def test_every_template_names_a_core(self):
        self.assertEqual(TEMPLATES['product'], 'product-main')
        self.assertEqual(TEMPLATES['not-found'], 'empty-state')


class GroupTests(unittest.TestCase):
    def test_a_group_accepts_only_its_own_types(self):
        types = {**registry().types, 'header': fake('header', ('group:header',))}
        doc = {**new_document('group', 'header'), 'sections': [bare('header', 's_header0001')]}
        self.assertEqual(problems(doc, 'group', 'header', types), [])
        doc['sections'].append(fixture('faq'))
        self.assertIn("sections.1.type: faq can't sit in the header group", problems(doc, 'group', 'header', types))
        footer = {**new_document('group', 'footer'), 'sections': [bare('header', 's_header0001')]}
        self.assertIn("sections.0.type: header can't sit in the footer group", problems(footer, 'group', 'footer', types))


class PlaceTests(unittest.TestCase):
    def test_what_can_exist(self):
        self.assertEqual(place_problems('page', None), [])
        self.assertEqual(place_problems('template', 'product'), [])
        self.assertEqual(place_problems('group', 'phone'), [])
        for kind, template, fragment in (('page', 'cart', 'a page has no template name'),
                                         ('template', 'home', "isn't a template"),
                                         ('template', None, "isn't a template"),
                                         ('group', 'sidebar', "isn't a group"),
                                         ('popup', None, 'must be page, template or group')):
            self.assertTrue(any(fragment in str(p) for p in place_problems(kind, template)), (kind, template))


class CleanTests(unittest.TestCase):
    def test_a_save_stores_rich_text_clean(self):
        s = fixture('faq')
        s['content']['lead']['ar'] = '<p onclick="steal()">مرحبا<script>alert(1)</script></p>'
        cleaned = clean_document(page(s), registry().types)
        self.assertEqual(cleaned['sections'][0]['content']['lead']['ar'], '<p>مرحبا</p>')
        self.assertIn('onclick', s['content']['lead']['ar'], 'the input is not changed')
        self.assertEqual(problems(cleaned), [])


if __name__ == '__main__':
    unittest.main()
