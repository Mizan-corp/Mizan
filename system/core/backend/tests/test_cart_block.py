"""The cart block (store commerce slice, Functions category): registry
validation and the render modes.

Live only when a hosting runtime passes cart data: the public visitor route
does, so a published page carries the visitor's server-priced cart with
working update/remove POST forms. Everywhere else - Studio canvas, signed-in
preview, exports - the same tree renders an inert sample that can never post,
mirroring the form block's rule.
"""
import unittest

from app.framework.manifest import page_problems
from app.platform.site.render import render_page


def cart_tree(cart_settings=None, cart_content=None, cart_id="n_cart01"):
    return {
        "id": "n_root1", "type": "section",
        "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
            "children": [{
                "id": "n_col001", "type": "column", "settings": {}, "content": {},
                "children": [{
                    "id": cart_id, "type": "cart",
                    "settings": {"desktop": cart_settings or {}},
                    "content": {"en": cart_content or {}},
                }],
            }],
        }],
    }


FULL_CONTENT = {"title": "Shopping cart", "empty_message": "Your cart is empty.",
                "qty_label": "Quantity", "update_label": "Update",
                "remove_label": "Remove", "total_label": "Total"}

PRODUCT_A = "b2c975ac-32ac-4813-9b35-e43069616c5f"
PRODUCT_B = "c3d186ce-54ce-6035-b756-e64189827e71"
SET_BASE = "/cart/mysite/shop/set"

LIVE_CART = {
    "lines": [
        {"id": PRODUCT_A, "name": "Lens", "qty": 1, "unit": "12.50 EGP", "total": "12.50 EGP"},
        {"id": PRODUCT_B, "name": "Strap", "qty": 2, "unit": "5 EGP", "total": "10 EGP"},
    ],
    "total": "22.50 EGP",
    "set_base": SET_BASE,
}


class CartValidation(unittest.TestCase):
    def test_a_well_formed_cart_validates(self):
        self.assertEqual(page_problems(cart_tree(), languages=("en",)), [])
        self.assertEqual(page_problems(cart_tree({"visible": True}, FULL_CONTENT), languages=("en",)), [])

    def test_b_unknown_settings_are_rejected(self):
        for bad_settings in ({"align": "center"}, {"endpoint": "/x"}, {"visible": "yes"}):
            self.assertNotEqual(page_problems(cart_tree(bad_settings), languages=("en",)), [], bad_settings)

    def test_c_overlong_content_is_rejected(self):
        self.assertNotEqual(page_problems(cart_tree({}, {"title": "x" * 121}), languages=("en",)), [])
        self.assertNotEqual(page_problems(cart_tree({}, {"empty_message": "x" * 201}), languages=("en",)), [])
        self.assertNotEqual(page_problems(cart_tree({}, {"total_label": "x" * 41}), languages=("en",)), [])


class InertRender(unittest.TestCase):
    def test_d_no_cart_data_renders_an_inert_sample(self):
        html = render_page(cart_tree({}, FULL_CONTENT), lang="en")
        self.assertIn("mz-cart-inert", html)
        self.assertNotIn("<form", html)
        self.assertIn("Sample product", html)
        self.assertIn("Shopping cart", html)
        # The sample never posts anywhere and shows no real visitor state.
        self.assertNotIn("set", html.split("mz-cart-inert")[0])


class EmptyRender(unittest.TestCase):
    def test_e_empty_live_cart_shows_the_empty_message(self):
        html = render_page(cart_tree({}, FULL_CONTENT), lang="en",
                           cart={"lines": [], "total": "", "set_base": SET_BASE})
        self.assertIn("Your cart is empty.", html)
        self.assertNotIn("<form", html)
        self.assertNotIn("mz-cart-inert", html)
        self.assertNotIn("Sample product", html)


class EmptyStateBelongsToTheBlock(unittest.TestCase):
    """The empty state is the cart block's, not a paragraph on the page: a hand-written "your cart
    is empty" text beside a live cart block keeps saying it after something is in the cart. The
    block shows its own message only while the cart is empty, in the page's language."""

    def test_an_arabic_page_gets_the_arabic_empty_message(self):
        html = render_page(cart_tree({}, {"title": "سلة التسوق"}), lang="ar",
                           cart={"lines": [], "total": "", "set_base": SET_BASE})
        self.assertIn("السلة فاضية.", html)

    def test_a_page_can_word_its_own_empty_state(self):
        html = render_page(cart_tree({}, {**FULL_CONTENT, "empty_message": "Nothing here yet."}),
                           lang="en", cart={"lines": [], "total": "", "set_base": SET_BASE})
        self.assertIn("Nothing here yet.", html)

    def test_the_empty_message_is_gone_once_the_cart_has_a_line(self):
        html = render_page(cart_tree({}, FULL_CONTENT), lang="en", cart=dict(LIVE_CART))
        self.assertNotIn("mz-cart-empty", html)


