"""Proposed revocation semantics (pending owner decision, prepared only).

A section's explicit product selection is filtered by the current website
card consent: revoked products drop out of the rendered rows, still-consented
selections keep rendering, and an empty remainder hides the card row through
the existing zero-row projection path. Protective errors are unchanged:
tenant/module violations, malformed selections, invalid policy shapes and
unavailable sources still fail closed with SourceUnavailable.
"""
import json
import unittest
import uuid
from sqlalchemy import BindParameter
from unittest.mock import AsyncMock, MagicMock

import app.models.registry  # noqa: F401
from app.activities.general.modules.inventory.storefront import cards as c
from app.activities.general.modules.inventory.storefront import provider as prov
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.platform.tenancy.context import current_tenant_id

A = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
P1 = uuid.UUID('b2c075bd-43bd-5924-a645-d53079717d60')
P2 = uuid.UUID('c3d186ce-54ce-6a35-b756-e64180828e71')


def policy(products):
    return json.dumps({'schema': c.SCHEMA, 'products': [str(p) for p in products], 'show_price': False, 'show_image': False, 'currency': None})


class Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.t = current_tenant_id.set(A)
        self.ctx = SourceContext(A, 'en', frozenset({'inventory'}))
        self.db = AsyncMock()

    async def asyncTearDown(self):
        current_tenant_id.reset(self.t)

    def settings(self, card_policy_raw, catalogue):
        # Card policy first (presentation), then the catalogue selection, which is
        # the site's one product gate.
        self.db.scalar.side_effect = [card_policy_raw, json.dumps(
            {'schema': prov.SCHEMA, 'products': [str(x) for x in catalogue], 'categories': []})]

    async def test_partially_revoked_selection_keeps_consented_products(self):
        self.settings(policy([P1]), [P1])
        r = MagicMock(); r.all.return_value = [(P1, 'Kept name', None)]; self.db.execute.return_value = r
        rows = await c.read_cards(self.db, self.ctx, 6, products=[str(P1), str(P2)])
        self.assertEqual(rows, [{'item_key': str(P1), 'name': 'Kept name', 'price': None, 'image': None}])
        stmt = self.db.execute.call_args.args[0]
        in_values = [c.right.value for c in stmt._where_criteria
                     if getattr(getattr(c, 'left', None), 'name', None) == 'id' and isinstance(getattr(c, 'right', None), BindParameter)]
        assert in_values == [[P1]], in_values

    async def test_picked_products_keep_the_order_they_were_picked_in(self):
        # Round 6: the Simple Studio's gallery previews the newest first; the section showed
        # them by id. The database answers by id, the section shows them as picked.
        self.settings(policy([P1, P2]), [P1, P2])
        r = MagicMock(); r.all.return_value = [(P1, 'One', None), (P2, 'Two', None)]; self.db.execute.return_value = r
        rows = await c.read_cards(self.db, self.ctx, 6, products=[str(P2), str(P1)])
        self.assertEqual([x['name'] for x in rows], ['Two', 'One'])
        self.settings(policy([P1, P2]), [P1, P2])
        rows = await c.read_cards(self.db, self.ctx, 1, products=[str(P2), str(P1)])
        self.assertEqual([x['name'] for x in rows], ['Two'])

    async def test_fully_revoked_selection_returns_no_rows_without_query(self):
        self.settings(policy([P2]), [P2])
        self.assertEqual(await c.read_cards(self.db, self.ctx, 6, products=[str(P1)]), [])
        self.db.execute.assert_not_awaited()

    async def test_newer_consent_versions_still_render_cards(self):
        # The v2-stamping writer is what the current settings UI saves; the
        # render path must accept every consent version whose wording covered
        # cards (v0, v1, v2), not only the original v0 shape.
        for schema in (c.SCHEMA, c.SCHEMA_V1, c.SCHEMA_V2, c.SCHEMA_V3, c.SCHEMA_V4):
            value = {'schema': schema, 'products': [str(P1)], 'show_price': False, 'show_image': False, 'currency': None}
            if schema == c.SCHEMA_V4:
                value['show_description'] = False  # v4 rows carry the exact six-key shape
            self.settings(json.dumps(value), [P1])
            r = MagicMock(); r.all.return_value = [(P1, 'Versioned name', None)]; self.db.execute.return_value = r
            rows = await c.read_cards(self.db, self.ctx, 6)
            self.assertEqual(rows, [{'item_key': str(P1), 'name': 'Versioned name', 'price': None, 'image': None}], schema)

    async def test_public_reads_require_the_public_pages_wording(self):
        # v0/v1/v2 were recorded under previews-only wording: valid for
        # previews, never authority for public card reads. v3 names public
        # pages explicitly and v4 keeps that wording while adding scope
        # (docs/studio-consent-scope-v4.md), so public reads accept v3+.
        public_ctx = SourceContext(A, 'en', frozenset({'inventory'}), audience='public')
        for schema in (c.SCHEMA, c.SCHEMA_V1, c.SCHEMA_V2):
            self.db.scalar.return_value = json.dumps({'schema': schema, 'products': [str(P1)], 'show_price': False, 'show_image': False, 'currency': None})
            with self.assertRaises(SourceUnavailable, msg=schema):
                await c.read_cards(self.db, public_ctx, 6)
        for schema in (c.SCHEMA_V3, c.SCHEMA_V4):
            value = {'schema': schema, 'products': [str(P1)], 'show_price': False, 'show_image': False, 'currency': None}
            if schema == c.SCHEMA_V4:
                value['show_description'] = False  # v4 rows carry the exact six-key shape
            self.settings(json.dumps(value), [P1])
            r = MagicMock(); r.all.return_value = [(P1, 'Public name', None)]; self.db.execute.return_value = r
            rows = await c.read_cards(self.db, public_ctx, 6)
            self.assertEqual(rows, [{'item_key': str(P1), 'name': 'Public name', 'price': None, 'image': None}], schema)

    async def test_protective_errors_still_fail_closed(self):
        self.db.scalar.return_value = policy([P1])
        for bad in (['bad-uuid'], [str(P1), str(P1)], 'not-a-list', [str(P1)] * 7, [42]):
            with self.assertRaises(SourceUnavailable):
                await c.read_cards(self.db, self.ctx, 6, products=bad)
        with self.assertRaises(SourceUnavailable):
            await c.read_cards(self.db, SourceContext(uuid.uuid4(), 'en', frozenset({'inventory'})), 6, products=[str(P1)])
        with self.assertRaises(SourceUnavailable):
            await c.read_cards(self.db, SourceContext(A, 'en', frozenset()), 6, products=[str(P1)])
        self.db.execute.assert_not_awaited()


if __name__ == '__main__':
    unittest.main()
