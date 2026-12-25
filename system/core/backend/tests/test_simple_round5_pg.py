"""Owner trial round 5 against a real migrated Postgres: «المحل», «زي القائمة», one main heading.

A workspace built by the kit, published once, is live. Then:
- the kit's page bottom follows its menu («زي القائمة» on), and a page that joins the menu on a
  rebuild joins the page bottom too, in the draft;
- «المحل» saves the name per language, the logo and «show the name» as a draft: the live settings
  and every public activation keep the old header until «انشر», then all of them have the new one;
- switching «زي القائمة» off keeps the page bottom as it showed;
- a home page with a title card above its hero is named by the checklist, and «احذف العنوان
  المكرر» takes the card out of the draft (snapshotted first); after «انشر» the home has one h1.

Skipped unless MIZAN_SIMPLE_DB names a migrated database (see test_simple_publish_pg.py).
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_simple_menu_pg as base  # noqa: E402


class RoundFiveTests(base.LiveMenuTests):
    test_menu_draft_join_conflict_and_translations = None

    async def test_shop_card_footer_follows_and_one_main_heading(self):
        await self.build()
        menu = await self.ok('GET', '/site/simple/menu')
        self.assertTrue(menu['footer']['follows'])
        self.assertEqual([x['href'] for x in menu['footer']['links']], ['/policies'])
        self.assertEqual(menu['shop'], {'name': {'ar': 'شاي وقهوة', 'en': 'Tea and coffee'}, 'logo': None, 'show_name': False,
                                        'storefront': True, 'google': False})
        settings = await self.settings()
        self.assertEqual([x['href'] for x in settings['footer']['links']], ['/', '/shop', '/contact', '/policies'])
        self.assertEqual((await self.press()).status_code, 200)

        # A rebuild with repair tracking on the live site: the kit's own header and footer are
        # refreshed into the draft, still following the menu, with repair tracking among the page
        # bottom's own links; the live settings wait for «انشر».
        live = await self.settings()
        out = await self.build({'products': True, 'services': False, 'track': True, 'accounts': False})
        self.assertEqual(out['chrome']['action'], 'refresh')
        self.assertEqual(await self.settings(), live)
        menu = await self.ok('GET', '/site/simple/menu')
        self.assertTrue(menu['draft'] and menu['footer']['follows'])
        self.assertEqual([x['href'] for x in menu['footer']['links']], ['/policies', '/track'])

        # «المحل»: the English name, a logo, the name next to it.
        before = await self.themes()
        logo = '/uploads/site/tea-logo.png'
        shop = await self.ok('PUT', '/site/simple/shop', {'token': menu['token'], 'name': {'ar': 'شاي وقهوة', 'en': 'Tea & Coffee'},
                                                         'logo': logo, 'show_name': True})
        self.assertEqual(shop['outcome'], 'draft')
        self.assertEqual(shop['shop'], {'name': {'ar': 'شاي وقهوة', 'en': 'Tea & Coffee'}, 'logo': logo, 'show_name': True,
                                        'storefront': True, 'google': False})
        self.assertEqual(await self.settings(), live)
        self.assertEqual(await self.themes(), before)
        stale = await self.call('PUT', '/site/simple/shop', {'token': menu['token'], 'name': {'ar': 'x'}, 'logo': None, 'show_name': False})
        self.assertEqual(stale.status_code, 409)
        state = await self.ok('GET', '/site/simple/state')
        self.assertEqual(state['answers']['name'], {'ar': 'شاي وقهوة', 'en': 'Tea & Coffee'})
        self.assertEqual(state['answers']['logo'], {'kind': 'upload', 'url': logo})

        # The owner's home page gets a title card above its hero (as a page made in the advanced
        # Studio has): two main headings, named by the checklist.
        pages = {p['slug']: p for p in (await self.ok('GET', '/site/pages'))['items']}
        home = await self.ok('GET', f"/site/pages/{pages['home']['id']}")
        tree = home['draft_tree']
        tree['children'].insert(0, {'id': 'n_t1t1t1t1', 'type': 'columns', 'settings': {'desktop': {'columns': 1}}, 'content': {},
                                    'children': [{'id': 'n_t1t1t1t2', 'type': 'column', 'settings': {'desktop': {'background': 'card'}},
                                                  'content': {}, 'children': [
                                                      {'id': 'n_t1t1t1t3', 'type': 'heading', 'settings': {'desktop': {'level': 1}},
                                                       'content': {'ar': {'text': 'الرئيسية'}, 'en': {'text': 'Home'}}}]}]})
        await self.ok('PUT', f"/site/pages/{pages['home']['id']}/draft", {'tree': tree})
        view = await self.ok('GET', '/site/simple/publish')
        item = next(i for i in view['checklist'] if i['id'] == 'home_title')
        self.assertEqual((item['ok'], item['count'], item['title']), (False, 2, {'ar': 'الرئيسية', 'en': 'Home'}))
        self.assertEqual(item['fix'], {'kind': 'action', 'action': 'home_title', 'node_id': 'n_t1t1t1t3'})
        wrong = await self.call('POST', '/site/simple/home-title', {'state_token': view['state_token'], 'node_id': 'n_other000'})
        self.assertEqual(wrong.status_code, 409)
        after = await self.ok('POST', '/site/simple/home-title', {'state_token': view['state_token'], 'node_id': 'n_t1t1t1t3'})
        self.assertNotIn('home_title', [i['id'] for i in after['checklist']])
        home = await self.ok('GET', f"/site/pages/{pages['home']['id']}")
        self.assertNotIn('n_t1t1t1t1', json.dumps(home['draft_tree']))

        # «زي القائمة» off: the page bottom keeps what it showed, as its own list.
        menu = await self.ok('GET', '/site/simple/menu')
        shown = [x['href'] for x in menu['header']['links']] + [x['href'] for x in menu['footer']['links']]
        body = {'token': menu['token'], 'header': {'links': menu['header']['links'], 'bar_links': menu['header']['bar_links']},
                'footer': {'lines': menu['footer']['lines'], 'groups': [], 'follows': False,
                           'links': menu['header']['links'] + menu['footer']['links']},
                'parked': menu['parked']}
        off = await self.ok('PUT', '/site/simple/menu', body)
        self.assertFalse(off['footer']['follows'])
        self.assertEqual([x['href'] for x in off['footer']['links']], shown)

        # «انشر»: the pages, the menu and the shop together; every activation gets the new header.
        res = await self.press()
        self.assertEqual(res.status_code, 200, res.text)
        live = await self.settings()
        self.assertEqual((live['header']['brand'], live['header'].get('brand_labels'), live['header']['logo'],
                          live['header'].get('show_brand_with_logo')), ('شاي وقهوة', {'en': 'Tea & Coffee'}, logo, True))
        self.assertTrue(all(th['header'].get('logo') == logo for th in (await self.themes()).values()))
        home = await self.ok('GET', f"/site/pages/{pages['home']['id']}")
        from app.platform.site.simple.titles import main_headings
        self.assertEqual(len(main_headings(home['published_tree'])), 1)


if __name__ == '__main__':
    unittest.main()
