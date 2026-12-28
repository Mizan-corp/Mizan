"""The products, categories and services an owner chose for a section (a `pick` binding, ADR-021 D19), on a
workspace that publishes more of them than one read returns (24): every chosen one is found, in the owner's
order, and one that is not published stays out.

Skipped unless MIZAN_SIMPLE_DB names a migrated database.
"""
import json
import os
import sys
import unittest
import uuid
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DB_URL = os.environ.get('MIZAN_SIMPLE_DB', '')
MANY = 30


@unittest.skipUnless(DB_URL, 'MIZAN_SIMPLE_DB not set to a migrated Postgres')
class PickedRecordsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.models.registry import load_all_models

        load_all_models()
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.activities.general.modules.helpdesk.models import HelpdeskOffering
        from app.activities.general.modules.helpdesk.storefront import provider as services
        from app.activities.general.modules.inventory.models.product import Category, Product
        from app.activities.general.modules.inventory.storefront import provider as inventory
        from app.platform.tenancy.context import install_tenancy_events
        from app.platform.tenancy.models import Tenant

        install_tenancy_events()
        self.engine = create_async_engine(DB_URL)
        self.sm = async_sessionmaker(self.engine, expire_on_commit=False)
        self.tid = t = uuid.uuid4()
        # In id order, which is the order a read of "the first 24" follows.
        self.ids = {k: sorted((uuid.uuid4() for _ in range(MANY + 1)), key=lambda i: i.bytes)
                    for k in ('products', 'categories', 'services')}
        published = {k: [str(i) for i in v[:-1]] for k, v in self.ids.items()}
        async with self.sm() as s:
            s.add(Tenant(id=t, name='Picks', slug='picks-' + uuid.uuid4().hex[:8], active_modules=['inventory', 'helpdesk', 'website']))
            await s.flush()
            s.add_all([Category(id=i, tenant_id=t, name=f'قسم {n}') for n, i in enumerate(self.ids['categories'])])
            s.add_all([HelpdeskOffering(id=i, tenant_id=t, name=f'خدمة {n}', starting_amount=50, currency='EGP') for n, i in enumerate(self.ids['services'])])
            await s.flush()
            s.add_all([Product(id=i, tenant_id=t, name=f'منتج {n}', retail_price=10, category_id=self.ids['categories'][0])
                       for n, i in enumerate(self.ids['products'])])
            await s.flush()
            for key, value in (
                    (inventory.SETTING_KEY, {'schema': inventory.SCHEMA, 'products': published['products'], 'categories': published['categories']}),
                    (services.SETTING_KEY, {'schema': services.SCHEMA, 'offerings': published['services']})):
                await s.execute(text('INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :k, :v)'),
                                {'t': t, 'k': key, 'v': json.dumps(value)})
            await s.commit()

    async def asyncTearDown(self):
        from sqlalchemy import text

        async with self.engine.begin() as conn:
            for table in ('store_settings', 'products', 'categories', 'helpdesk_offerings'):
                await conn.execute(text(f'DELETE FROM {table} WHERE tenant_id = :t'), {'t': self.tid})
            await conn.execute(text('DELETE FROM tenants WHERE id = :t'), {'t': self.tid})
        await self.engine.dispose()

    async def test_every_chosen_record_is_found(self):
        from app.framework.storefront_runtime import SourceContext
        from app.platform.site.assemble import resolve_data
        from app.platform.site.storefront.registry import collection_registry
        from app.platform.tenancy.context import bind_tenant, current_tenant_id

        sources = {'products': 'inventory.products', 'categories': 'inventory.categories', 'services': 'helpdesk.services'}
        # The last one published, the first, one in the middle, and one that isn't published.
        chosen = {k: [str(self.ids[k][n]) for n in (MANY - 1, 0, 14, MANY)] for k in sources}
        sections = [{'id': k, 'data': {'items': {'source': source, 'mode': 'pick', 'ids': chosen[k]}}} for k, source in sources.items()]
        async with self.sm() as s:
            await bind_tenant(s, self.tid)
            try:
                context = SourceContext(self.tid, 'ar', frozenset({'inventory', 'helpdesk', 'website'}), audience='public')
                out = await resolve_data(collection_registry(s), context, sections)
            finally:
                current_tenant_id.set(None)
        for k in sources:
            with self.subTest(source=k):
                self.assertEqual([r['key'] for r in out[k]['items']], chosen[k][:3])


if __name__ == '__main__':
    unittest.main()