class LiveRender(unittest.TestCase):
    def test_f_lines_render_with_update_and_remove_forms(self):
        html = render_page(cart_tree({}, FULL_CONTENT), lang="en", cart=dict(LIVE_CART))
        self.assertIn("Lens", html)
        self.assertIn("Strap", html)
        self.assertIn("22.50 EGP", html)
        self.assertIn("12.50 EGP", html)
        # Every line carries an update form (qty input) and a remove form
        # (hidden qty=0), both posting to the set endpoint with the language.
        self.assertEqual(html.count(f'action="{SET_BASE}?lang=en"'), 4)
        self.assertEqual(html.count('class="mz-cart-qtyform"'), 2)
        self.assertEqual(html.count('class="mz-cart-rmform"'), 2)
        self.assertIn(f'<input type="hidden" name="product" value="{PRODUCT_A}">', html)
        self.assertIn('<input type="hidden" name="qty" value="0">', html)
        self.assertIn('type="number" name="qty" min="0" max="999" value="2"', html)
        self.assertIn(">Update</button>", html)
        self.assertIn(">Remove</button>", html)
        self.assertIn(">Total</span>", html)

    def test_g_honeypot_is_rendered_hidden(self):
        html = render_page(cart_tree({}, FULL_CONTENT), lang="en", cart=dict(LIVE_CART))
        self.assertIn('name="website"', html)

    def test_h_line_text_is_escaped(self):
        cart = {"lines": [{"id": PRODUCT_A, "name": "<script>x</script>", "qty": 1,
                           "unit": "1 EGP", "total": "1 EGP"}],
                "total": "1 EGP", "set_base": SET_BASE}
        html = render_page(cart_tree({}, FULL_CONTENT), lang="en", cart=cart)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_i_labels_come_from_block_content(self):
        html = render_page(cart_tree({}, {**FULL_CONTENT, "update_label": "حدّث",
                                          "remove_label": "احذف", "total_label": "الإجمالي"}),
                           lang="en", cart=dict(LIVE_CART))
        self.assertIn(">حدّث</button>", html)
        self.assertIn(">احذف</button>", html)
        self.assertIn(">الإجمالي</span>", html)

    def test_the_cart_block_does_not_repeat_a_refusal_notice(self):
        # One refusal, one notice: the add button and the checkout form are the
        # buttons a visitor presses, so they carry the copy. A page that holds
        # both a cart and an add button used to print the same sentence three
        # times over.
        for code in ("stock", "checkout_items"):
            html = render_page(cart_tree(cart_content=FULL_CONTENT), lang="en",
                               cart={"lines": [], "error": code})
            self.assertNotIn('role="alert"', html, code)
            self.assertNotIn("The requested quantity is more than we have in stock.", html, code)

    def test_no_notice_without_a_refusal(self):
        html = render_page(cart_tree(cart_content=FULL_CONTENT), lang="en",
                           cart={"lines": [], "error": None})
        self.assertNotIn('role="alert"', html)

    def test_an_unknown_reason_code_shows_nothing(self):
        # Only codes this backend set can render; a stray value must not reach
        # the page as text.
        html = render_page(cart_tree(cart_content=FULL_CONTENT), lang="en",
                           cart={"lines": [], "error": "<b>hi</b>"})
        self.assertNotIn("<b>hi</b>", html)
        self.assertNotIn('role="alert"', html)

    def test_a_quantity_the_cart_refused_is_said_in_the_cart(self):
        html = render_page(cart_tree(cart_content=FULL_CONTENT), lang="ar",
                           cart={"lines": [], "error": "cart_stock"})
        self.assertIn("أكتر من المتاح", html)

    def test_what_the_shop_cannot_sell_is_listed_and_can_only_be_taken_out(self):
        out = {"id": "b2c975ac-32ac-4813-9b35-e43069616c5f", "name": "<b>Lens</b>", "qty": 2, "problem": "price"}
        html = render_page(cart_tree(cart_content=FULL_CONTENT), lang="en",
                           cart={"lines": [], "unavailable": [out, {**out, "name": "", "problem": "gone"}],
                                 "set_base": SET_BASE, "checkout_href": "/checkout"})
        self.assertIn("&lt;b&gt;Lens&lt;/b&gt;", html)
        self.assertIn("Not available now · Has no price right now", html)
        self.assertIn("A product removed from the shop", html)
        self.assertEqual(html.count('name="qty" value="0"'), 2)
        for absent in ("Your cart is empty.", 'type="number"', "mz-cart-totalrow", "mz-cart-checkout"):
            self.assertNotIn(absent, html)


if __name__ == "__main__":
    unittest.main()
