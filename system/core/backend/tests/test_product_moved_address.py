"""An address a product's page used to answer on moves to the one it answers on now.

Acceptance rerun, 22 Dec 2026: a product addressed by its Arabic name (/product/ماوس-لوجيتك-b100-سلك)
was given an English address, and every link to the old one (shared, bookmarked, indexed, the
proof write-up's own) answered 404. The website now redirects (301) such an address to the
product's current one. Two kinds of old address move:

- the name's address of a product that has since been given an address of its own;
- an address the product had before the owner changed it (products.previous_slugs, kept by
  the product save, newest first, at most five).

Nothing moves when a product answers on the address now, or when more than one product could
have been meant, and matching never leaves the recorded consent.
"""
import json
import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.models.registry import load_all_models  # noqa: E402

load_all_models()
from app.activities.general.modules.inventory.models.product import Product  # noqa: E402
from app.activities.general.modules.inventory.services import products as svc  # noqa: E402
from app.activities.general.modules.inventory.storefront import cards as c  # noqa: E402
from app.db.migrations import MIGRATIONS  # noqa: E402
from app.framework.storefront_runtime import SourceContext, SourceUnavailable  # noqa: E402
from app.platform.tenancy.context import current_tenant_id  # noqa: E402

A = uuid.UUID('a1b975ac-32ac-4813-9b35-e43069616c5f')
MOUSE = uuid.UUID('b2c075bd-43bd-5924-a645-d53079717d60')
OTHER = uuid.UUID('c3d186ce-54ce-4a35-b756-e64180828e71')
THIRD = uuid.UUID('d4e297df-65df-4b46-8867-f75291939f82')


def policy(products):
    return json.dumps({'schema': c.SCHEMA_V4, 'products': [str(x) for x in products], 'show_price': True,
                       'show_image': False, 'currency': 'EGP', 'show_description': False})


def product(pid, name, slug=None, previous=()):
    return SimpleNamespace(id=pid, name=name, slug=slug, previous_slugs=list(previous))


class MovedAddressResolverTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.token = current_tenant_id.set(A)
        self.ctx = SourceContext(A, 'ar', frozenset({'inventory'}), audience='public')

    async def asyncTearDown(self):
        current_tenant_id.reset(self.token)

    async def moved(self, slug, rows, consent=(MOUSE, OTHER, THIRD), current='logitech-b100-wired-mouse'):
        db = AsyncMock()
        db.scalar.return_value = policy(consent)
        result = MagicMock()
        result.all.return_value = rows
        db.execute.return_value = result
        canonical = AsyncMock(return_value=current)
        with patch.object(c, 'public_slug_for_item', new=canonical):
            out = await c.moved_route_item_slug(db, self.ctx, slug)
        return out, canonical, db

    async def test_the_address_a_shadda_had_split_moves_to_the_whole_word(self):
        out, _, _ = await self.moved('كابل-اتعد-ش', [product(MOUSE, 'كابل اتعدّش')], current='كابل-اتعدش')
        self.assertEqual(out, 'كابل-اتعدش')

    def test_names_that_differ_only_in_marks_both_keep_a_page(self):
        rows = [product(MOUSE, 'عدة'), product(OTHER, 'عدّة'), product(THIRD, 'حقيبة')]
        self.assertEqual(c._segments(rows, None), {str(MOUSE): 'عدة', str(OTHER): 'عد-ة', str(THIRD): 'حقيبة'})
        # Two written the same are still nobody's.
        self.assertEqual(c._segments([product(MOUSE, 'عدّة'), product(OTHER, 'عدّة')], None), {})
        self.assertEqual(c._segments([product(MOUSE, 'عدة', 'عدة'), product(OTHER, 'عدّة')], None),
                         {str(MOUSE): 'عدة', str(OTHER): 'عد-ة'})

    async def test_the_arabic_name_address_moves_to_the_products_own_address(self):
        rows = [product(MOUSE, 'ماوس لوجيتك B100 سلك', 'logitech-b100-wired-mouse'),
                product(OTHER, 'ماوس لوجيتك M90 سلك')]
        out, canonical, _ = await self.moved('ماوس-لوجيتك-b100-سلك', rows)
        self.assertEqual(out, 'logitech-b100-wired-mouse')
        self.assertEqual(canonical.await_args.args[2], str(MOUSE))

    async def test_a_changed_address_moves_to_the_new_one(self):
        rows = [product(MOUSE, 'ماوس', 'logitech-b100-wired-mouse', previous=['b100', 'old-mouse'])]
        for old in ('b100', 'Old Mouse'):
            with self.subTest(old=old):
                out, _, _ = await self.moved(old, rows)
                self.assertEqual(out, 'logitech-b100-wired-mouse')

    async def test_an_address_a_product_answers_on_now_never_moves(self):
        # Another product took the old address since: it answers, nothing moves.
        rows = [product(MOUSE, 'ماوس', 'logitech-b100-wired-mouse', previous=['b100']),
                product(OTHER, 'Other', 'b100')]
        out, canonical, _ = await self.moved('b100', rows)
        self.assertIsNone(out)
        canonical.assert_not_awaited()
        # Same for a product still addressed by its name.
        rows = [product(MOUSE, 'ماوس', 'logitech-b100-wired-mouse', previous=['b100']), product(OTHER, 'B100')]
        out, _, _ = await self.moved('b100', rows)
        self.assertIsNone(out)

    async def test_two_products_that_used_the_address_move_nowhere(self):
        rows = [product(MOUSE, 'ماوس', 'mouse-one', previous=['mouse']),
                product(OTHER, 'Mouse', 'mouse-two')]
        out, canonical, _ = await self.moved('mouse', rows)
        self.assertIsNone(out)
        canonical.assert_not_awaited()

    async def test_an_unknown_address_moves_nowhere(self):
        out, _, _ = await self.moved('nothing-here', [product(MOUSE, 'ماوس', 'logitech-b100-wired-mouse')])
        self.assertIsNone(out)

    async def test_matching_never_leaves_the_recorded_consent(self):
        out, _, db = await self.moved('anything', [], consent=())
        self.assertIsNone(out)
        db.execute.assert_not_awaited()
        db = AsyncMock()
        db.scalar.return_value = json.dumps({'schema': c.SCHEMA_V3, 'products': [str(MOUSE)]})
        self.assertIsNone(await c.moved_route_item_slug(db, self.ctx, 'b100'))
        db.execute.assert_not_awaited()
        # The product read itself is restricted to the consented, active products.
        _, _, db = await self.moved('b100', [], consent=(MOUSE,))
        where = str(db.execute.await_args.args[0].compile(compile_kwargs={'literal_binds': False}))
        self.assertIn('products.is_active', where)
        self.assertIn('products.id IN', where)

    async def test_a_move_to_the_same_address_or_to_nothing_is_no_move(self):
        rows = [product(MOUSE, 'ماوس', 'logitech-b100-wired-mouse', previous=['b100'])]
        out, _, _ = await self.moved('b100', rows, current=None)
        self.assertIsNone(out)

    async def test_another_workspace_is_refused(self):
        db = AsyncMock()
        other = SourceContext(uuid.uuid4(), 'ar', frozenset({'inventory'}), audience='public')
        with self.assertRaises(SourceUnavailable):
            await c.moved_route_item_slug(db, other, 'b100')


