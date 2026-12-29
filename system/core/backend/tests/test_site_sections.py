"""The section registry (ADR-021 D2, D3, D5): declarations, fixtures, presets, the checks on one
section, variant switches that keep the content, migrations in memory, module-owned types and
GET /site/sections. No database."""
import json
import os
import sys
import tempfile
import textwrap
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.sections import (
    SectionType,
    Slots,
    Variant,
    clean_section,
    declaration_problems,
    hidden_fields,
    registry,
    registry_schema,
    section_problems,
    switch_variant,
    upgrade_section,
)
from app.platform.site.sections.kinds import (
    CAN_WAIT,
    ERROR,
    MUST,
    Check,
    Link,
    List,
    Media,
    Money,
    RichText,
    Text,
    TokenText,
)
from app.platform.site.sections.registry import load

LANGS = ('ar', 'en')


OUR_WORDS = 'still has our example words'  # said of a preset nobody has written in yet; it stops nothing


def problems(section, publish=False, types=None, langs=LANGS):
    return [str(p) for p in section_problems(section, types or registry().types, site_languages=langs, publish=publish)]


def fixture(type_id):
    t = registry().types[type_id]
    return json.loads(json.dumps(t.fixtures[t.version]))


class RegistryTests(unittest.TestCase):
    def test_loads_without_errors(self):
        reg = registry()
        self.assertEqual(reg.errors, [])
        self.assertLessEqual({'faq', 'rich-text'}, set(reg.types))

    def test_every_type_has_a_fixture_per_version_that_upgrades_and_validates(self):
        for t in registry().types.values():
            self.assertEqual(sorted(t.fixtures), list(range(1, t.version + 1)), t.id)
            for version, fx in t.fixtures.items():
                self.assertEqual(fx['type_version'], version, t.id)
                self.assertEqual(upgrade_section(t, fx)['type_version'], t.version)
                self.assertEqual([x for x in problems(fx, publish=True) if x != OUR_WORDS], [], f'{t.id} v{version}')

    def test_every_preset_is_a_publishable_section_in_a_current_variant(self):
        for t in registry().types.values():
            self.assertTrue(t.presets, f'{t.id} has no preset')
            for p in t.presets:
                self.assertTrue(p['name'].get('ar') and p['name'].get('en'), p['id'])
                self.assertIn(p['variant'], {v.id for v in t.live_variants})
                section = {'id': 's_preset00000', 'type': t.id, 'type_version': t.version,
                           'variant': p['variant'], 'content': p['content'], 'settings': p.get('settings', {})}
                self.assertEqual([x for x in problems(section, publish=True) if x != OUR_WORDS], [], f'{t.id}/{p["id"]}')
                self.assertEqual(clean_section(t, section), section, f'{t.id}/{p["id"]} is not stored clean')

    def test_fixtures_are_stored_clean(self):
        for t in registry().types.values():
            for fx in t.fixtures.values():
                self.assertEqual(clean_section(t, fx), fx, t.id)


class SwitchVariantTests(unittest.TestCase):
    def test_switching_to_every_variant_and_back_keeps_the_content_byte_identical(self):
        for t in registry().types.values():
            original = fixture(t.id)
            before = json.dumps(original['content'], ensure_ascii=False)
            for v in t.live_variants:
                switched = switch_variant(t, original, v.id)
                self.assertEqual(json.dumps(switched['content'], ensure_ascii=False), before, f'{t.id} → {v.id}')
                for key in ('data', 'settings', 'motion', 'show_on', 'languages', 'retired'):
                    self.assertEqual(switched.get(key), original.get(key), f'{t.id} → {v.id}: {key}')
                self.assertEqual(problems(switched), [], f'{t.id} → {v.id}')
                back = switch_variant(t, switched, original['variant'])
                self.assertEqual(json.dumps(back['content'], ensure_ascii=False), before)

    def test_a_switch_never_changes_the_stored_section(self):
        t = registry().types['faq']
        original = fixture('faq')
        snapshot = json.dumps(original, sort_keys=True)
        switch_variant(t, original, 'open-list')
        self.assertEqual(json.dumps(original, sort_keys=True), snapshot)

    def test_what_the_new_variant_does_not_draw_is_kept_and_listed(self):
        t = registry().types['faq']
        switched = switch_variant(t, fixture('faq'), 'open-list')
        self.assertEqual(hidden_fields(t, switched)['fields'], ['eyebrow', 'link', 'cta'])
        self.assertIn('cta', switched['content'])
        self.assertEqual(hidden_fields(t, fixture('faq')), {'fields': [], 'items': {}})

    def test_items_beyond_a_variants_capacity_are_counted_not_dropped(self):
        t = registry().types['faq']
        t.variants.append(Variant('three-only', renders=('title', 'items'), items_max=3))
        try:
            section = switch_variant(t, fixture('faq'), 'three-only')
            section['content']['items'] += [
                {'id': f'i_more{n}', 'q': {'ar': 'س', 'en': 'Q'}, 'a': {'ar': '<p>ج</p>', 'en': '<p>A</p>'}} for n in range(2)]
            self.assertEqual(hidden_fields(t, section)['items'], {'items': 2})
            self.assertEqual(len(section['content']['items']), 5)
        finally:
            t.variants.pop()

    def test_the_phone_variant_is_cleared_when_it_becomes_the_variant(self):
        t = registry().types['rich-text']
        switched = switch_variant(t, fixture('rich-text'), 'clamp-on-phone')
        self.assertIsNone(switched['variant_phone'])

    def test_only_current_variants_can_be_picked(self):
        with self.assertRaises(ValueError):
            switch_variant(registry().types['faq'], fixture('faq'), 'nope')


