"""Offline tests for the inventory website catalogue selection save
(app/activities/general/modules/inventory/storefront/router.py).

The panel's save used to fail the whole request when the stored selection held a
record the catalogue no longer offers (deactivated or deleted). The panel only
lists active products, so the owner could neither see nor uncheck those records,
and every save re-sent them. A save now keeps the records that still resolve,
drops the rest, and returns what it dropped so the panel can show it.
"""

import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.registry import load_all_models

load_all_models()

from app.platform.tenancy.context import current_tenant_id

from app.activities.general.modules.inventory.storefront import router as rtr

LIVE_PRODUCT = UUID('11111111-1111-4111-8111-111111111111')
GONE_PRODUCT = UUID('22222222-2222-4222-8222-222222222222')
LIVE_CATEGORY = UUID('33333333-3333-4333-8333-333333333333')
GONE_CATEGORY = UUID('44444444-4444-4444-8444-444444444444')


def _stored(products=(), categories=()):
    return json.dumps({'schema': rtr.SCHEMA, 'products': [str(x) for x in products],
                       'categories': [str(x) for x in categories]})


def _db(stored_raw, product_ids=(), category_ids=(), subcategory_ids=()):
    """AsyncMock db: scalar() returns the settings row; execute() answers the
    tenant lock, the product-id lookup and the category-id lookup by the table
    the query names, so the order the endpoint skips empty kinds in does not
    matter."""
    db = AsyncMock()
    row = MagicMock(value=stored_raw) if stored_raw is not None else None
    db.scalar.return_value = row

    def execute(query):
        sql = str(query).lower()
        result = MagicMock()
        if 'products' in sql:
            result.scalars.return_value = list(product_ids)
        elif 'subcategories' in sql:
            result.scalars.return_value = list(subcategory_ids)
        elif 'categories' in sql:
            result.scalars.return_value = list(category_ids)
        else:
            result.scalars.return_value = []
        return result

    db.execute.side_effect = execute
    return db, row


