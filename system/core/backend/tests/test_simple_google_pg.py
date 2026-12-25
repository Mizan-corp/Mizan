"""«يظهر في جوجل» against a real migrated Postgres (the offline version is test_simple_google.py).

A site built by the kit and published once is live and hidden: no activation carries the switch.
Turned on, it waits as a draft (visitors' settings and every activation unchanged) until «انشر»
puts it into every public activation, which is where the public site reads it
(website_api/routers/public_robots.py). Turned off again, the next «انشر» takes it out.

Skipped unless MIZAN_SIMPLE_DB names a migrated database (see test_simple_publish_pg.py).
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_simple_menu_pg as live  # noqa: E402

DB_URL = live.DB_URL


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class LiveGoogleTests(unittest.IsolatedAsyncioTestCase):
    # The same workspace, app and helpers as the menu's real-SQL test, without its test (a
    # module-level name for that class would make the runner collect it here a second time).
    _menu = vars(live.LiveMenuTests)
    asyncSetUp, asyncTearDown, _app = _menu['asyncSetUp'], _menu['asyncTearDown'], _menu['_app']
    call, ok, settings, themes = _menu['call'], _menu['ok'], _menu['settings'], _menu['themes']
    build, press = _menu['build'], _menu['press']

    async def google(self):
        view = await self.ok('GET', '/site/simple/publish')
        return next(i for i in view['checklist'] if i['id'] == 'google'), view['state_token']

    async def test_the_switch_waits_for_publish_then_reaches_every_activation(self):
        await self.build()
        self.assertEqual((await self.press()).status_code, 200)
        themes = await self.themes()
        self.assertTrue(themes)
        self.assertTrue(all('seo' not in th for th in themes.values()), themes)
        item, token = await self.google()
        self.assertEqual((item['ok'], item['on'], item['draft']), (True, False, False))

        live_settings = await self.settings()
        view = await self.ok('PUT', '/site/simple/google', {'state_token': token, 'on': True})
        item = next(i for i in view['checklist'] if i['id'] == 'google')
        self.assertEqual((item['on'], item['draft']), (True, True))
        self.assertTrue(view['chrome']['pending'])
        self.assertEqual(await self.settings(), live_settings)
        self.assertEqual(await self.themes(), themes)
        stale = await self.call('PUT', '/site/simple/google', {'state_token': token, 'on': False})
        self.assertEqual(stale.status_code, 409)

        res = await self.press()
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual((await self.settings())['seo'], {'index': True})
        self.assertTrue(all(th.get('seo') == {'index': True} for th in (await self.themes()).values()))
        item, token = await self.google()
        self.assertEqual((item['on'], item['draft']), (True, False))

        # The kit rebuilding the header and footer keeps it.
        await self.build()
        self.assertEqual((await self.settings())['seo'], {'index': True})

        await self.ok('PUT', '/site/simple/google', {'state_token': (await self.google())[1], 'on': False})
        self.assertEqual((await self.press()).status_code, 200)
        self.assertNotIn('seo', await self.settings())
        self.assertTrue(all('seo' not in th for th in (await self.themes()).values()))


if __name__ == '__main__':
    unittest.main()