class SectionProblemTests(unittest.TestCase):
    def assertProblem(self, section, fragment, publish=False, langs=LANGS):
        found = problems(section, publish=publish, langs=langs)
        self.assertTrue(any(fragment in p for p in found), f'{fragment!r} not in {found}')

    def test_section_fields(self):
        s = fixture('faq')
        s['colour'] = '#f00'
        self.assertProblem(s, "colour: isn't a section field")
        s = fixture('faq')
        s['id'] = 'n_old'
        self.assertProblem(s, 'id: must look like s_')
        s = fixture('faq')
        s['type'] = 'html'
        self.assertProblem(s, "type: isn't a section type this site offers")
        s = fixture('faq')
        s['type_version'] = 9
        self.assertProblem(s, 'type_version: faq has no version 9')

    def test_variant_and_phone_variant(self):
        s = fixture('faq')
        s['variant'] = 'grid'
        self.assertProblem(s, "variant: isn't a variant of faq")
        s = fixture('faq')
        s['variant_phone'] = 'open-list'
        self.assertProblem(s, 'variant_phone: must be a variant of this type made for phones')
        s = fixture('rich-text')
        s['variant'] = 'clamp-on-phone'
        self.assertProblem(s, 'variant_phone: is the same as the variant')

    def test_show_on_languages_and_motion(self):
        s = fixture('faq')
        s['show_on'] = []
        self.assertProblem(s, 'a section hidden everywhere')
        s['show_on'] = ['tablet']
        self.assertProblem(s, 'show_on: must list phone, computer or both')
        s = fixture('faq')
        s['languages'] = ['ar', 'fr']
        self.assertEqual(problems(s, publish=True), [], 'a language the site dropped is kept, not refused')
        s['languages'] = ['fr']
        self.assertEqual(problems(s), [])
        self.assertProblem(s, "languages: the section appears in none of the site's languages", publish=True)
        s['languages'] = ['FR']
        self.assertProblem(s, 'languages: must list the languages the section appears in')
        s = fixture('faq')
        s['motion'] = {'entrance': 'tilt'}
        self.assertProblem(s, 'motion.entrance: must be theme, off or one of rise, fade')
        s['motion'] = {'pointer': 'tilt'}
        self.assertProblem(s, "motion.pointer: isn't a motion slot of faq")
        s['motion'] = {'entrance': 'off', 'stagger': 'theme'}
        self.assertEqual(problems(s), [])

    def test_content_and_settings(self):
        s = fixture('faq')
        s['content']['html'] = '<script>'
        self.assertProblem(s, "content.html: isn't a field of faq")
        s = fixture('faq')
        s['content']['title']['ar'] = 'سطر\nسطر'
        self.assertProblem(s, 'content.title.ar: must be one line')
        s['content']['title']['ar'] = 'ع' * 121
        self.assertProblem(s, 'content.title.ar: is longer than 120 characters')
        s = fixture('faq')
        s['content']['title']['fr'] = 'Questions'
        self.assertEqual(problems(s), [], 'copy in a language the site dropped is kept')
        s['content']['title']['FR!'] = 'x'
        self.assertProblem(s, "content.title.FR!: isn't a language code")
        s = fixture('faq')
        s['settings']['surface'] = '#ff0000'
        self.assertProblem(s, 'settings.surface: must be one of default, paper, soft, ink, brand')
        s['settings'] = {'css': 'color:red'}
        self.assertProblem(s, "settings.css: isn't a setting of faq")

    def test_items(self):
        s = fixture('faq')
        s['content']['items'][1]['id'] = s['content']['items'][0]['id']
        self.assertProblem(s, 'content.items.1.id: is used twice in this list')
        s = fixture('faq')
        item = s['content']['items'][0]
        s['content']['items'] = [{**item, 'id': f'i_item{n:02d}'} for n in range(41)]
        self.assertProblem(s, 'content.items: holds at most 40 items')
        s = fixture('faq')
        s['content']['items'][0]['icon'] = 'skull'
        self.assertProblem(s, "content.items.0.icon: isn't an icon of the platform set")

    def test_links(self):
        s = fixture('faq')
        s['content']['cta']['to'] = {'kind': 'outside', 'url': 'https://evil.example/'}
        self.assertProblem(s, 'content.cta.to: the outside target isn')
        s['content']['cta']['to'] = {'kind': 'outside', 'url': 'https://wa.me/201000000000'}
        self.assertEqual(problems(s), [])
        s['content']['cta']['to'] = {'kind': 'page', 'page': 'about'}
        self.assertProblem(s, "content.cta.to: the page target isn't valid")
        s['content']['cta']['to'] = {'kind': 'page', 'page': str(uuid.uuid4())}
        self.assertEqual(problems(s), [])
        s['content']['cta']['to'] = {'kind': 'javascript'}
        self.assertProblem(s, 'content.cta.to: must name a target kind')

    def test_required_fields_stop_publishing_only_where_the_variant_draws_them(self):
        s = fixture('faq')
        s['content']['items'] = []
        self.assertEqual(problems(s), [])
        self.assertProblem(s, 'content.items: needs at least 1 items', publish=True)
        s = fixture('faq')
        del s['content']['items'][0]['q']['en']
        self.assertEqual(problems(s), [])
        self.assertProblem(s, 'content.items.0.q.en: is empty in this language', publish=True)
        del s['languages']
        self.assertEqual(problems(s, publish=True, langs=('ar',)), [], 'an Arabic-only site needs no English')
        s = fixture('faq')
        s['content']['cta'] = {'to': {'kind': 'map'}}
        self.assertProblem(s, 'content.cta.label.ar: has no label in this language', publish=True)
        hidden = switch_variant(registry().types['faq'], s, 'open-list')
        self.assertEqual(problems(hidden, publish=True), [])

    def test_levels(self):
        found = section_problems({**fixture('faq'), 'content': {'items': []}}, registry().types,
                                 site_languages=LANGS, publish=True)
        self.assertEqual({p.level for p in found}, {MUST})
        media = Media()
        self.assertEqual([p.level for p in media.problems({'file': '/uploads/t/a.webp', 'kind': 'image'}, 'm',
                                                          Check(LANGS, publish=True))], [CAN_WAIT, CAN_WAIT])
        self.assertEqual([p.level for p in media.problems({'file': 'https://x/a.png', 'kind': 'image'}, 'm', Check())],
                         [ERROR])


