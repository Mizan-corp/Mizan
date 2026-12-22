"""The product notice's way on to a category (proof run, 22 Dec 2026).

When the owner switches «يظهر في الموقع» off, the product's address answers the styled 404.
That notice may offer the product's category page, and nothing else about the product: the
answer is a category id the catalogue selection still publishes under a recorded v4 policy
(the subcategory first), found with the forward resolver's own address rules over the
workspace's active products. Real models and SQLAlchemy statements over a mocked session.
"""
import json
import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models

load_all_models()
from app.activities.general.modules.inventory.storefront import cards as c
from app.activities.general.modules.inventory.storefront import provider as p
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.platform.tenancy.context import current_tenant_id

A = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
MOUSE = uuid.UUID('b2c075bd-43bd-5924-a645-d53079717d60')
OTHER = uuid.UUID('c3d186ce-54ce-4a35-b756-e64180828e71')
CAT = uuid.UUID('d4e297df-65df-4b46-8867-f75291939f82')
SUB = uuid.UUID('e5f3a8e0-76e0-4c57-9978-0863a2a4a093')
UNPUBLISHED = uuid.UUID('f604b9f1-87f1-4d68-8a89-1974b3b5b1a4')


def policy(schema=c.SCHEMA_V4, products=()):
    value = {'schema': schema, 'products': [str(x) for x in products], 'show_price': False,
             'show_image': False, 'currency': None}
    if schema == c.SCHEMA_V4:
        value['show_description'] = False
    return json.dumps(value)


def publication(categories, products=()):
    return json.dumps({'schema': p.SCHEMA, 'products': [str(x) for x in products],
                       'categories': [str(x) for x in categories]})


def product(pid, name, slug=None, category=None, subcategory=None):
    return SimpleNamespace(id=pid, name=name, slug=slug, category_id=category, subcategory_id=subcategory)


class HiddenProductCategoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.token = current_tenant_id.set(A)
        self.ctx = SourceContext(A, 'ar', frozenset({'inventory'}), audience='public')

    async def asyncTearDown(self):
        current_tenant_id.reset(self.token)

    def db(self, rows, published=(CAT, SUB), recorded=None):
        db = AsyncMock()
        db.scalar.side_effect = [recorded if recorded is not None else policy(), publication(published)]
        result = MagicMock()
        result.all.return_value = list(rows)
        db.execute.return_value = result
        return db

    async def category(self, slug, rows, **kw):
        db = self.db(rows, **kw)
        return await c.hidden_route_item_category(db, self.ctx, slug), db

    async def test_a_hidden_product_leads_to_its_published_category(self):
        # The proof run: the mouse was switched off, so it is in neither selection any more.
        answer, _ = await self.category('logitech-m90', [product(MOUSE, 'ماوس لوجيتك M90', slug='logitech-m90',
                                                                 category=CAT)])
        self.assertEqual(answer, str(CAT))

    async def test_the_subcategory_comes_first_when_it_is_published(self):
        answer, _ = await self.category('logitech-m90', [product(MOUSE, 'ماوس', slug='logitech-m90',
                                                                 category=CAT, subcategory=SUB)])
        self.assertEqual(answer, str(SUB))
        answer, _ = await self.category('logitech-m90', [product(MOUSE, 'ماوس', slug='logitech-m90',
                                                                 category=CAT, subcategory=SUB)],
                                        published=(CAT,))
        self.assertEqual(answer, str(CAT))

    async def test_a_category_that_is_not_on_the_site_is_never_named(self):
        answer, _ = await self.category('logitech-m90', [product(MOUSE, 'ماوس', slug='logitech-m90',
                                                                 category=UNPUBLISHED)])
        self.assertIsNone(answer)
        answer, _ = await self.category('logitech-m90', [product(MOUSE, 'ماوس', slug='logitech-m90')])
        self.assertIsNone(answer)

    async def test_the_name_address_of_a_product_without_one_of_its_own(self):
        answer, _ = await self.category('ماوس-لوجيتك-m90', [product(MOUSE, 'ماوس لوجيتك M90', category=CAT)])
        self.assertEqual(answer, str(CAT))
        # A product that has an address of its own no longer answers on its name.
        answer, _ = await self.category('ماوس-لوجيتك-m90', [product(MOUSE, 'ماوس لوجيتك M90', slug='m90',
                                                                    category=CAT)])
        self.assertIsNone(answer)

    async def test_an_address_two_products_could_mean_names_nothing(self):
        answer, _ = await self.category('mouse', [product(MOUSE, 'Mouse', category=CAT),
                                                  product(OTHER, 'mouse', category=SUB)])
        self.assertIsNone(answer)
        # A stored slug wins over a name, as in the forward resolver.
        answer, _ = await self.category('mouse', [product(MOUSE, 'Mouse', category=CAT),
                                                  product(OTHER, 'Other', slug='mouse', category=SUB)])
        self.assertEqual(answer, str(SUB))

    async def test_nothing_without_a_v4_policy_or_a_published_category(self):
        rows = [product(MOUSE, 'ماوس', slug='m90', category=CAT)]
        db = self.db(rows, recorded=policy(schema=c.SCHEMA_V3))
        self.assertIsNone(await c.hidden_route_item_category(db, self.ctx, 'm90'))
        db.execute.assert_not_awaited()
        db = AsyncMock()
        db.scalar.side_effect = [None]
        self.assertIsNone(await c.hidden_route_item_category(db, self.ctx, 'm90'))
        answer, db = await self.category('m90', rows, published=())
        self.assertIsNone(answer)
        db.execute.assert_not_awaited()

    async def test_an_address_with_no_letters_reads_nothing(self):
        db = self.db([])
        self.assertIsNone(await c.hidden_route_item_category(db, self.ctx, '---'))
        db.scalar.assert_not_awaited()

    async def test_the_read_is_tenant_scoped_active_only_and_bounded(self):
        _, db = await self.category('logitech-m90', [])
        stmt = db.execute.await_args.args[0]
        sql = str(stmt.compile(compile_kwargs={'literal_binds': True}))
        self.assertIn('products.tenant_id', sql)
        self.assertIn(A.hex, sql.replace('-', ''))
        self.assertIn('products.is_active IS true', sql)
        self.assertIn('LIMIT 200', sql)
        # Only the address columns and the two category columns: no price, image or description.
        selected = {col.name for col in stmt.selected_columns}
        self.assertEqual(selected, {'id', 'name', 'slug', 'category_id', 'subcategory_id'})
        # The visitor's address can only bring letters, digits and dashes into the LIKE pattern.
        self.assertIn("'%logitech%m90%'", sql)

    async def test_wrong_tenant_or_module_fails_closed(self):
        other = SourceContext(uuid.uuid4(), 'ar', frozenset({'inventory'}), audience='public')
        with self.assertRaises(SourceUnavailable):
            await c.hidden_route_item_category(AsyncMock(), other, 'm90')
        off = SourceContext(A, 'ar', frozenset(), audience='public')
        with self.assertRaises(SourceUnavailable):
            await c.hidden_route_item_category(AsyncMock(), off, 'm90')


if __name__ == '__main__':
    unittest.main()
