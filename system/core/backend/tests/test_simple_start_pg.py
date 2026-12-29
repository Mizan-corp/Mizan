"""What the site wizard starts from, against a real migrated Postgres: the shop's name as its papers
write it (its settings, else its workspace's own), and only the activities open for sign-up plus the
shop's own. Skipped unless MIZAN_SIMPLE_DB names a migrated database (see test_simple_publish_pg.py).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_simple_menu_pg as base


class StartTests(base.LiveMenuTests):
    test_menu_draft_join_conflict_and_translations = None

    async def start(self, *, activity=None, **typed):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            if activity:
                await conn.execute(text('UPDATE tenants SET sector = :a WHERE id = :t'), {'a': activity, 't': self.tid})
            for key, value in typed.items():
                await conn.execute(text('INSERT INTO store_settings (id, tenant_id, key, value)'
                                        ' VALUES (gen_random_uuid(), :t, :k, :v)'), {'t': self.tid, 'k': key, 'v': value})
        return await self.ok('GET', '/site/simple/state')

    async def test_the_names_come_from_the_shop(self):
        name = (await self.start())['prefill']['name']
        self.assertEqual(name, {'ar': 'Simple menu', 'en': 'Simple menu'}, 'nothing typed: the workspace\'s own')
        name = (await self.start(store_name='شاي وقهوة'))['prefill']['name']
        self.assertEqual(name, {'ar': 'شاي وقهوة', 'en': 'شاي وقهوة'})
        name = (await self.start(company_name_en='Tea and coffee'))['prefill']['name']
        self.assertEqual(name, {'ar': 'شاي وقهوة', 'en': 'Tea and coffee'})

    async def test_only_the_activities_open_for_sign_up_and_the_shops_own(self):
        from app.catalog.sectors import OFFERED, SECTORS

        closed = next(a for a in SECTORS if a not in OFFERED)
        self.assertEqual((await self.start(activity=OFFERED[0]))['activities'], sorted({*OFFERED, 'general'}))
        self.assertIn(closed, (await self.start(activity=closed))['activities'])
