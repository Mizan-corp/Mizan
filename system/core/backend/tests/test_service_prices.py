"""How a service is priced: from an amount, one price, or a price after a look; and its icon on the website."""
import os
import re
import sys
import unittest
import uuid
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError

from app.activities.general.modules.helpdesk.router import project
from app.activities.general.modules.helpdesk.schemas import OfferingCreate
from app.activities.general.modules.helpdesk.storefront import prices, provider
from app.db.migrations import MIGRATIONS, MIGRATIONS_DIR
from app.framework.manifest import PAGE_ICONS
from app.platform.site.render import _ICON_MARKUP

ERP = Path(__file__).resolve().parents[3] / 'erp' / 'frontend' / 'src'


def offering(name='خدمة', kind='starting_at', amount='150', **more):
    return SimpleNamespace(**{'id': uuid.uuid4(), 'name': name, 'name_en': None, 'description': '', 'description_en': '', 'price_kind': kind,
                              'starting_amount': Decimal(amount), 'currency': 'EGP', 'icon': 'Wrench', 'is_active': True, **more})


class RecordTests(unittest.TestCase):
    def test_a_price_after_a_look_keeps_no_amount(self):
        self.assertEqual(OfferingCreate(name='x', currency='EGP', price_kind='quote', starting_amount='90').starting_amount, 0)
        self.assertEqual(OfferingCreate(name='x', currency='EGP', price_kind='fixed', starting_amount='90').starting_amount, 90)

    def test_a_client_from_before_still_says_starting_at(self):
        old = OfferingCreate(name='x', currency='EGP', starting_amount='90')
        self.assertEqual((old.price_kind, old.icon), ('starting_at', ''))
        self.assertEqual({k: v for k, v in project(offering()).items() if k in ('price_kind', 'icon')}, {'price_kind': 'starting_at', 'icon': 'Wrench'})

    def test_only_the_sites_icons_and_the_three_kinds(self):
        for wrong in ({'icon': 'Skull'}, {'price_kind': 'cheap'}):
            with self.assertRaises(ValidationError):
                OfferingCreate(name='x', currency='EGP', starting_amount='1', **wrong)

    def test_the_erps_icons_are_the_sites(self):
        offered = re.findall(r'^  (\w+): \{ icon:', (ERP / 'activities/general/modules/helpdesk/service.ts').read_text(), re.M)
        self.assertGreater(len(offered), 20)
        self.assertLessEqual(set(offered), set(PAGE_ICONS))
        self.assertLessEqual(set(PAGE_ICONS), set(_ICON_MARKUP))

    def test_a_running_shop_gets_the_columns_and_the_tracked_table_has_them(self):
        sql = dict(MIGRATIONS)['helpdesk/20261228_01_service_price_kind.sql']
        for text in (sql, (MIGRATIONS_DIR / 'helpdesk_offerings.sql').read_text()):
            self.assertRegex(text, r"price_kind varchar\(16\) NOT NULL DEFAULT 'starting_at'")
            self.assertRegex(text, r"icon varchar\(40\) NOT NULL DEFAULT ''")


class PageTests(unittest.IsolatedAsyncioTestCase):
    async def rows(self, items, show_price=True, lang='ar', only=None):
        policy = {'offerings': tuple(i.id for i in items), 'show_starting_price': show_price}
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(scalars=lambda: iter(reversed(items)))))
        context = SimpleNamespace(tenant_id=uuid.uuid4(), language=lang)
        with patch.object(prices, 'offered', AsyncMock(return_value=policy)):
            source = prices.price_provider(db)
            return await (source.pick(context, only) if only else source.read(context, 24))

    async def test_each_kind_in_the_owners_order(self):
        items = [offering('من', amount='80'), offering('ثابت', 'fixed', '100'), offering('مجاني', 'fixed', '0'), offering('حسب', 'quote', '0'),
                 offering('ناقص', amount='0', icon='')]
        rows = await self.rows(items)
        self.assertEqual([(r['name'], r['price_kind'], r['price'] and r['price']['amount']) for r in rows],
                         [('من', 'starting_at', '80.00'), ('ثابت', 'fixed', '100.00'), ('مجاني', 'fixed', '0.00'), ('حسب', 'quote', None),
                          ('ناقص', 'quote', None)])
        self.assertEqual([r['icon'] for r in rows[3:]], ['Wrench', None])

    async def test_no_price_where_the_owner_keeps_them_off_the_site(self):
        rows = await self.rows([offering(), offering(kind='quote', amount='0')], show_price=False)
        self.assertEqual({(r['price_kind'], r['price']) for r in rows}, {(None, None)})

    async def test_the_name_in_the_pages_language(self):
        items = [offering('شاشة', name_en='Screen'), offering('بطارية')]
        self.assertEqual([r['name'] for r in await self.rows(items, lang='en')], ['Screen', 'بطارية'])

    async def test_only_the_chosen_ones(self):
        items = [offering('أ'), offering('ب')]
        self.assertEqual([r['name'] for r in await self.rows(items, only=[str(items[1].id)])], ['ب'])


class TodaysBlockTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_services_block_gets_the_price_in_words(self):
        policy = {'offerings': (uuid.uuid4(),), 'show_description': False, 'show_starting_price': True}
        said = {}
        for kind, amount in (('starting_at', '80'), ('fixed', '100'), ('fixed', '0'), ('quote', '0'), ('starting_at', '0')):
            row = (uuid.uuid4(), 'خدمة', None, Decimal(amount), 'EGP', kind)
            db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=lambda row=row: [row])))
            with patch.object(provider, 'offered', AsyncMock(return_value=policy)):
                got = await provider.helpdesk_providers(db)[0].read(SimpleNamespace(tenant_id=uuid.uuid4(), language='ar'), 24)
            said[kind, amount] = (got[0]['price_kind'], got[0]['starting_price'])
        self.assertEqual(said, {('starting_at', '80'): ('starting_at', '80 ج.م'), ('fixed', '100'): ('fixed', '100 ج.م'), ('fixed', '0'): ('fixed', 'مجانًا'),
                                ('quote', '0'): ('quote', None), ('starting_at', '0'): ('quote', None)})


if __name__ == '__main__':
    unittest.main()