class KindTests(unittest.TestCase):
    def test_rich_text_is_sanitized_on_save_and_then_stable(self):
        rt = RichText(400)
        dirty = {'ar': '<p onclick="x()">أهلاً <script>alert(1)</script><a href="javascript:alert(1)">هنا</a>'
                       '<img src=x onerror=y><h3>عنوان</h3></p>'}
        clean = rt.clean(dirty)
        self.assertNotIn('script', clean['ar'])
        self.assertNotIn('onclick', clean['ar'])
        self.assertNotIn('javascript', clean['ar'])
        self.assertNotIn('<img', clean['ar'])
        self.assertNotIn('<h3>', clean['ar'], 'headings need long rich text')
        self.assertEqual(rt.clean(clean), clean)
        self.assertEqual(rt.problems(clean, 'f', Check()), [])
        self.assertEqual([str(p) for p in rt.problems(dirty, 'f', Check())], ["f.ar: holds markup that isn't allowed here"])
        self.assertIn('<h3>', RichText(400, long=True).clean({'ar': '<h3>عنوان</h3>'})['ar'])

    def test_rich_text_counts_visible_characters(self):
        rt = RichText(5)
        self.assertEqual(rt.problems({'ar': '<p><strong>12345</strong></p>'}, 'f', Check()), [])
        self.assertTrue(rt.problems({'ar': '<p>123456</p>'}, 'f', Check()))

    def test_money_is_never_a_float(self):
        self.assertEqual(Money().problems('1999.50', 'p', Check()), [])
        self.assertTrue(Money().problems(1999.5, 'p', Check()))
        self.assertTrue(Money().problems('19.999', 'p', Check()))

    def test_token_text_offers_only_its_tokens(self):
        tt = TokenText(80, tokens=('shop.phone',))
        self.assertEqual(tt.problems({'ar': 'كلّمنا {shop.phone}'}, 't', Check()), [])
        self.assertEqual([str(p) for p in tt.problems({'ar': '{secret.key}'}, 't', Check())],
                         ["t.ar: {secret.key} isn't a token this field offers"])

    def test_media_must_be_an_upload_of_an_allowed_kind(self):
        m = Media()
        self.assertEqual(m.problems({'file': '/uploads/t1/hero.webp', 'kind': 'image', 'focal': [0.4, 0.3],
                                     'alt': {'ar': 'صورة'}}, 'm', Check()), [])
        for bad in ({'file': '/uploads/../etc/passwd', 'kind': 'image'}, {'file': '/uploads/a.mp4', 'kind': 'video'},
                    {'file': '/uploads/a.webp', 'kind': 'image', 'focal': [2, 0]}):
            self.assertTrue(m.problems(bad, 'm', Check()), bad)


