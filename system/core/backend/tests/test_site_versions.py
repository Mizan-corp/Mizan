"""Section versions ahead of time (app/platform/site/versions.py, ADR-021 D5, PLAN M1-07).

Without a database: every type's chain takes each of its fixtures to the current version, as pure
functions that pass the save checks; a document is upgraded section by section (versions, replaced
variants) and never changed in place; what the code cannot read is left as stored and listed; a
chain that raises or a result that fails the checks stops the upgrade; a restore upgrades leniently.

On a real, migrated Postgres (MIZAN_SIMPLE_DB, or DATABASE_URL when it names a database, as in CI):
`upgrade_documents` checks without writing, then writes drafts and published documents of the
workspace it is given, snapshots each changed draft, audits it and leaves revisions and snapshots as
stored; a second run finds nothing; a workspace whose chain fails, a revision's included, is left
untouched; `census` counts the sections by version, variant and place. It creates its own
workspaces with random slugs and deletes them at the end.
"""
import copy
import json
import os
import sys
import unittest
import uuid
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import versions
from app.platform.site.sections import SectionType, Variant, registry, section_problems
from app.platform.site.sections.kinds import Text

_DEFAULT = os.environ.get('DATABASE_URL', '')
DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '') or ('' if 'unused' in _DEFAULT else _DEFAULT)


def up_1_to_2(section):
    content = section['content']
    if (content.get('title') or {}).get('en') == 'boom':
        raise KeyError('subtitle')
    content['heading'] = content.pop('title')
    return section


def up_2_to_3(section):
    content = section['content']
    if 'body' in content:
        content['note'] = content.pop('body')
    return section


NOTE = SectionType(
    id='note', version=3, name={'ar': 'ملاحظة', 'en': 'Note'}, group='content',
    content={'heading': Text(80), 'note': Text(200, optional=True)},
    variants=[Variant('plain', renders=('heading', 'note')),
              Variant('old', renders=('heading',), replaced_by='plain'),
              Variant('compact', renders=('heading',), phone_alternative=True),
              Variant('compact-old', renders=('heading',), phone_alternative=True, replaced_by='compact')],
    headings={'heading': 'h2'}, migrations={1: up_1_to_2, 2: up_2_to_3})
# A chain that runs but leaves a field the type no longer has: the result fails the save checks.
SLOPPY = SectionType(
    id='sloppy', version=2, name={'ar': 'س', 'en': 'S'}, group='content', content={'heading': Text(80)},
    variants=[Variant('plain', renders=('heading',))], headings={'heading': 'h2'},
    migrations={1: lambda s: s})


def types():
    return {**registry().types, 'note': NOTE, 'sloppy': SLOPPY}


def note(sid='s_note00000001', version=1, title='Title', **extra):
    content = ({'title': {'ar': 'عنوان', 'en': title}, 'body': {'ar': 'نص', 'en': 'Text'}} if version == 1 else
               {'heading': {'ar': 'عنوان', 'en': title}, 'body': {'ar': 'نص', 'en': 'Text'}} if version == 2 else
               {'heading': {'ar': 'عنوان', 'en': title}, 'note': {'ar': 'نص', 'en': 'Text'}})
    return {'id': sid, 'type': 'note', 'type_version': version, 'variant': 'old', 'variant_phone': 'compact-old',
            'content': content, 'settings': {}, **extra}


def fixture(type_id):
    t = registry().types[type_id]
    return copy.deepcopy(t.fixtures[t.version])


def doc(*sections, kind='page'):
    return {'schema': 2, 'kind': kind, 'template': None, 'sections': list(sections)}


class EveryChainTests(unittest.TestCase):
    """What CI checks for every type in the registry, and for a type with a real chain."""

    def test_every_fixture_of_every_type_reaches_the_current_version_and_passes_the_save_checks(self):
        sections = []
        for t in [*registry().types.values(), NOTE]:
            fixtures = t.fixtures or {1: note('s_x', 1), 2: note('s_x', 2), 3: note('s_x', 3)}
            for version, fx in sorted(fixtures.items()):
                s = copy.deepcopy(fx)
                s['id'] = f's_chain{len(sections):06d}'
                sections.append(s)
        stored = doc(*sections)
        before = copy.deepcopy(stored)
        up = versions.upgrade_document(stored, types())
        self.assertEqual(stored, before, 'the stored document is never changed')
        for s in up.document['sections']:
            t = types()[s['type']]
            with self.subTest(section=s['id'], type=t.id):
                self.assertEqual(s['type_version'], t.version)
                self.assertEqual([str(p) for p in section_problems(s, types())], [])
        self.assertEqual(up.left, [])

    def test_every_migration_is_a_pure_function(self):
        for t in [*registry().types.values(), NOTE]:
            fixtures = t.fixtures if t.fixtures else {1: note(version=1), 2: note(version=2)}
            for version in range(1, t.version):
                fx = fixtures[version]
                with self.subTest(type=t.id, version=version):
                    stored = copy.deepcopy(fx)
                    first = t.migrations[version](copy.deepcopy(fx))
                    second = t.migrations[version](copy.deepcopy(fx))
                    self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
                    self.assertEqual(fx, stored)


