"""The add_to_cart block (store commerce slice 3b): registry validation and
the render modes.

The block is projection-generated: card projection appends one per rendered
product card carrying the consent-checked product id. Live only when a
hosting runtime passes the cart add-action base: the public visitor route
does, so a published page carries working plain-POST add forms. Everywhere
else - Studio canvas, signed-in preview, exports - the same tree renders an
inert disabled button that can never post, mirroring the form block's rule.
"""
import unittest

from app.framework.manifest import page_problems
from app.platform.site.render import render_page

PRODUCT = "b2c975ac-32ac-4813-9b35-e43069616c5f"
ADD_BASE = "/cart/mysite/shop/add"


def add_tree(content=None, settings=None):
    return {
        "id": "n_root1", "type": "section",
        "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
            "children": [{
                "id": "n_col001", "type": "column", "settings": {}, "content": {},
                "children": [{
                    "id": "n_add001", "type": "add_to_cart",
                    "settings": {"desktop": settings or {}},
                    "content": {"en": content or {"label": "Add to cart", "product": PRODUCT}},
                }],
            }],
        }],
    }


class AddToCartBlockTests(unittest.TestCase):
    def test_in_registry_and_validates(self):
        self.assertEqual(page_problems(add_tree()), [])

    def test_live_form_posts_product_with_honeypot(self):
        html = render_page(add_tree(), lang="en", cart_add_base=ADD_BASE)
        self.assertIn(f'<form class="mz-addcart" method="post" action="{ADD_BASE}?lang=en">', html)
        self.assertIn(f'<input type="hidden" name="product" value="{PRODUCT}">', html)
        self.assertIn('name="website" tabindex="-1" autocomplete="off"', html)
        self.assertIn('type="submit">Add to cart</button>', html)
        self.assertNotIn("disabled", html)

    def test_inert_without_base_can_never_post(self):
        html = render_page(add_tree(), lang="en")
        self.assertNotIn("<form", html)
        self.assertNotIn('name="product"', html)
        self.assertIn("mz-addcart-inert", html)
        self.assertIn("disabled", html)
        self.assertIn("Add to cart", html)

    def test_product_survives_a_translated_label(self):
        tree = add_tree()
        tree["children"][0]["children"][0]["children"][0]["content"]["ar"] = {"label": "أضف للسلة"}
        html = render_page(tree, lang="ar", cart_add_base=ADD_BASE)
        self.assertIn(f'<input type="hidden" name="product" value="{PRODUCT}">', html)
        self.assertIn(f'action="{ADD_BASE}?lang=ar"', html)
        self.assertIn('type="submit">أضف للسلة</button>', html)
        self.assertNotIn("disabled", html)

    def test_inert_without_product_even_with_base(self):
        tree = add_tree(content={"label": "Add to cart"})
        html = render_page(tree, lang="en", cart_add_base=ADD_BASE)
        self.assertNotIn("<form", html)
        self.assertIn("mz-addcart-inert", html)

    def test_label_and_product_escaped(self):
        tree = add_tree(content={"label": 'Add <b>"now"</b>', "product": PRODUCT})
        html = render_page(tree, lang="en", cart_add_base=ADD_BASE)
        self.assertNotIn("<b>", html)
        self.assertIn("Add &lt;b&gt;", html)

    def test_style_and_align_settings(self):
        tree = add_tree(settings={"style": "soft", "align": "center"})
        html = render_page(tree, lang="en", cart_add_base=ADD_BASE)
        self.assertIn("mz-button-soft", html)
        self.assertIn("mz-addcart mz-align-center", html)

    def test_unknown_style_falls_back_to_primary(self):
        tree = add_tree(settings={"style": "neon"})
        html = render_page(tree, lang="en", cart_add_base=ADD_BASE, validate=False)
        self.assertIn("mz-button-primary", html)

    def test_arabic_label_from_content(self):
        tree = add_tree()
        tree["children"][0]["children"][0]["children"][0]["content"] = {
            "ar": {"label": "أضف إلى السلة", "product": PRODUCT}}
        html = render_page(tree, lang="ar", cart_add_base=ADD_BASE)
        self.assertIn("أضف إلى السلة", html)
        self.assertIn(f"action=\"{ADD_BASE}?lang=ar\"", html)

    def test_default_label_when_missing(self):
        tree = add_tree(content={"product": PRODUCT})
        html = render_page(tree, lang="en", cart_add_base=ADD_BASE)
        self.assertIn(">Add to cart</button>", html)


if __name__ == "__main__":
    unittest.main()

    def test_a_refused_add_is_explained_next_to_the_button(self):
        # The add happens on a product page, which has no cart block: the notice
        # has to travel with the button the visitor pressed.
        html = render_page(add_tree(content={"label": "Add to cart", "product": PRODUCT}),
                           lang="en", cart_add_base=ADD_BASE,
                           cart={"error": "stock"})
        self.assertIn("The requested quantity is more than we have in stock.", html)
        self.assertIn('role="alert"', html)

    def test_the_refused_add_notice_is_arabic_on_an_arabic_page(self):
        html = render_page(add_tree(content={"label": "أضف للسلة", "product": PRODUCT}),
                           lang="ar", cart_add_base=ADD_BASE, cart={"error": "stock"})
        self.assertIn("الكمية المطلوبة أكتر من المتاح في المخزن.", html)

    def test_a_plain_page_has_no_notice(self):
        html = render_page(add_tree(content={"label": "Add to cart", "product": PRODUCT}),
                           lang="en", cart_add_base=ADD_BASE)
        self.assertNotIn('role="alert"', html)