class PreviousAddressesTests(unittest.TestCase):
    def test_setting_a_first_address_keeps_the_name_address(self):
        self.assertEqual(svc.previous_addresses(None, 'ماوس لوجيتك B100 سلك', [], 'logitech-b100-wired-mouse',
                                                'ماوس لوجيتك B100 سلك'),
                         ['ماوس-لوجيتك-b100-سلك'])

    def test_changing_an_address_keeps_the_old_one_first(self):
        self.assertEqual(svc.previous_addresses('b100', 'ماوس', ['older'], 'logitech-b100', 'ماوس'),
                         ['b100', 'older'])

    def test_renaming_a_product_without_an_address_keeps_the_old_name_address(self):
        self.assertEqual(svc.previous_addresses(None, 'Mouse', [], None, 'Wired mouse'), ['mouse'])

    def test_a_save_that_does_not_move_the_page_keeps_nothing(self):
        self.assertIsNone(svc.previous_addresses('b100', 'ماوس', [], 'b100', 'ماوس جديد'))
        self.assertIsNone(svc.previous_addresses(None, 'Mouse', [], None, 'mouse'))

    def test_taking_an_old_address_back_drops_it_and_the_list_is_bounded(self):
        kept = ['a', 'b', 'c', 'd', 'e']
        self.assertEqual(svc.previous_addresses('new', 'x', kept, 'b', 'x'), ['new', 'a', 'c', 'd', 'e'])
        self.assertEqual(len(svc.previous_addresses('z', 'x', kept, 'y', 'x')), svc.PREVIOUS_ADDRESSES_KEPT)


class UpdateRecordsTheOldAddressTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_product_save_records_the_address_it_leaves(self):
        p = Product(id=MOUSE, name='ماوس لوجيتك B100 سلك', slug=None, barcode=None, is_active=True,
                    previous_slugs=[], extra={})
        db = AsyncMock()
        found = MagicMock()
        found.scalar_one_or_none.return_value = p
        db.execute.return_value = found
        user = SimpleNamespace(id=uuid.uuid4(), full_name='Owner')
        with patch.object(svc, 'ensure_slug_free', new=AsyncMock()), \
                patch.object(svc, 'audit_log', new=AsyncMock()), \
                patch('app.platform.community.events.publish', new=AsyncMock(return_value=[])), \
                patch('app.platform.community.events.deliver_soon', new=MagicMock()):
            try:
                await svc.update_product(db, MOUSE, svc.ProductUpdate(slug='logitech-b100-wired-mouse'), user)
            except Exception:
                pass  # the response build after the write is not what this test is about
        self.assertEqual(p.slug, 'logitech-b100-wired-mouse')
        self.assertEqual(p.previous_slugs, ['ماوس-لوجيتك-b100-سلك'])


class MigrationTests(unittest.TestCase):
    def test_the_column_is_added_additively(self):
        names = [n for n, _ in MIGRATIONS]
        self.assertIn('v146_products_previous_slugs', names)
        sql = dict(MIGRATIONS)['v146_products_previous_slugs']
        self.assertIn('ADD COLUMN IF NOT EXISTS previous_slugs jsonb NOT NULL', sql)
        self.assertIn("DEFAULT '[]'::jsonb", sql)
        self.assertIn('previous_slugs', Product.__table__.columns)


if __name__ == '__main__':
    unittest.main()
