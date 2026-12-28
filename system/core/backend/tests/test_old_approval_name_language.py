"""An approval saved before the localized name existed still covers that name.

Decision (main, 2026-12-09 12:20 EET): an existing website approval covers
`products.name_en` and `helpdesk_offerings.name_en`, because a localized name is
the same name field in a second language, not a new data category. Serving it
needs no fresh opt-in, and nothing else rides along: the readers select the name
columns only, and every optional display field stays refused until it has its
own named opt-in. Recorded in docs/studio-consent-scope-v4-name-languages.md and
docs/helpdesk-consent-scope-v1.md.

The fixture is synthetic. Each recorded consent row is exactly the JSON the
writer produced before the localized name column existed, so no key in it could
carry a language choice, and the session is mocked: no tenant is read and no
business record is consented. Real models and real SQLAlchemy statements over
that mocked session; not a live database integration.
"""
import json
import os
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models
load_all_models()
from app.activities.general.modules.inventory.storefront import cards as c
from app.activities.general.modules.helpdesk.storefront import provider as prov
from app.framework.storefront_collections import CollectionRuntime
from app.framework.storefront_runtime import SourceContext
from app.platform.tenancy.context import current_tenant_id

A = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
P1 = uuid.UUID('b2c075bd-43bd-5924-a645-d53079717d60')
NAME_AR = 'شاشة'
NAME_EN = 'Screen'
# The catalogue selection is the site's one product gate, so every product read
# takes this second settings row after the card policy.
from app.activities.general.modules.inventory.storefront import provider as inventory_provider
CATALOGUE = json.dumps({'schema': inventory_provider.SCHEMA, 'products': [str(P1)], 'categories': []})

# Every wording the card writer could have stamped before products.name_en
# existed. v4 is the newest of them, so a row saved under any of these predates
# the localized name column.
INVENTORY_SCHEMAS = (c.SCHEMA, c.SCHEMA_V1, c.SCHEMA_V2, c.SCHEMA_V3, c.SCHEMA_V4)
NAME_COLUMNS = {'id', 'name', 'name_en'}


def inventory_approval_before_name_en(schema):
    """The card consent row exactly as the writer saved it before name_en."""
    value = {'schema': schema, 'products': [str(P1)], 'show_price': False,
             'show_image': False, 'currency': None}
    if schema == c.SCHEMA_V4:
        value['show_description'] = False
    return json.dumps(value)


def helpdesk_approval_before_name_en():
    """The v0 services consent row exactly as the writer saved it before name_en."""
    return json.dumps({'schema': prov.SCHEMA, 'offerings': [str(A)]})


def first_row(*values):
    r = MagicMock()
    r.first.return_value = values
    return r


def all_rows(*rows_):
    r = MagicMock()
    r.all.return_value = list(rows_)
    return r


def selected(stmt):
    return {col.name for col in stmt.selected_columns}


class InventoryOldApprovalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t = current_tenant_id.set(A)
        self.en = SourceContext(A, 'en', frozenset({'inventory'}))
        self.ar = SourceContext(A, 'ar', frozenset({'inventory'}))

    async def asyncTearDown(self):
        current_tenant_id.reset(self.t)

    def test_the_old_rows_carry_no_language_key(self):
        # The fixture's whole point: nothing in the recorded row could have said
        # "yes to the English name", so serving it cannot come from the row.
        for schema in INVENTORY_SCHEMAS:
            keys = set(json.loads(inventory_approval_before_name_en(schema)))
            expected = {'schema', 'products', 'show_price', 'show_image', 'currency'}
            if schema == c.SCHEMA_V4:
                expected.add('show_description')
            self.assertEqual(keys, expected, schema)
            self.assertNotIn('name_en', keys, schema)
            self.assertNotIn('show_name_en', keys, schema)

    async def test_a_card_approved_before_the_localized_name_shows_it_now(self):
        for schema in INVENTORY_SCHEMAS:
            recorded = inventory_approval_before_name_en(schema)
            db = AsyncMock()
            db.scalar = AsyncMock(side_effect=[recorded, CATALOGUE, recorded, CATALOGUE])
            db.execute = AsyncMock(side_effect=[
                all_rows((P1, NAME_AR, NAME_EN)), all_rows((P1, NAME_AR, NAME_EN))])
            en = await c.read_cards(db, self.en, 6)
            ar = await c.read_cards(db, self.ar, 6)
            self.assertEqual(en[0]['name'], NAME_EN, schema)
            self.assertEqual(ar[0]['name'], NAME_AR, schema)
            # Only the name columns were selected: no optional field came along.
            self.assertEqual(selected(db.execute.call_args.args[0]), NAME_COLUMNS, schema)

    async def test_a_url_selected_record_approved_before_the_localized_name_shows_it_now(self):
        recorded = inventory_approval_before_name_en(c.SCHEMA_V4)
        en = SourceContext(A, 'en', frozenset({'inventory'}), route_item=str(P1))
        ar = SourceContext(A, 'ar', frozenset({'inventory'}), route_item=str(P1))
        db = AsyncMock()
        db.scalar = AsyncMock(side_effect=[recorded, CATALOGUE, recorded, CATALOGUE])
        db.execute = AsyncMock(side_effect=[
            first_row(P1, NAME_AR, NAME_EN), first_row(P1, NAME_AR, NAME_EN)])
        item_en = await c.read_route_item(db, en, str(P1), ('name',))
        item_ar = await c.read_route_item(db, ar, str(P1), ('name',))
        self.assertEqual(item_en['name'], NAME_EN)
        self.assertEqual(item_ar['name'], NAME_AR)
        self.assertEqual(selected(db.execute.call_args.args[0]), NAME_COLUMNS)

    async def test_no_other_new_field_rides_along_under_the_old_approval(self):
        # The widest field request a binding can make, against a row recorded
        # before the localized name: the name resolves, every optional field
        # stays refused, and none of their columns is even selected.
        db = AsyncMock()
        db.scalar = AsyncMock(side_effect=[inventory_approval_before_name_en(c.SCHEMA_V4), CATALOGUE])
        db.execute = AsyncMock(return_value=first_row(P1, NAME_AR, NAME_EN))
        item = await c.read_scoped_item(
            db, self.en, str(P1), ('name', 'price', 'image', 'description'))
        self.assertEqual(item['name'], NAME_EN)
        self.assertIsNone(item['price'])
        self.assertIsNone(item['image'])
        self.assertIsNone(item['description'])
        self.assertEqual(selected(db.execute.call_args.args[0]), NAME_COLUMNS)


class HelpdeskOldApprovalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t = current_tenant_id.set(A)

    async def asyncTearDown(self):
        current_tenant_id.reset(self.t)

    def test_the_old_row_carries_no_language_key(self):
        self.assertEqual(set(json.loads(helpdesk_approval_before_name_en())),
                         {'schema', 'offerings'})

    async def test_an_offering_approved_before_the_localized_name_shows_it_now(self):
        db = AsyncMock()
        db.scalar.return_value = helpdesk_approval_before_name_en()
        db.execute.return_value = all_rows((A, NAME_AR, NAME_EN))
        runtime = CollectionRuntime(prov.helpdesk_providers(db))
        en = await runtime.items(SourceContext(A, 'en', frozenset({'helpdesk'})), 'helpdesk', 'services', 8)
        ar = await runtime.items(SourceContext(A, 'ar', frozenset({'helpdesk'})), 'helpdesk', 'services', 8)
        self.assertEqual(dict(en[0].values)['name'], NAME_EN)
        self.assertEqual(dict(ar[0].values)['name'], NAME_AR)
        # The v0 row still selects the name columns only.
        stmt = db.execute.call_args.args[0]
        self.assertEqual(selected(stmt), NAME_COLUMNS)
        sql = str(stmt)
        for forbidden in ('description', 'starting_amount', 'currency'):
            self.assertNotIn(forbidden, sql)

    async def test_no_other_new_field_rides_along_under_the_old_approval(self):
        db = AsyncMock()
        db.scalar.return_value = helpdesk_approval_before_name_en()
        db.execute.return_value = all_rows((A, NAME_AR, NAME_EN))
        runtime = CollectionRuntime(prov.helpdesk_providers(db))
        items = await runtime.items(SourceContext(A, 'en', frozenset({'helpdesk'})), 'helpdesk', 'services', 8)
        self.assertEqual(dict(items[0].values),
                         {'name': NAME_EN, 'description': None, 'starting_price': None, 'price_kind': None})