def _decl(**over):
    base = {'id': 'quote', 'version': 1, 'name': {'ar': 'اقتباس', 'en': 'Quote'}, 'group': 'content',
            'content': {'text': Text(200), 'items': List(item={'name': Text(40)})},
            'variants': [Variant('plain', renders=('text', 'items'))]}
    return SectionType(**{**base, **over})


class DeclarationTests(unittest.TestCase):
    def test_a_good_declaration(self):
        self.assertEqual(declaration_problems(_decl(), 'quote'), [])
        footer = _decl(content={'columns': List(item={'title': Text(40), 'links': List(item={'link': Link()})})},
                       variants=[Variant('plain', renders=('columns',))])
        self.assertEqual(declaration_problems(footer, 'quote'), [], 'an item may hold one more list')

    def test_what_a_declaration_may_not_do(self):
        cases = {
            "its folder must be named 'quote'": _decl(),
            "migrations must chain every version to 2": _decl(version=2),
            "renders 'photo', which isn't a content field": _decl(variants=[Variant('plain', renders=('photo',))]),
            "'wobble' isn't a motion slot": _decl(variants=[Variant('plain', renders=(), motion=Slots(wobble=('x',)))]),
            "'spin' isn't a entrance preset": _decl(variants=[Variant('plain', renders=(), motion=Slots(entrance=('spin',)))]),
            "'jquery' isn't a runtime module": _decl(variants=[Variant('plain', renders=(), runtime=('jquery',))]),
            "lists nest at most two levels": _decl(content={'a': List(item={'b': List(item={'c': List(item={'d': Text()})})})}),
            "settings are bounded choices": _decl(settings={'css': Text()}),
            "heading 'items.name' is h3": _decl(headings={'items.name': 'h2'}),
            "replaced_by must name a current variant": _decl(variants=[Variant('plain', renders=()),
                                                                       Variant('old', renders=(), replaced_by='gone')]),
            "every type renders the 'ready' state": _decl(states=('empty',)),
        }
        for message, decl in cases.items():
            found = declaration_problems(decl, 'other' if 'folder' in message else 'quote')
            self.assertTrue(any(message in p for p in found), f'{message!r} not in {found}')


