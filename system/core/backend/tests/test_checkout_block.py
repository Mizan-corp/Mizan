"""The checkout block (store commerce slice 4): registry validation and the
render modes.

Live only when a hosting runtime passes the checkout dict (post_base): the
public visitor route does, so a published page carries a working plain-POST
checkout form (name, phone, address, notes + honeypot, language on the
action). After a successful checkout the route passes the order number and
the block renders its confirmation state instead - only with the order the route found for this
browser (its cart or the order's token); a number in an address alone gets a neutral note that
neither repeats it nor says an order arrived. Everywhere else - Studio
canvas, signed-in preview, exports - the same tree renders an inert disabled
form that can never post, mirroring the form block's rule.
"""
import unittest

from app.framework.manifest import page_problems
from app.platform.site.render import render_page

POST_BASE = "/cart/mysite/shop/checkout"


def checkout_tree(content=None):
    return {
        "id": "n_root1", "type": "section",
        "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
            "children": [{
                "id": "n_col001", "type": "column", "settings": {}, "content": {},
                "children": [{
                    "id": "n_chk001", "type": "checkout",
                    "settings": {"desktop": {}},
                    "content": {"en": content or {}},
                }],
            }],
        }],
    }


class CheckoutBlockTests(unittest.TestCase):
    def test_in_registry_and_validates(self):
        self.assertEqual(page_problems(checkout_tree()), [])

    def test_live_form_posts_details_with_honeypot(self):
        html = render_page(checkout_tree(), lang="en",
                           checkout={"post_base": POST_BASE, "ordered": None})
        self.assertIn(f'<form class="mz-form mz-checkout" method="post" action="{POST_BASE}?lang=en">', html)
        self.assertIn('name="name" type="text" maxlength="128" required>', html)
        self.assertIn('name="phone" type="tel" inputmode="tel" autocomplete="tel" dir="ltr" maxlength="32" required>', html)
        self.assertIn('name="address" maxlength="1000" rows="3">', html)
        self.assertIn('name="notes" maxlength="1000" rows="3">', html)
        self.assertIn('name="website" tabindex="-1" autocomplete="off"', html)
        self.assertIn('type="submit">Place order</button>', html)
        self.assertNotIn("disabled", html)

    def test_a_refused_checkout_is_explained_in_the_form(self):
        # The checkout is the button that was pressed, so its own refusal code is
        # the one this block answers; the copy sits above the fields.
        html = render_page(checkout_tree(), lang="en",
                           checkout={"post_base": POST_BASE, "ordered": None},
                           cart={"error": "checkout_stock"})
        self.assertIn('role="alert"', html)
        self.assertIn("The requested quantity is more than we have in stock.", html)

    def test_the_checkout_does_not_answer_an_add_refusal(self):
        # An add refusal belongs next to the add button; the checkout form stays
        # quiet so the page says the sentence once.
        html = render_page(checkout_tree(), lang="en",
                           checkout={"post_base": POST_BASE, "ordered": None},
                           cart={"error": "stock"})
        self.assertNotIn('role="alert"', html)

    def test_inert_without_base_can_never_post(self):
        html = render_page(checkout_tree(), lang="en")
        self.assertIn("mz-form-inert", html)
        self.assertIn('type="button" disabled>Place order</button>', html)
        self.assertNotIn("<form", html)
        self.assertNotIn('name="website"', html)

    def test_confirmation_state_replaces_the_form(self):
        html = render_page(checkout_tree(), lang="en",
                           checkout={"post_base": POST_BASE, "ordered": "ORD-202612-4242",
                                     "confirmation": {"number": "ORD-202612-4242"}})
        self.assertIn("mz-checkout-done", html)
        self.assertIn("Thank you! We will call you to confirm your order.", html)
        self.assertIn("Order number: ORD-202612-4242", html)
        self.assertNotIn("<form", html)

    def test_every_code_shape_a_workspace_gives_shows_its_confirmation(self):
        # E1-01: sequential codes in the activity's format, older random codes, and an older code
        # the migration suffixed because it repeated.
        for code in ("ORD-2612-0001", "WO-2612-0042", "ORD-202612-4242", "ORD-202612-4242-2", "WR-202612-10001", "INV26001"):
            html = render_page(checkout_tree(), lang="en", checkout={"post_base": POST_BASE, "ordered": code,
                                                                     "confirmation": {"number": code}})
            self.assertIn(f"Order number: {code}", html, code)

    def test_a_number_without_its_order_neither_repeats_it_nor_says_it_arrived(self):
        # sf5 trial: /checkout?ordered=<any code> said «تم استلام طلبك بنجاح!» and printed the code, so
        # a crafted link confirmed an order that does not exist. Without the order the route found for
        # this browser (no cart, no token, another order's), the page says only what is true for anyone.
        for confirmation in (None, {"number": "ORD-202612-0001"}, "ORD-202612-4383-2"):
            for lang, note, claims in (
                    ("en", "If you ordered from this shop, we will call you on your number to confirm it.",
                     ("Thank you", "Order number", "We will call you to confirm your order")),
                    ("ar", "لو طلبت من المحل، هنكلمك على رقمك نأكد الطلب.", ("تم استلام طلبك", "رقم الطلب"))):
                with self.subTest(confirmation=confirmation, lang=lang):
                    html = render_page(checkout_tree(), lang=lang, checkout={
                        "post_base": POST_BASE, "ordered": "ORD-202612-4383-2", "confirmation": confirmation})
                    self.assertIn(note, html)
                    self.assertNotIn("ORD-202612-4383", html)
                    for claim in claims:
                        self.assertNotIn(claim, html)
                    self.assertNotIn("<form", html)

    def test_malformed_order_number_renders_the_form(self):
        html = render_page(checkout_tree(), lang="en",
                           checkout={"post_base": POST_BASE, "ordered": "ORD-1; DROP TABLE orders;--"})
        self.assertIn('type="submit">Place order</button>', html)
        self.assertNotIn("DROP TABLE", html)
        for bad in ("ord-2612-0001", "ORD-2612-0001<b>", "ORD", "-2612-0001", "ORD-" + "9" * 40):
            html = render_page(checkout_tree(), lang="en", checkout={"post_base": POST_BASE, "ordered": bad})
            self.assertIn('type="submit">Place order</button>', html, bad)

    def test_prefill_fills_the_three_address_fields(self):
        # D8: a signed-in visitor's default address arrives as prefill and only
        # fills the form - the posted values are still what becomes the order.
        html = render_page(checkout_tree(), lang="en",
                           checkout={"post_base": POST_BASE, "ordered": None,
                                     "prefill": {"name": "منى", "phone": "+201012345678",
                                                 "address": "١٢ شارع النيل"}})
        self.assertIn('name="name" type="text" maxlength="128" required value="منى"', html)
        self.assertIn('name="phone" type="tel" inputmode="tel" autocomplete="tel" dir="ltr" maxlength="32" required value="+201012345678"', html)
        self.assertIn('name="address" maxlength="1000" rows="3">١٢ شارع النيل</textarea>', html)
        # An address says nothing about an order note, so notes stay empty.
        self.assertIn('name="notes" maxlength="1000" rows="3"></textarea>', html)

    def test_prefill_is_escaped_and_never_cut_short(self):
        html = render_page(checkout_tree(), lang="en",
                           checkout={"post_base": POST_BASE, "ordered": None,
                                     "prefill": {"name": 'A"><script>x</script>',
                                                 "phone": "0" * 33,
                                                 "address": "x" * 1001}})
        self.assertNotIn("<script>", html)
        self.assertNotIn("0" * 33, html)     # too long for the field: dropped whole
        self.assertNotIn("x" * 1001, html)

    def test_a_preview_ignores_prefill(self):
        html = render_page(checkout_tree(), lang="en")
        self.assertIn("mz-form-inert", html)
        self.assertNotIn("value=", html)

    def test_labels_and_title_are_escaped(self):
        tree = checkout_tree({"title": '<img src=x onerror=alert(1)>',
                              "name_label": 'Na"><script>me'})
        html = render_page(tree, lang="en", checkout={"post_base": POST_BASE, "ordered": None})
        self.assertNotIn("<script>", html)
        self.assertNotIn("<img src=x", html)

    def test_custom_labels_render(self):
        tree = checkout_tree()
        tree["children"][0]["children"][0]["children"][0]["content"] = {
            "ar": {"title": "إتمام الطلب", "name_label": "الاسم",
                   "phone_label": "رقم الهاتف", "submit_label": "تأكيد الطلب",
                   "success_message": "شكرًا!", "order_label": "رقم الطلب"}}
        html = render_page(tree, lang="ar", checkout={"post_base": POST_BASE, "ordered": None})
        self.assertIn("إتمام الطلب", html)
        self.assertIn("الاسم", html)
        self.assertIn('type="submit">تأكيد الطلب</button>', html)
        self.assertIn(f'action="{POST_BASE}?lang=ar"', html)
        done = render_page(tree, lang="ar",
                           checkout={"post_base": POST_BASE, "ordered": "ORD-202612-0001",
                                     "confirmation": {"number": "ORD-202612-0001"}})
        self.assertIn("شكرًا!", done)
        self.assertIn("رقم الطلب: ORD-202612-0001", done)


if __name__ == "__main__":
    unittest.main()
