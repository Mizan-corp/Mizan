"""ADR-020 D9 against a real migrated Postgres: how a site adopts the storefront chrome.

- A site the kit builds now (KIT_VERSION 2) has the storefront opt-in and a title band on its
  inner pages.
- A live site whose chrome has no storefront key (a site built before, or owner chrome) keeps
  rendering as before until the owner turns «شكل المتجر الجديد» on in «المحل». The switch is a
  draft: the live settings and every activation keep the old chrome until «انشر».
- A page that opens with the white card holding its name (the advanced Studio's new page before
  ADR-020) is named by the checklist; «حوّل كروت العناوين» gives it a title band in its draft.

Skipped unless MIZAN_SIMPLE_DB names a migrated database (see test_simple_publish_pg.py).
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_simple_menu_pg as base  # noqa: E402


def _walk(tree):
    yield tree
    for child in tree.get('children') or []:
        yield from _walk(child)


def _types(tree):
    out = []

    def walk(node):
        out.append(node.get('type'))
        for child in node.get('children') or []:
            walk(child)
    walk(tree)
    return out


OLD_PAGE = {'id': 'n_o1o1o1o1', 'type': 'section', 'settings': {'desktop': {}}, 'content': {}, 'children': [
    {'id': 'n_o1o1o1o2', 'type': 'columns', 'settings': {'desktop': {'columns': 1}}, 'content': {}, 'children': [
        {'id': 'n_o1o1o1o3', 'type': 'column', 'settings': {'desktop': {'background': 'card', 'rounded': True}},
         'content': {}, 'children': [
             {'id': 'n_o1o1o1o4', 'type': 'heading', 'settings': {'desktop': {'level': 1}},
              'content': {'ar': {'text': 'من نحن'}, 'en': {'text': 'About us'}}}]}]},
    {'id': 'n_o1o1o1o5', 'type': 'columns', 'settings': {'desktop': {'columns': 1}}, 'content': {}, 'children': [
        {'id': 'n_o1o1o1o6', 'type': 'column', 'settings': {'desktop': {}}, 'content': {}, 'children': [
            {'id': 'n_o1o1o1o7', 'type': 'text', 'settings': {'desktop': {}},
             'content': {'ar': {'html': 'إحنا محل شاي.'}, 'en': {'html': 'We sell tea.'}}}]}]}]}


class StorefrontAdoptionTests(base.LiveMenuTests):
    test_menu_draft_join_conflict_and_translations = None

    def _app(self):
        from app.platform.site.storefront.router import router as data_router
        app = super()._app()
        app.include_router(data_router)
        return app

    async def test_kit_sites_get_it_owner_chrome_opts_in_and_title_cards_become_bands(self):
        await self.build()
        settings = await self.settings()
        self.assertEqual(settings['storefront']['version'], 1)
        self.assertEqual((settings['header']['search_target'], settings['header']['surface']), ('/shop', 'dark'))
        pages = {p['slug']: p for p in (await self.ok('GET', '/site/pages'))['items']}
        shop = await self.ok('GET', f"/site/pages/{pages['shop']['id']}")
        self.assertIn('page_band', _types(shop['draft_tree']))
        self.assertEqual((await self.press()).status_code, 200)
        # The shop's categories for the storefront bar and footer (owner trial sf1): the published
        # categories holding a product the site shows, linked to the category page.
        cats = (await self.ok('GET', '/site/data/shop-categories'))['items']
        self.assertEqual([c['label'] for c in cats], ['مشروبات'])
        self.assertTrue(cats[0]['href'].startswith('/category/c/'))

        # The header search narrows the shop listing (either language's name, case-insensitive).
        from app.activities.general.modules.inventory.storefront import cards
        from app.framework.storefront_runtime import SourceContext
        from app.platform.tenancy.context import current_tenant_id
        token = current_tenant_id.set(self.tid)
        try:
            async with self.sm() as s:
                ctx = SourceContext(self.tid, 'ar', frozenset({'inventory'}), audience='public')
                found = {}
                for q in ('TEA', 'شا', 'قهوة', '%', None):
                    rows, number, pages = await cards.read_catalogue_page(s, ctx, 12, 1, query=q)
                    found[q] = (len(rows), pages)
        finally:
            current_tenant_id.reset(token)
        self.assertEqual(found, {'TEA': (1, 1), 'شا': (1, 1), 'قهوة': (0, 1), '%': (0, 1), None: (1, 1)})

        # A site whose chrome predates the storefront: the owner switches it off, publishes, and
        # the live settings carry no storefront key - what every site built before ADR-020 has.
        menu = await self.ok('GET', '/site/simple/menu')
        self.assertTrue(menu['shop']['storefront'])
        body = {'token': menu['token'], 'name': menu['shop']['name'], 'logo': None, 'show_name': False}
        off = await self.ok('PUT', '/site/simple/shop', {**body, 'storefront': False})
        self.assertFalse(off['shop']['storefront'])
        self.assertEqual((await self.press()).status_code, 200)
        live = await self.settings()
        self.assertNotIn('storefront', live)
        before = await self.themes()

        # «شكل المتجر الجديد» on: a draft; nothing public changes until «انشر».
        menu = await self.ok('GET', '/site/simple/menu')
        on = await self.ok('PUT', '/site/simple/shop', {**body, 'token': menu['token'], 'storefront': True})
        self.assertEqual(on['outcome'], 'draft')
        self.assertTrue(on['shop']['storefront'])
        self.assertEqual(await self.settings(), live)
        self.assertEqual(await self.themes(), before)
        # Leaving the switch out leaves the draft as it is.
        menu = await self.ok('GET', '/site/simple/menu')
        same = await self.ok('PUT', '/site/simple/shop', {**body, 'token': menu['token']})
        self.assertTrue(same['shop']['storefront'])

        # A page made in the advanced Studio before ADR-020 opens with the white title card.
        created = await self.ok('POST', '/site/pages', {'slug': 'about', 'titles': {'ar': 'من نحن', 'en': 'About us'},
                                                        'tree': OLD_PAGE})
        # An owner card that opens with its own heading, not the page's name, and holds the
        # sections under it (the proof site's «سياسات وريا», owner trial sf1).
        terms_tree = json.loads(json.dumps(OLD_PAGE, ensure_ascii=False).replace('n_o1o1o1', 'n_t2t2t2').replace('من نحن', 'شروط شاي وقهوة')
                                .replace('About us', 'Tea and coffee terms'))
        terms_tree['children'][0]['children'][0]['children'].append(
            {'id': 'n_t2t2t2t9', 'type': 'text', 'settings': {'desktop': {}},
             'content': {'ar': {'html': '<p>الاسترجاع خلال 14 يوم.</p>'}, 'en': {'html': '<p>Returns within 14 days.</p>'}}})
        terms = await self.ok('POST', '/site/pages', {'slug': 'terms', 'titles': {'ar': 'الشروط', 'en': 'Terms'},
                                                      'tree': terms_tree})
        view = await self.ok('GET', '/site/simple/publish')
        item = next(i for i in view['checklist'] if i['id'] == 'title_bands')
        self.assertEqual((item['ok'], item['count'], item['level']), (False, 2, 'can_wait'))
        self.assertIn({'id': terms['id'], 'titles': {'ar': 'الشروط', 'en': 'Terms'},
                       'heading': {'ar': 'شروط شاي وقهوة', 'en': 'Tea and coffee terms'}}, item['pages'])
        # One page from its own row.
        one = await self.ok('POST', '/site/simple/title-bands', {'state_token': view['state_token'], 'page_id': terms['id']})
        terms_page = await self.ok('GET', f"/site/pages/{terms['id']}")
        band = next(n for n in _walk(terms_page['draft_tree']) if n['type'] == 'page_band')
        self.assertEqual(band['content'], {'ar': {'title': 'شروط شاي وقهوة'}, 'en': {'title': 'Tea and coffee terms'}})
        self.assertIn('الاسترجاع خلال 14 يوم.', json.dumps(terms_page['draft_tree'], ensure_ascii=False))
        view = one
        item = next(i for i in view['checklist'] if i['id'] == 'title_bands')
        self.assertEqual(item['pages'], [{'id': created['id'], 'titles': {'ar': 'من نحن', 'en': 'About us'},
                                          'heading': {'ar': 'من نحن', 'en': 'About us'}}])
        self.assertEqual(item['fix'], {'kind': 'action', 'action': 'title_bands'})
        stale = await self.call('POST', '/site/simple/title-bands', {'state_token': '0' * 64})
        self.assertEqual(stale.status_code, 409)
        after = await self.ok('POST', '/site/simple/title-bands', {'state_token': view['state_token']})
        self.assertNotIn('title_bands', [i['id'] for i in after['checklist']])
        page = await self.ok('GET', f"/site/pages/{created['id']}")
        self.assertNotIn('n_o1o1o1o4', json.dumps(page['draft_tree']))
        self.assertEqual(_types(page['draft_tree']).count('page_band'), 1)
        self.assertIn('We sell tea.', json.dumps(page['draft_tree']))
        again = await self.call('POST', '/site/simple/title-bands', {'state_token': after['state_token']})
        self.assertEqual(again.status_code, 409)

        # «انشر»: the storefront and the band together; every activation gets the storefront.
        res = await self.press()
        self.assertEqual(res.status_code, 200, res.text)
        live = await self.settings()
        self.assertEqual(live['storefront']['version'], 1)
        self.assertEqual(live['storefront']['trust'][0]['icon'], 'Banknote')
        self.assertTrue(all(th.get('storefront', {}).get('version') == 1 for th in (await self.themes()).values()))


    async def test_an_untouched_kit_one_site_gets_it_on_a_rebuild_as_a_draft(self):
        """«حدّث من بياناتي» on a site the first kit built and nobody restyled: the kit's chrome is
        refreshed into the draft with the storefront; the public chrome waits for «انشر»."""
        from sqlalchemy import text

        from app.platform.site.simple import kit
        await self.build()
        self.assertEqual((await self.press()).status_code, 200)
        # Make it the site KIT_VERSION 1 left: no storefront, and the record's hash of that chrome.
        old = await self.settings()
        old.pop('storefront')
        async with self.engine.begin() as conn:
            await conn.execute(text("SET LOCAL app.tenant_id = '%s'" % self.tid))
            await conn.execute(text('UPDATE site_settings SET value = CAST(:v AS jsonb) WHERE tenant_id = :t'),
                               {'v': json.dumps(old), 't': self.tid})
            row = (await conn.execute(text("SELECT value FROM store_settings WHERE tenant_id = :t AND key = 'site_simple_studio_v0'"),
                                      {'t': self.tid})).scalar_one()
            record = json.loads(row)
            record.update({'kit_version': 1, 'chrome_hash': kit.settings_hash(old)})
            await conn.execute(text("UPDATE store_settings SET value = :v WHERE tenant_id = :t AND key = 'site_simple_studio_v0'"),
                               {'v': json.dumps(record), 't': self.tid})
        self.assertNotIn('storefront', await self.settings())
        self.assertFalse((await self.ok('GET', '/site/simple/menu'))['shop']['storefront'])

        out = await self.build()
        self.assertEqual(out['chrome'], {'action': 'refresh', 'draft': True})
        self.assertNotIn('storefront', await self.settings())
        self.assertTrue((await self.ok('GET', '/site/simple/menu'))['shop']['storefront'])
        self.assertEqual((await self.press()).status_code, 200)
        self.assertEqual((await self.settings())['storefront']['version'], 1)


if __name__ == '__main__':
    unittest.main()