class CatalogSelectionSaveTests(unittest.IsolatedAsyncioTestCase):
    async def _save(self, db, products, categories):
        tid = uuid4()
        token = current_tenant_id.set(tid)
        import app.activities.general.modules.inventory.storefront.router as _r
        original = _r.get_active_modules
        _r.get_active_modules = AsyncMock(return_value={'inventory'})
        try:
            data = rtr.PublicationIn(expected_token=rtr.token(db.scalar.return_value.value
                                                             if db.scalar.return_value else None),
                                     products=list(products), categories=list(categories))
            return await rtr.put_publication(data, db)
        finally:
            _r.get_active_modules = original
            current_tenant_id.reset(token)

    async def test_gone_product_is_dropped_and_the_rest_saved(self):
        """A deactivated product in the payload no longer fails the save."""
        db, row = _db(_stored(), product_ids=[LIVE_PRODUCT])
        out = await self._save(db, [LIVE_PRODUCT, GONE_PRODUCT], [])
        self.assertEqual(out['value']['products'], [str(LIVE_PRODUCT)])
        self.assertEqual(out['dropped'], {'products': [str(GONE_PRODUCT)]})
        written = json.loads(row.value)
        self.assertEqual(written['products'], [str(LIVE_PRODUCT)])
        db.commit.assert_awaited()

    async def test_gone_category_is_dropped_too(self):
        db, row = _db(_stored(), category_ids=[LIVE_CATEGORY])
        out = await self._save(db, [], [LIVE_CATEGORY, GONE_CATEGORY])
        self.assertEqual(out['value']['categories'], [str(LIVE_CATEGORY)])
        self.assertEqual(out['dropped'], {'categories': [str(GONE_CATEGORY)]})
        self.assertEqual(json.loads(row.value)['categories'], [str(LIVE_CATEGORY)])

    async def test_everything_stale_saves_an_empty_selection(self):
        """The owner can clear a selection the catalogue no longer offers."""
        db, row = _db(_stored(), product_ids=[], category_ids=[])
        out = await self._save(db, [GONE_PRODUCT], [GONE_CATEGORY])
        self.assertEqual(out['value'], {'products': [], 'categories': []})
        self.assertEqual(out['dropped'], {'products': [str(GONE_PRODUCT)],
                                          'categories': [str(GONE_CATEGORY)]})
        self.assertEqual(json.loads(row.value)['products'], [])
        db.commit.assert_awaited()

    async def test_clean_selection_reports_nothing_dropped(self):
        db, _row = _db(_stored(), product_ids=[LIVE_PRODUCT], category_ids=[LIVE_CATEGORY])
        out = await self._save(db, [LIVE_PRODUCT], [LIVE_CATEGORY])
        self.assertEqual(out['dropped'], {})
        self.assertEqual(out['value']['products'], [str(LIVE_PRODUCT)])

    async def test_a_subcategory_can_be_published_like_a_category(self):
        """A subcategory has its own category page, so the selection keeps it."""
        sub = UUID('55555555-5555-4555-8555-555555555555')
        db, row = _db(_stored(), category_ids=[LIVE_CATEGORY], subcategory_ids=[sub])
        out = await self._save(db, [], [LIVE_CATEGORY, sub, GONE_CATEGORY])
        self.assertEqual(out['value']['categories'], [str(LIVE_CATEGORY), str(sub)])
        self.assertEqual(out['dropped'], {'categories': [str(GONE_CATEGORY)]})
        self.assertEqual(json.loads(row.value)['categories'], [str(LIVE_CATEGORY), str(sub)])

    async def test_stale_token_still_refused_without_writing(self):
        stored = _stored()
        db, row = _db(stored, product_ids=[LIVE_PRODUCT])
        tid = uuid4()
        token = current_tenant_id.set(tid)
        import app.activities.general.modules.inventory.storefront.router as _r
        original = _r.get_active_modules
        _r.get_active_modules = AsyncMock(return_value={'inventory'})
        try:
            from fastapi import HTTPException
            with self.assertRaises(HTTPException) as ctx:
                await rtr.put_publication(
                    rtr.PublicationIn(expected_token='stale', products=[LIVE_PRODUCT],
                                      categories=[]), db)
            self.assertEqual(ctx.exception.status_code, 409)
            self.assertEqual(row.value, stored)
            db.commit.assert_not_awaited()
        finally:
            _r.get_active_modules = original
            current_tenant_id.reset(token)


class CategoryChoicesTests(unittest.IsolatedAsyncioTestCase):
    """The Data panel and the category picker list subcategories too, each right under its
    parent and named after it, since two parents may share a child's name. Each carries its
    English name (#510) so the panels can show it in English mode (E1-06b); a subcategory's
    reads "Parent › Child" in English only when both have one."""

    async def test_subcategories_follow_their_parent(self):
        tools, mice = UUID('66666666-6666-4666-8666-666666666666'), UUID('77777777-7777-4777-8777-777777777777')
        wired, pads = UUID('88888888-8888-4888-8888-888888888888'), UUID('99999999-9999-4999-8999-999999999999')
        db = AsyncMock()
        result = MagicMock()
        result.all.return_value = [(wired, 'سلكي', mice, 'Wired'), (pads, 'لوحات', mice, None)]
        db.execute.return_value = result
        items, truncated = await rtr.category_choices(db, uuid4(), [(mice, 'ماوس', 'Mice'), (tools, 'أدوات', '')])
        self.assertFalse(truncated)
        self.assertEqual(items, [
            {'id': str(mice), 'name': 'ماوس', 'name_en': 'Mice'},
            {'id': str(wired), 'name': 'ماوس › سلكي', 'name_en': 'Mice › Wired', 'parent_id': str(mice)},
            {'id': str(pads), 'name': 'ماوس › لوحات', 'name_en': None, 'parent_id': str(mice)},
            {'id': str(tools), 'name': 'أدوات', 'name_en': None},
        ])
        self.assertIn('subcategories.name_en', str(db.execute.call_args.args[0]))
        self.assertIn('subcategories.tenant_id', str(db.execute.call_args.args[0]))
