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
                           cart={"error": "checkout_items"})
        self.assertIn('role="alert"', html)
        self.assertIn("Your order wasn't sent.", html.replace("&#x27;", "'"))

    def test_what_cannot_be_ordered_is_named_with_the_ways_on(self):
        lines = [{"id": "a" * 36, "name": "Lens <x>", "qty": 1, "problem": "price"},
                 {"id": "b" * 36, "name": "Strap", "qty": 4, "problem": "too_many", "left": 3}]

        def form(lines, can_go_on, error="checkout_items", without=True, lang="en"):
            return render_page(checkout_tree(), lang=lang, cart={"error": error}, checkout={
                "post_base": POST_BASE, "ordered": None, "blocked": lines, "can_go_on": can_go_on,
                "can_go_without": without, "cart_href": "/cart"})

        html = form(lines, True)
        self.assertEqual(html.count('role="alert"'), 1)
        self.assertIn("Lens &lt;x&gt;</b>Has no price right now", html)
        self.assertIn("Strap</b>You asked for 4, and only 3 left", html)
        # First with what there is of each, then without them.
        self.assertIn(f'mz-button-primary" type="submit" form="mz-co-n_chk001" name="left" formnovalidate '
                      f'value="{"a" * 36}:0,{"b" * 36}:3">Order with what is left</button>', html)
        self.assertLess(html.index('name="left"'), html.index('name="without"'))
        self.assertIn(f'form="mz-co-n_chk001" name="without" formnovalidate value="{"a" * 36},{"b" * 36}">Order without them</button>', html)
        self.assertIn("Open your cart", html)
        self.assertLess(html.index('name="without"'), html.index('name="name"'))
        self.assertIn("Order without it", form(lines[:1], True))
        last = form(lines[:1], False)
        self.assertNotIn('name="without"', last)
        self.assertIn("There is nothing else in your cart to order.", last)
        # One product, fewer than he asked for: the button says how many, and there is nothing to go on with without it.
        less = form(lines[1:], True, without=False)
        self.assertIn("Your order wasn&#x27;t sent. There is less than you asked for:", less.replace("wasn't", "wasn&#x27;t"))
        self.assertIn(f'value="{"b" * 36}:3">Order with the 3 left</button>', less)
        self.assertNotIn('name="without"', less)
        self.assertIn("كمّل الطلب بالمتاح (3)</button>", form(lines[1:], True, lang="ar"))
        self.assertIn("طلبت 4، والمتاح 3 بس", form(lines[1:], True, lang="ar"))
        for html in (last, form(lines[:1], False, error="name")):   # nothing to order: no form to fill
            self.assertNotIn("<form", html)
            self.assertNotIn("Place order", html)
            self.assertIn("Back to the shop", html)
            self.assertIn("Open your cart", html)
        self.assertIn("right now:", form(lines, True, error=None))      # before the order is sent
        self.assertNotIn("mz-blocked", form([], True, error=None))

    # ── sf7 trial: a refused checkout comes back filled, the reason beside its field ──────────

    DRAFT = {"name": "منى", "phone": "+447911123456", "address": "شارع الجيش", "notes": "اتصل قبلها",
             "delivery": "pickup"}
    DELIVERY = {"zones": [{"id": "d4e297df-65df-7b46-c867-f75291939f82", "name": "داخل السويس", "fee": "50.00",
                           "charge": "50.00"}],
                "pickup": {"enabled": True, "address": "المحل", "address_en": None}, "subtotal": "100.00",
                "currency": "EGP", "has_lines": True}

    def refused(self, error, draft=None, lang="ar", **more):
        checkout = {"post_base": POST_BASE, "ordered": None, "draft": self.DRAFT if draft is None else draft, **more}
        return render_page(checkout_tree(), lang=lang, checkout=checkout, cart={"error": error})

    def test_a_refused_phone_keeps_everything_the_visitor_typed(self):
        html = self.refused("phone", delivery=self.DELIVERY)
        self.assertIn('name="name" type="text" maxlength="128" required value="منى"', html)
        self.assertIn('value="+447911123456"', html)
        self.assertIn('name="address" maxlength="1000" rows="3">شارع الجيش</textarea>', html)
        self.assertIn('name="notes" maxlength="1000" rows="3">اتصل قبلها</textarea>', html)
        # Pickup stays chosen; it was reset to the first zone before.
        self.assertRegex(html, r'name="delivery" value="pickup" required checked')
        self.assertNotRegex(html, r'value="zone:[^"]+" required checked')

    def test_it_asks_before_the_shop_may_message_them_and_takes_no_answer_for_one(self):
        shown = {"post_base": POST_BASE, "ordered": None, "updates": {"shop": "وريا <b>"}}
        html = render_page(checkout_tree(), lang="ar", checkout=shown)
        self.assertIn("تحب <bdi>وريا &lt;b&gt;</bdi> يبعتلك أخبار طلبك على واتساب؟</legend>", html)
        for value in ("yes", "no"):
            self.assertIn(f'name="updates" value="{value}"><span>', html)  # neither chosen nor required
        self.assertLess(html.index('name="phone"'), html.index('name="updates"'))
        self.assertLess(html.index('name="updates"'), html.index('name="address"'))
        self.assertIn("Would you like <bdi>وريا &lt;b&gt;</bdi> to send you updates about your order on WhatsApp?",
                      render_page(checkout_tree(), lang="en", checkout=shown))
        # A refused form comes back with the answer they gave; a page with nobody to ask for has no question.
        again = self.refused("phone", draft={**self.DRAFT, "updates": "no"}, updates={"shop": "Wirya"})
        self.assertIn('name="updates" value="no" checked>', again)
        self.assertNotIn('value="yes" checked', again)
        self.assertNotIn('name="updates"', render_page(checkout_tree(), lang="ar", checkout={"post_base": POST_BASE}))

    def test_the_reason_sits_beside_its_field_which_takes_the_focus(self):
        html = self.refused("phone")
        field = "mz-f-n_chk001-phone"
        self.assertIn(f'maxlength="32" required aria-invalid="true" aria-describedby="{field}-err" autofocus', html)
        self.assertIn(f'<p class="mz-form-error mz-field-error" id="{field}-err">اكتب رقم موبايل مصري', html)
        self.assertEqual(html.count("autofocus"), 1)
        self.assertEqual(html.count('aria-invalid="true"'), 1)
        # One short line on top for screen readers, linking to the field.
        self.assertIn(f'<div class="mz-form-error mz-form-summary" role="alert">الطلب ما اتبعتش. راجع: '
                      f'<a href="#{field}">رقم الموبايل</a></div>', html)
        self.assertEqual(html.count('role="alert"'), 1)
        en = self.refused("phone", lang="en")
        self.assertIn('Your order wasn&#x27;t sent. Check: <a href="#mz-f-n_chk001-phone">Phone</a>', en)
        self.assertIn("Enter an Egyptian mobile number", en)

    def test_each_refusal_points_at_its_own_field(self):
        for error, field, text in (("name", "name", "Write your name."),
                                   ("address", "address", "Write the address we deliver to.")):
            html = self.refused(error, lang="en")
            self.assertIn(f'aria-describedby="mz-f-n_chk001-{field}-err" autofocus', html, error)
            self.assertIn(f'id="mz-f-n_chk001-{field}-err">{text}</p>', html, error)
        html = self.refused("zone", lang="en", delivery=self.DELIVERY)
        self.assertIn('<fieldset class="mz-form-field mz-delivery" role="radiogroup" aria-invalid="true" '
                      'aria-describedby="mz-f-n_chk001-delivery-err">', html)
        self.assertRegex(html, r'value="pickup" required checked autofocus')
        self.assertIn('<a href="#mz-f-n_chk001-delivery-0">How you get it</a>', html)
        # The order as a whole: the line on top, no field marked.
        for error, text in (("checkout_items", "Check it and send it again"), ("empty", "your cart is empty"), ("busy", "Wait a minute")):
            html = self.refused(error, lang="en")
            self.assertIn('<p class="mz-form-error" role="alert">', html, error)
            self.assertIn(text, html, error)
            self.assertNotIn("aria-invalid", html, error)
            self.assertIn('value="منى"', html, error)

    def test_a_draft_is_escaped_like_any_value(self):
        html = self.refused("phone", draft={"name": 'A"><script>x</script>', "address": "</textarea><b>x</b>"})
        self.assertNotIn("<script>", html)
        self.assertNotIn("</textarea><b>", html)
        self.assertIn("&lt;/textarea&gt;&lt;b&gt;x&lt;/b&gt;", html)

    def test_without_a_refusal_nothing_is_marked(self):
        html = render_page(checkout_tree(), lang="en", checkout={"post_base": POST_BASE, "ordered": None})
        self.assertNotIn("aria-invalid", html)
        self.assertNotIn("autofocus", html)
        self.assertNotIn(".mz-form-summary", html)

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
                   "phone_label": "رقم الموبايل", "submit_label": "تأكيد الطلب",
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
