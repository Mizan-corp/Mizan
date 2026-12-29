"""The services catalogue block: registry validation and the render modes.

The block shows the Help Desk offerings a merchant published from the Website tab.
The module owns that consent, so this block only ever renders what it is handed:
a name, and a description or starting price when the merchant turned those on. It
never posts, never prices and never commits anyone to a total - a starting amount
is a floor. Previews, exports and the Studio canvas get a static sample of two
rows instead.
"""
import unittest

from app.framework.manifest import page_problems
from app.platform.site.render import render_page


def catalog_tree(content=None, lang="en"):
    return {
        "id": "n_root1", "type": "section",
        "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
            "children": [{
                "id": "n_col001", "type": "column", "settings": {}, "content": {},
                "children": [{
                    "id": "n_svc001", "type": "services_catalog",
                    "settings": {"desktop": {}},
                    "content": {lang: content or {}},
                }],
            }],
        }],
    }


def items(*rows):
    return {"items": list(rows)}


class ServicesCatalogBlockTests(unittest.TestCase):
    def test_in_registry_and_validates(self):
        self.assertEqual(page_problems(catalog_tree()), [])

    def test_it_lists_name_description_and_starting_price(self):
        html = render_page(catalog_tree({"title": "Our services"}),
                           lang="en",
                           services=items({"name": "Bathroom repair",
                                           "description": "Leaks, taps and tiles.",
                                           "starting_price": "350 EGP"},
                                          {"name": "Kitchen fitting",
                                           "description": None,
                                           "starting_price": None}))
        self.assertIn('<p class="mz-form-title">Our services</p>', html)
        self.assertIn('<p class="mz-service-name">Bathroom repair</p>', html)
        self.assertIn('<p class="mz-service-desc">Leaks, taps and tiles.</p>', html)
        self.assertIn('<p class="mz-service-price">Starting from: 350 EGP</p>', html)
        # A service published under the name-only consent shows just its name.
        self.assertIn('<p class="mz-service-name">Kitchen fitting</p>', html)
        self.assertEqual(html.count("mz-service-desc"), 1)
        self.assertEqual(html.count("mz-service-price"), 1)
        # Nothing to submit: the block is a listing, never a request or a checkout.
        self.assertNotIn("<form", html)
        self.assertNotIn("<button", html)
        self.assertNotIn("mz-services-inert", html)

    def test_the_starting_price_label_is_the_authors(self):
        html = render_page(catalog_tree({"starting_price_label": "يبدأ من"}, lang="ar"),
                           lang="ar",
                           services=items({"name": "سباكة", "description": None,
                                           "starting_price": "350 EGP"}))
        self.assertIn("يبدأ من: 350 EGP", html)

    def test_a_fixed_price_does_not_say_starting_from(self):
        html = render_page(catalog_tree({}, lang="ar"), lang="ar", services=items(
            {"name": "تثبيت ويندوز", "description": None, "starting_price": "100 ج.م", "price_kind": "fixed"},
            {"name": "تنظيف", "description": None, "starting_price": "80 ج.م", "price_kind": "starting_at"},
            {"name": "دعم للشركات", "description": None, "starting_price": None, "price_kind": "quote"}))
        self.assertIn('<p class="mz-service-price">100 ج.م</p>', html)
        self.assertIn('<p class="mz-service-price">يبدأ من: 80 ج.م</p>', html)
        self.assertEqual(html.count("mz-service-price"), 2)

    def test_no_published_services_says_so(self):
        html = render_page(catalog_tree({"title": "Services",
                                         "empty_message": "No services are listed yet."}),
                           lang="en", services=items())
        self.assertIn("No services are listed yet.", html)
        self.assertNotIn("mz-service-name", html)

    def test_a_preview_renders_an_inert_sample(self):
        html = render_page(catalog_tree({"title": "Services"}), lang="en")
        self.assertIn("mz-services-inert", html)
        self.assertIn("Sample service", html)
        self.assertNotIn("<form", html)
        self.assertNotIn("<button", html)

    def test_service_text_is_escaped(self):
        html = render_page(catalog_tree({"title": '<img src=x onerror=alert(1)>'}),
                           lang="en",
                           services=items({"name": '<script>alert(1)</script>',
                                           "description": 'A & B <b>bold</b>',
                                           "starting_price": '<b>1 EGP</b>'}))
        self.assertNotIn("<script>", html)
        self.assertNotIn("<img src=x", html)
        self.assertNotIn("<b>bold</b>", html)
        self.assertIn("A &amp; B &lt;b&gt;bold&lt;/b&gt;", html)

    def test_a_row_without_a_name_is_skipped(self):
        html = render_page(catalog_tree({"empty_message": "Nothing listed."}),
                           lang="en",
                           services=items({"name": "", "description": "orphan",
                                           "starting_price": None},
                                          {"name": "Real service", "description": None,
                                           "starting_price": None}))
        self.assertIn('<p class="mz-service-name">Real service</p>', html)
        self.assertNotIn("orphan", html)


if __name__ == "__main__":
    unittest.main()