class MigrationTests(unittest.TestCase):
    def setUp(self):
        def up_1_to_2(s):
            content = s['content']
            s.setdefault('retired', {})['items'] = content.pop('items', None)
            content['quote'] = content.pop('text', None)
            if s['variant'] == 'old':
                s['variant'] = 'plain'
            return s

        self.t2 = _decl(version=2, content={'quote': Text(200)}, migrations={1: up_1_to_2},
                        variants=[Variant('plain', renders=('quote',)), Variant('old', renders=('quote',), replaced_by='plain')])
        self.v1 = {'id': 's_quote00001', 'type': 'quote', 'type_version': 1, 'variant': 'old',
                   'content': {'text': {'ar': 'كلام', 'en': 'Words'}, 'items': [{'id': 'i_aaaa', 'name': {'ar': 'س'}}]}}

    def test_the_chain_reaches_the_current_version_without_touching_the_stored_section(self):
        stored = json.dumps(self.v1, sort_keys=True)
        up = upgrade_section(self.t2, self.v1)
        self.assertEqual(up['type_version'], 2)
        self.assertEqual(up['content'], {'quote': {'ar': 'كلام', 'en': 'Words'}})
        self.assertEqual(up['retired']['items'][0]['id'], 'i_aaaa')
        self.assertEqual(up['variant'], 'plain')
        self.assertEqual(json.dumps(self.v1, sort_keys=True), stored)

    def test_an_older_section_is_checked_after_its_upgrade(self):
        self.assertEqual(problems(self.v1, types={'quote': self.t2}), [])

    def test_a_broken_migration_is_a_problem_not_a_crash(self):
        bad = _decl(version=2, content={'quote': Text(200)}, migrations={1: lambda s: 1 / 0},
                    variants=[Variant('plain', renders=('quote',))])
        self.assertEqual(problems(self.v1, types={'quote': bad}), ['type_version: could not be upgraded: ZeroDivisionError'])


class ModuleTypeTests(unittest.TestCase):
    """A module ships types in <module>/site/sections/<type>/; they are offered only while the
    module is active."""

    def test_module_types_follow_the_active_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / 'mz_test_sections' / 'repair_status'
            (pkg / 'presets').mkdir(parents=True)
            (pkg.parent / '__init__.py').write_text('')
            (pkg / '__init__.py').write_text('')
            (pkg / 'section.py').write_text(textwrap.dedent('''
                from app.platform.site.sections import SectionType, Variant
                from app.platform.site.sections.kinds import Text
                SECTION = SectionType(id="repair-status", version=1, name={"ar": "حالة الصيانة", "en": "Repair status"},
                                      group="services", content={"title": Text(80)},
                                      variants=[Variant("rail", renders=("title",))])
            '''))
            (pkg / 'presets' / 'basic.json').write_text(json.dumps({'name': {'ar': 'أ', 'en': 'A'}, 'variant': 'rail', 'content': {}}))
            (pkg / 'rail.html').write_text('<p>{{ c.title | tx }}</p>')
            sys.path.insert(0, tmp)
            try:
                faq = Path(__file__).resolve().parents[1] / 'app' / 'platform' / 'site' / 'sections' / 'faq'
                reg = load([(None, 'app.platform.site.sections.faq', faq),
                            ('repairs', 'mz_test_sections.repair_status', pkg)])
            finally:
                sys.path.remove(tmp)
        self.assertEqual(reg.errors, [])
        self.assertEqual(reg.types['repair-status'].module, 'repairs')
        self.assertEqual(set(reg.available(['core'])), {'faq'})
        self.assertEqual(set(reg.available(['core', 'repairs'])), {'faq', 'repair-status'})

    def test_a_broken_type_is_reported_and_left_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / 'mz_test_broken' / 'bad_type'
            pkg.mkdir(parents=True)
            (pkg.parent / '__init__.py').write_text('')
            (pkg / '__init__.py').write_text('')
            (pkg / 'section.py').write_text('raise RuntimeError("boom")\n')
            sys.path.insert(0, tmp)
            try:
                reg = load([(None, 'mz_test_broken.bad_type', pkg)])
            finally:
                sys.path.remove(tmp)
        self.assertEqual(reg.types, {})
        self.assertIn('cannot load section.py (RuntimeError: boom)', reg.errors[0])

    def test_a_variant_without_a_template_is_a_broken_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg = Path(tmp) / 'mz_test_untemplated' / 'note'
            pkg.mkdir(parents=True)
            (pkg.parent / '__init__.py').write_text('')
            (pkg / '__init__.py').write_text('')
            (pkg / 'section.py').write_text(textwrap.dedent('''
                from app.platform.site.sections import SectionType, Variant
                from app.platform.site.sections.kinds import Text
                SECTION = SectionType(id="note", version=1, name={"ar": "ملاحظة", "en": "Note"}, group="content",
                                      content={"title": Text(80)},
                                      variants=[Variant("plain", renders=("title",)), Variant("boxed", renders=("title",))])
            '''))
            (pkg / 'plain.html').write_text('<p>{{ c.title | tx }}</p>')
            sys.path.insert(0, tmp)
            try:
                reg = load([(None, 'mz_test_untemplated.note', pkg)])
            finally:
                sys.path.remove(tmp)
        self.assertEqual(reg.types, {})
        self.assertEqual(reg.errors, ["mz_test_untemplated.note: variant 'boxed' has no template boxed.html"])


