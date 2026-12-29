"""The services with their prices on a page (`bento`, `service-menu`): how each way of pricing reads, where a service leads,
and a repair ticket that never passes for a real one."""
import copy
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.assemble import PageRender, render_page
from app.platform.site.gallery import CONTACTS
from app.platform.site.sections import registry

TYPES = registry().types


def service(n, kind='starting_at', amount='200.00', icon='Wrench', name=None):
    return {'key': f's{n}', 'name': name or f'خدمة {n}', 'href': None, 'icon': icon, 'price_kind': kind,
            'price': amount and {'amount': amount, 'currency': 'EGP'}}


def section(type_id, variant=None, **content):
    s = copy.deepcopy(TYPES[type_id].fixtures[TYPES[type_id].version])
    s['variant'] = variant or s['variant']
    s['content'].update(content)
    for key in [k for k, v in content.items() if v is None]:
        del s['content'][key]
    return s


def draw(s, rows, lang='ar', contacts=CONTACTS):
    """`rows` in every slot, or a dict of rows by slot."""
    by_slot = rows if isinstance(rows, dict) else {slot: rows for slot in s['data']}
    page = PageRender(lang=lang, languages=('ar', 'en'), contacts=contacts, path='/x', data={s['id']: by_slot})
    html = render_page({'schema': 2, 'kind': 'page', 'sections': [s]}, page, types=TYPES, home='/', title={'ar': 'الصفحة', 'en': 'Page'})
    return html.split('<main')[1].split('</main>')[0]


def words(html):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html))


class PriceTests(unittest.TestCase):
    def test_each_way_of_pricing_reads_as_it_is(self):
        said = {('starting_at', '200.00'): ('من 200 ج.م', 'From 200 EGP'), ('fixed', '100.00'): ('100 ج.م', '100 EGP'),
                ('fixed', '0.00'): ('مجانًا', 'Free'), ('quote', None): ('حسب الحالة', 'On inspection')}
        for (kind, amount), texts in said.items():
            for lang, text in zip(('ar', 'en'), texts):
                for variant in ('compact-priced', 'spot-tiles'):
                    html = draw(section('service-menu', variant), [service(1, kind, amount)], lang)
                    price = re.search(r'class="mz-sv-price[^"]*">([^<]*)<', html).group(1)
                    self.assertEqual(price, text, (kind, lang, variant))

    def test_a_price_kept_off_the_site_leaves_no_word_about_it(self):
        for variant in ('compact-priced', 'spot-tiles'):
            html = draw(section('service-menu', variant), [service(1, None, None)])
            self.assertIn('خدمة 1', html)
            self.assertNotIn('mz-sv-price', html)

    def test_the_photo_tile_names_the_price_of_the_service_picked_for_it(self):
        html = draw(section('bento'), {'tiles.i_repair.services': [service(1, 'fixed', '0.00')]})
        badge = re.search(r'<p class="mz-bt-badge">.*?</p>', html, re.S).group(0)
        self.assertEqual(words(badge).split(), ['الفحص:', 'مجانًا'])
        without = draw(section('bento'), {'tiles.i_repair.services': [service(1, None, None)]})
        self.assertEqual(words(re.search(r'<p class="mz-bt-badge">.*?</p>', without, re.S).group(0)).split(), ['الفحص'])


class WhereAServiceLeadsTests(unittest.TestCase):
    def test_to_the_page_the_owner_chose(self):
        html = draw(section('service-menu', service_link={'to': {'kind': 'template', 'template': 'shop'}}), [service(1)])
        self.assertRegex(html, r'<a class="mz-card-link" href="/shop[^"]*">خدمة 1</a>')

    def test_else_to_a_question_that_names_it_on_whatsapp(self):
        html = draw(section('service-menu', service_link=None), [service(1, name='تغيير شاشة')], 'ar')
        link = re.search(r'<a class="mz-card-link" href="([^"]+)"', html).group(1)
        self.assertIn('wa.me', link)
        self.assertIn('%D8%AA%D8%BA%D9%8A%D9%8A%D8%B1', link)  # «تغيير»

    def test_a_shop_with_no_way_to_reach_it_draws_the_name_alone(self):
        for variant in ('compact-priced', 'spot-tiles'):
            html = draw(section('service-menu', variant, service_link=None, link=None, bar=None, shortcuts=None), [service(1)], contacts={})
            self.assertIn('خدمة 1', html)
            self.assertNotIn('<a', html)
            self.assertNotIn('mz-sv-out', html)


class NothingToShowTests(unittest.TestCase):
    def test_a_menu_with_no_services_draws_nothing(self):
        for variant in ('compact-priced', 'spot-tiles'):
            self.assertNotIn('صيانة بأسعار معلنة', draw(section('service-menu', variant), []))

    def test_the_tiles_stand_without_services(self):
        html = draw(section('bento'), [])
        self.assertNotIn('mz-sv-tile', html)
        # the list tile falls back to the lines the owner wrote
        self.assertIn('هارد لا يُقرأ', html.split('mz-bt-rows')[1].split('</ul>')[0])

    def test_only_what_is_there_gets_a_heading(self):
        for s in (section('bento'), section('service-menu'), section('service-menu', 'spot-tiles', title=None)):
            html = draw(s, [service(1), service(2)])
            self.assertEqual(len(re.findall('<h1', html)), 1)
            levels = [int(x) for x in re.findall(r'<h([1-6])', html)]
            self.assertTrue(all(b - a <= 1 for a, b in zip(levels, levels[1:])), levels)


class ExampleTicketTests(unittest.TestCase):
    def test_it_always_says_it_is_an_example(self):
        for lang, word in (('ar', 'مثال'), ('en', 'Example')):
            html = draw(section('bento'), [], lang)
            ticket = html.split('class="mz-ticket ')[1]
            self.assertIn(f'<p class="mz-ticket-stamp">{word}</p>', ticket)
            self.assertLess(ticket.index('mz-ticket-stamp'), ticket.index('123456'))

    def test_its_stages_are_the_owners_and_one_is_current(self):
        html = draw(section('bento'), [], 'en')
        self.assertEqual(html.count('aria-current="step"'), 1)
        self.assertEqual(html.count('mz-rail-step--done'), 2)
        self.assertIn('Stage 3 of 6: <b>Quote</b>', html)

    def test_two_stages_still_have_a_current_one(self):
        s = section('bento')
        tile = next(t for t in s['content']['tiles'] if t['kind'] == 'example')
        tile['points'] = tile['points'][:2]
        self.assertIn('Stage 2 of 2: <b>Check</b>', draw(s, [], 'en'))


if __name__ == '__main__':
    unittest.main()
