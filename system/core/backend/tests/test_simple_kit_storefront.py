"""The kit writes the storefront chrome and the page title band (ADR-020 Phase 1, D9)."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.platform.site import render, service  # noqa: E402
from app.platform.site.simple import kit  # noqa: E402
from app.platform.site.simple.site_kit import site_kit  # noqa: E402
from test_simple_kit_pages import FACTS, answers, build, nodes  # noqa: E402

BANDLESS = {"home", "product"}


class TitleBands(unittest.TestCase):
    def test_every_inner_page_opens_with_one_band_and_has_no_other_main_heading(self):
        pages, _ = build()
        for role, page in pages.items():
            with self.subTest(role=role):
                bands = [n for n in nodes(page['tree']) if n['type'] == 'page_band']
                h1 = [n for n in nodes(page['tree']) if n['type'] == 'heading'
                      and n['settings'].get('desktop', {}).get('level') == 1]
                if role in BANDLESS:
                    self.assertEqual(bands, [])
                    continue
                self.assertEqual(len(bands), 1)
                self.assertEqual(h1, [])
                first = page['tree']['children'][0]['children'][0]['children'][0]
                self.assertEqual(first['type'], 'page_band')

    def test_the_band_takes_the_page_title_except_on_the_category_page(self):
        pages, _ = build()
        shop_band = next(n for n in nodes(pages['shop']['tree']) if n['type'] == 'page_band')
        self.assertNotIn('title', shop_band['content']['ar'])
        self.assertEqual(shop_band['content']['ar']['lead'], 'كل منتجاتنا في مكان واحد.')
        # The category page's band names the category its address names (kit v3, ADR-020 P2-D6).
        cat_band = next(n for n in nodes(pages['category']['tree']) if n['type'] == 'page_band')
        self.assertEqual(cat_band['content'], {})

    def test_blocks_under_a_band_do_not_print_the_page_title_again(self):
        pages, _ = build()
        for role, block in (('cart', 'cart'), ('checkout', 'checkout'), ('track', 'maintenance_track'),
                            ('account', 'account'), ('services', 'services_catalog'), ('contact', 'form')):
            with self.subTest(role=role):
                node = next(n for n in nodes(pages[role]['tree']) if n['type'] == block)
                self.assertTrue(all('title' not in v for v in node['content'].values()))

    def test_kit_pages_render_one_h1_through_the_public_renderer(self):
        pages, _ = build()
        settings = service.check_settings(kit.build_settings(answers(), site_kit('retail'), list(kit.ROLES), FACTS))
        for role in ('contact', 'policies', 'track'):
            page = pages[role]
            meta = {'canonical': '', 'titles': page['titles'], 'languages': ['ar', 'en'], 'default_language': 'ar'}
            html = render.render_document(page['tree'], meta, settings, lang='ar', link_base='/site/w',
                                          brand_href='/site/w', page_path=role)
            body = html.split('<body>')[1]
            with self.subTest(role=role):
                self.assertEqual(body.count('<h1'), 1)
                self.assertIn('<div class="mz-sf mz-has-tabbar">', body)
                self.assertIn(f'<h1 dir="auto">{page["titles"]["ar"]}</h1>', body)


class StorefrontSettings(unittest.TestCase):
    def value(self, **over):
        return kit.build_settings(answers(**over), site_kit('retail'), list(kit.ROLES), FACTS)

    def test_settings_validate_and_keep_the_storefront(self):
        value = self.value()
        self.assertEqual(service.check_settings(value)['storefront'], value['storefront'])

    def test_trust_strip_holds_only_promises_the_site_keeps(self):
        trust = self.value()['storefront']['trust']
        self.assertEqual([t['icon'] for t in trust], ['Banknote', 'MessageCircle', 'Wrench'])
        self.assertEqual(trust[0]['title_labels'], {'ar': 'الدفع عند الاستلام', 'en': 'Cash on delivery'})
        self.assertEqual(trust[1]['text'], '01067790350')
        no_shop = kit.build_settings(answers(whatsapp=None, sells={'products': False, 'services': True, 'track': False, 'accounts': False}),
                                     site_kit('retail'), ['home', 'contact', 'policies', 'services'], FACTS)
        self.assertEqual(no_shop['storefront'], {'version': 1})
        self.assertNotIn('search_enabled', no_shop['header'])

    def test_one_language_sites_carry_plain_labels_only(self):
        value = self.value(languages=['ar'])
        self.assertTrue(all('title_labels' not in t for t in value['storefront']['trust']))
        service.check_settings(value)


if __name__ == '__main__':
    unittest.main()