class SchemaTests(unittest.TestCase):
    def test_the_export_describes_every_field_variant_and_preset(self):
        out = registry_schema(registry().types.values())
        from app.platform.site.sections.declare import MOTION_SLOTS
        self.assertEqual({*MOTION_SLOTS, *(p for ps in MOTION_SLOTS.values() for p in ps)} - {'none', 'off'}, set(out['motion']))
        self.assertTrue(all(drawing.startswith('<svg') for drawing in out['icons'].values()) and out['icons'])

        def choices(node):
            if isinstance(node, dict):
                if isinstance(node.get('enum'), list) and 'x-names' in node:
                    yield node
                for value in node.values():
                    yield from choices(value)
            elif isinstance(node, list):
                for value in node:
                    yield from choices(value)
        for choice in choices(out['types']):  # an owner never reads an option's id
            self.assertEqual([], [o for o in choice['enum'] if isinstance(o, str) and not choice['x-names'].get(o, {}).get('ar')])
        json.dumps(out)  # serializable as the API answers it
        by_id = {t['id']: t for t in out['types']}
        faq = by_id['faq']
        self.assertEqual(faq['content']['x-order'], ['eyebrow', 'title', 'lead', 'link', 'items', 'cta'])
        items = faq['content']['properties']['items']
        self.assertEqual((items['x-kind'], items['maxItems'], items['x-min']), ('list', 40, 1))
        self.assertTrue(items['items']['properties']['q']['x-required'])
        self.assertNotIn('x-required', faq['content']['properties']['title'])
        self.assertEqual(faq['content']['properties']['title']['x-label']['ar'], 'العنوان')
        self.assertEqual(faq['settings']['properties']['surface']['default'], 'default')
        self.assertEqual([v['id'] for v in faq['variants']], ['accordion', 'beside-title', 'open-list'])
        self.assertEqual(faq['motion_slots'], {'entrance': ['rise', 'fade'], 'stagger': ['items']})
        self.assertEqual(faq['presets'][0]['id'], 'questions')
        self.assertTrue(by_id['rich-text']['variants'][3]['phone_alternative'])
        for t in out['types']:
            for name, prop in t['content']['properties'].items():
                self.assertIn('x-kind', prop, f'{t["id"]}.{name}')
        targets = {o['properties']['kind']['const']: o for o in faq['content']['properties']['cta']['properties']['to']['oneOf']}
        self.assertEqual(set(targets), {'page', 'template', 'record', 'anchor', 'whatsapp', 'phone', 'email', 'map', 'outside'})
        self.assertEqual(targets['record']['required'], ['kind', 'id', 'source'])
        self.assertIn('pattern', targets['page']['properties']['page'])


class RouteTests(unittest.TestCase):
    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from app.db.base import get_db
        from app.dependencies import get_current_user
        from app.platform.site.sections.router import sections_router

        self.perms = {'site.design'}
        app = FastAPI()

        async def user():
            return SimpleNamespace(id=uuid.uuid4(), tenant_id=uuid.uuid4(), effective_permissions=frozenset(self.perms))

        async def db():
            yield None

        app.dependency_overrides[get_current_user] = user
        app.dependency_overrides[get_db] = db
        app.include_router(sections_router)
        self.client = TestClient(app)

    def test_lists_the_types_of_the_workspace(self):
        with patch('app.platform.site.sections.router.get_active_modules', AsyncMock(return_value=['core'])):
            res = self.client.get('/site/sections')
        self.assertEqual(res.status_code, 200)
        self.assertLessEqual({'faq', 'rich-text'}, {t['id'] for t in res.json()['types']})

    def test_needs_the_site_permission(self):
        self.perms = {'sales.view'}
        with patch('app.platform.site.sections.router.get_active_modules', AsyncMock(return_value=['core'])):
            self.assertEqual(self.client.get('/site/sections').status_code, 403)

    def test_is_mounted_with_the_site_routes(self):
        from app.platform.site.router import router
        self.assertIn('/site/sections', {r.path for r in router.routes})


if __name__ == '__main__':
    unittest.main()