class UpgradeDocumentTests(unittest.TestCase):
    def test_old_sections_and_replaced_variants_move_to_the_current_ones(self):
        faq = fixture('faq')
        stored = doc(note(), faq)
        up = versions.upgrade_document(stored, types())
        upgraded = up.document['sections'][0]
        self.assertEqual((upgraded['type_version'], upgraded['variant'], upgraded['variant_phone']),
                         (3, 'plain', 'compact'))
        self.assertEqual(upgraded['content'], {'heading': {'ar': 'عنوان', 'en': 'Title'},
                                               'note': {'ar': 'نص', 'en': 'Text'}})
        self.assertIs(up.document['sections'][1], faq, 'a current section is kept as it is')
        self.assertEqual(up.changes, [{'section': 's_note00000001', 'type': 'note', 'from': 1, 'to': 3,
                                       'variant': ['old', 'plain'], 'variant_phone': ['compact-old', 'compact']}])
        self.assertEqual(stored['sections'][0], note())

    def test_a_phone_variant_replaced_by_the_variant_itself_is_dropped(self):
        t = SectionType(id='pair', version=1, name={'ar': 'ز', 'en': 'P'}, group='content',
                        content={'heading': Text(80)}, headings={'heading': 'h2'},
                        variants=[Variant('wide', renders=('heading',)),
                                  Variant('narrow', renders=('heading',), phone_alternative=True),
                                  Variant('narrow-old', renders=('heading',), phone_alternative=True,
                                          replaced_by='narrow')])
        s = {'id': 's_pair00000001', 'type': 'pair', 'type_version': 1, 'variant': 'narrow',
             'variant_phone': 'narrow-old', 'content': {'heading': {'ar': 'ع', 'en': 'H'}}, 'settings': {}}
        up = versions.upgrade_document(doc(s), {'pair': t})
        self.assertIsNone(up.document['sections'][0]['variant_phone'])

    def test_a_document_already_current_comes_back_as_the_same_object(self):
        stored = doc(fixture('faq'), fixture('rich-text'), note(version=3, variant='plain', variant_phone=None))
        up = versions.upgrade_document(stored, types())
        self.assertIs(up.document, stored)
        self.assertEqual((up.changes, up.left), ([], []))

    def test_schema_one_and_the_site_document_come_back_as_they_are(self):
        schema1 = {'id': 'n_r000', 'type': 'section', 'children': []}
        site = {'schema': 2, 'theme': {'id': 'classic', 'overrides': {}}, 'identity': {'name': {'ar': 'م'}}}
        for tree in (schema1, site, None, {'schema': 2, 'sections': 'nope'}):
            self.assertIs(versions.upgrade_document(tree, types()).document, tree)

    def test_what_this_code_cannot_read_is_left_as_stored_and_listed(self):
        newer = note('s_note00000002', 1)
        newer['type_version'] = 4
        unknown = {'id': 's_gone00000001', 'type': 'gone', 'type_version': 1, 'variant': 'x'}
        no_version = note('s_note00000003', 1)
        no_version['type_version'] = 'one'
        stored = doc(newer, unknown, no_version, 'not a section', note())
        up = versions.upgrade_document(stored, types())
        self.assertEqual(up.document['sections'][:4], stored['sections'][:4])
        self.assertEqual(up.document['sections'][4]['type_version'], 3)
        self.assertEqual([(x['section'], x['why']) for x in up.left], [
            ('s_note00000002', "v4, newer than this code's v3"),
            ('s_gone00000001', 'a type this code does not declare'),
            ('s_note00000003', 'no readable type_version'),
            (None, 'not a section')])

    def test_a_chain_that_raises_or_a_result_that_fails_the_checks_stops_the_upgrade(self):
        with self.assertRaisesRegex(versions.UpgradeFailure,
                                    r"sections\.1 \(s_boom00000001, note v1\): the chain to v3 failed: KeyError"):
            versions.upgrade_document(doc(fixture('faq'), note('s_boom00000001', title='boom')), types())
        sloppy = {'id': 's_slop00000001', 'type': 'sloppy', 'type_version': 1, 'variant': 'plain',
                  'content': {'heading': {'ar': 'ع', 'en': 'H'}, 'title': {'ar': 'ق', 'en': 'Old'}}, 'settings': {}}
        with self.assertRaisesRegex(versions.UpgradeFailure, r"fails the save checks: sections\.0\.content\.title|"
                                                             r"fails the save checks: content\.title"):
            versions.upgrade_document(doc(sloppy), types())

    def test_lenient_upgrades_leave_a_failing_section_as_stored(self):
        boom = note('s_boom00000001', title='boom')
        up = versions.upgrade_document(doc(boom, note()), types(), strict=False)
        self.assertEqual(up.document['sections'][0], boom)
        self.assertEqual(up.document['sections'][1]['type_version'], 3)
        self.assertIn('the chain to v3 failed', up.left[0]['why'])

    def test_a_restore_upgrades_with_the_registry_and_keeps_what_it_cannot(self):
        gone = {'id': 's_gone00000001', 'type': 'gone', 'type_version': 1, 'variant': 'x'}
        stored = doc(gone, fixture('faq'))
        self.assertIs(versions.restored(stored), stored)
        self.assertEqual(versions.restored({'id': 'n_r000'}), {'id': 'n_r000'})


@unittest.skipUnless(DB_URL, 'no migrated Postgres (MIZAN_SIMPLE_DB or DATABASE_URL)')
class DatabaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.platform.site.models import SitePage, SitePageDraftSnapshot, SitePageRevision
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant

        install_tenancy_events()
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        tag = uuid.uuid4().hex[:8]
        self.a, self.b = uuid.uuid4(), uuid.uuid4()
        self.slug_a, self.slug_b = f'versions-a-{tag}', f'versions-b-{tag}'
        self.page, self.site, self.page_b = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        self.revision, self.revision_b, self.snapshot = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        self.draft = doc(note('s_vnote0000001', title='Draft'), fixture('faq'))
        self.published = doc(note('s_vnote0000001', title='Published'), fixture('faq'))
        self.site_doc = {'schema': 2, 'theme': {'id': 'classic', 'overrides': {}},
                         'identity': {'name': {'ar': 'متجر', 'en': 'Shop'}}}
        async with self.sm() as s:
            s.add_all([Tenant(id=self.a, name='Versions A', slug=self.slug_a, active_modules=['website']),
                       Tenant(id=self.b, name='Versions B', slug=self.slug_b, active_modules=['website'])])
            await s.flush()
            s.add_all([
                SitePage(id=self.page, tenant_id=self.a, kind='page', slug='about', titles={'ar': 'عن', 'en': 'About'},
                         status='published', draft_tree=copy.deepcopy(self.draft),
                         published_tree=copy.deepcopy(self.published)),
                SitePage(id=self.site, tenant_id=self.a, kind='site', titles={}, status='published',
                         draft_tree=copy.deepcopy(self.site_doc), published_tree=copy.deepcopy(self.site_doc)),
                SitePage(id=self.page_b, tenant_id=self.b, kind='page', slug='about', titles={'ar': 'عن'},
                         status='draft', draft_tree=doc(note('s_vnoteb000001'))),
            ])
            await s.flush()
            s.add_all([
                SitePageRevision(id=self.revision, tenant_id=self.a, page_id=self.page, number=1,
                                 tree=doc(note('s_vnote0000001', title='First')), titles={}),
                SitePageDraftSnapshot(id=self.snapshot, tenant_id=self.a, page_id=self.page,
                                      tree=doc(note('s_vnote0000001', 2, title='Earlier')), titles={}),
                SitePageRevision(id=self.revision_b, tenant_id=self.b, page_id=self.page_b, number=1,
                                 tree=doc(note('s_vnoteb000001', title='boom')), titles={}),
            ])
            await s.commit()

    async def asyncTearDown(self):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            for table in ('site_page_draft_snapshots', 'site_page_revisions', 'site_pages', 'audit_log'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id IN (:a, :b)'), {'a': self.a, 'b': self.b})
            await conn.execute(text('DELETE FROM tenants WHERE id IN (:a, :b)'), {'a': self.a, 'b': self.b})
        await self.engine.dispose()

    async def stored(self, tenant):
        from sqlalchemy import select

        from app.platform.site.models import SitePage, SitePageDraftSnapshot, SitePageRevision

        async with self.sm() as s:
            pages = {p.id: (p.draft_tree, p.published_tree) for p in
                     (await s.scalars(select(SitePage).where(SitePage.tenant_id == tenant))).all()}
            revisions = {r.id: r.tree for r in
                         (await s.scalars(select(SitePageRevision).where(SitePageRevision.tenant_id == tenant))).all()}
            snapshots = [(x.id, x.tree) for x in (await s.scalars(
                select(SitePageDraftSnapshot).where(SitePageDraftSnapshot.tenant_id == tenant)
                .order_by(SitePageDraftSnapshot.created_at))).all()]
        return pages, revisions, snapshots

    async def audits(self, tenant):
        from sqlalchemy import text

        async with self.engine.connect() as conn:
            return (await conn.execute(text(
                "SELECT entity_type, entity_id, action_type, user_name, details FROM audit_log "
                "WHERE tenant_id = :t ORDER BY entity_id"), {'t': tenant})).all()

    async def test_a_dry_run_writes_nothing_then_the_upgrade_writes_drafts_and_published_documents(self):
        said = []
        before = await self.stored(self.a)
        done = await versions.upgrade_documents(self.sm, types(), tenant=self.slug_a, dry_run=True, say=said.append)
        self.assertEqual(await self.stored(self.a), before)
        self.assertEqual(await self.audits(self.a), [])
        self.assertEqual([(d['workspace'], d['pages'], dict(d['sections']), d['checked']) for d in done],
                         [(self.slug_a, 1, {'draft': 1, 'published': 1}, 2)])
        self.assertEqual(said, [f'  {self.slug_a}: 2 section(s) on 1 page(s) (drafts 1, published 1) would be upgraded'])

        done = await versions.upgrade_documents(self.sm, types(), tenant=str(self.a), say=said.append)
        pages, revisions, snapshots = await self.stored(self.a)
        draft, published = pages[self.page]
        for tree, title in ((draft, 'Draft'), (published, 'Published')):
            s = tree['sections'][0]
            self.assertEqual((s['type_version'], s['variant'], s['variant_phone']), (3, 'plain', 'compact'))
            self.assertEqual(s['content']['heading']['en'], title)
            self.assertEqual(tree['sections'][1], fixture('faq'))
        self.assertEqual(pages[self.site], (self.site_doc, self.site_doc), 'the site document holds no sections yet')
        self.assertEqual(revisions, before[1], 'revisions stay as stored')
        self.assertEqual(snapshots[0], before[2][0])
        self.assertEqual(len(snapshots), 2, 'the changed draft is snapshotted first')
        self.assertEqual(snapshots[1][1], self.draft)
        (audit,) = await self.audits(self.a)
        self.assertEqual(audit[:4], ('site_documents', self.page, 'upgrade', 'release'))
        details = audit[4] if isinstance(audit[4], dict) else json.loads(audit[4])
        self.assertEqual([c['from'] for c in details['draft'] + details['published']], [1, 1])

        again = await versions.upgrade_documents(self.sm, types(), tenant=self.slug_a, say=said.append)
        self.assertEqual((again[0]['pages'], sum(again[0]['sections'].values())), (0, 0))
        self.assertEqual(len((await self.stored(self.a))[2]), 2)

    async def test_a_workspace_whose_chain_fails_is_left_untouched_revisions_included(self):
        before = await self.stored(self.b)
        with self.assertRaises(versions.UpgradeFailure) as caught:
            await versions.upgrade_documents(self.sm, types(), tenant=self.slug_b, say=lambda _: None)
        self.assertIn(f'{self.slug_b}, page {self.page_b} (revision {self.revision_b})', str(caught.exception))
        self.assertIn('the chain to v3 failed', str(caught.exception))
        self.assertEqual(await self.stored(self.b), before)
        self.assertEqual(await self.audits(self.b), [])
        with self.assertRaises(LookupError):
            await versions.upgrade_documents(self.sm, types(), tenant='no-such-workspace-' + uuid.uuid4().hex[:6])

    async def test_the_census_counts_versions_variants_and_places(self):
        c = await versions.census(self.sm, types())
        n = c['types']['note']
        # Workspace A: draft, published, one revision and one snapshot; B: a draft and a revision.
        self.assertEqual((n['current'], n['sections'], n['workspaces']), (3, 6, 2))
        self.assertEqual(n['versions'], {'1': 5, '2': 1})
        self.assertEqual(n['variants'], {'old': 6})
        self.assertEqual(n['where'], {'draft': 2, 'published': 1, 'revision': 2, 'snapshot': 1})
        self.assertEqual(n['replaced'], {'old': 'plain', 'compact-old': 'compact'})
        self.assertGreaterEqual(c['types']['faq']['sections'], 2)
        line = next(x for x in versions.census_text(c) if x.startswith('  note '))
        self.assertEqual(line, '  note (v3): 6 section(s) in 2 workspace(s); versions v1 5, v2 1; variants old 6; '
                               'draft 2, published 1, revision 2, snapshot 1 '
                               '[6 older than v3; 6 in replaced variant old (→ plain)]')
        await versions.upgrade_documents(self.sm, types(), tenant=self.slug_a, say=lambda _: None)
        after = (await versions.census(self.sm, types()))['types']['note']
        self.assertEqual(after['versions'], {'1': 4, '2': 1, '3': 2})  # the old draft's snapshot is v1


if __name__ == '__main__':
    unittest.main()
