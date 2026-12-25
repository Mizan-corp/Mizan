"""The interactive blocks' own labels follow the page language.

A form's field labels, a cart's Total, an address book's Save are the site's furniture:
they have no content variant in the tree, so before this they printed English on an
Arabic page. Each now carries a default per language, and the Arabic is the Arabic the
product already ships elsewhere (the source is named beside each entry in
_DEFAULT_LABELS). A label with no Arabic source yet stays English and is listed in
docs/studio-gap-register.md, entry 26 - this file pins that list so it cannot drift.
"""
import unittest

from app.platform.site import render

# (block, key) pairs whose Arabic is "" - no source in the product yet.
GAPS = {
    ("account", "signed_in_message"),
    ("account", "error_text"),
    ("account", "send_label"),
    ("account_addresses", "label_label"),
    ("account_addresses", "signin_text"),
    ("account_addresses", "full_text"),
    ("account_addresses", "error_text"),
    ("account_addresses", "default_label"),
    ("account_addresses", "empty_text"),
    ("account_orders", "signin_text"),
    ("account_orders", "empty_text"),
    ("wishlist_toggle", "label"),
    ("account_wishlist", "signin_text"),
    ("account_wishlist", "empty_text"),
}


def _node(ntype, content=None, settings=None, node_id="n_00000001"):
    return {"id": node_id, "type": ntype, "content": content or {},
            "settings": {"desktop": settings or {}}}


def _render(ntype, lang, content=None, settings=None):
    return render._render_node(_node(ntype, content, settings), lang, "desktop")


class TheArabicPagePrintsArabicChrome(unittest.TestCase):
    def test_a_contact_form_labels_its_fields_in_arabic(self):
        out = _render("form", "ar", settings={"field_name": True, "field_phone": True})
        for label in ("الاسم", "البريد الإلكتروني", "رقم الموبايل", "الرسالة", "إرسال"):
            self.assertIn(label, out)
        for english in (">Name<", ">Email<", ">Phone<", ">Message<", ">Send<"):
            self.assertNotIn(english, out)

    def test_a_checkout_asks_for_the_order_in_arabic(self):
        out = _render("checkout", "ar")
        for label in ("الاسم", "رقم الهاتف", "العنوان", "ملاحظات", "تأكيد الطلب"):
            self.assertIn(label, out)

    def test_a_checkout_confirmation_is_arabic(self):
        checkout = {"ordered": "ORD-260104-0042", "post_base": "/cart/x/y/checkout",
                    "confirmation": {"number": "ORD-260104-0042"}}
        out = render._render_node(_node("checkout"), "ar", "desktop", checkout=checkout)
        self.assertIn("تم استلام طلبك بنجاح!", out)
        self.assertIn("رقم الطلب", out)
        # Without its order, the note is Arabic too (sf5 trial).
        out = render._render_node(_node("checkout"), "ar", "desktop", checkout={**checkout, "confirmation": None})
        self.assertIn("لو طلبت من المحل، هنكلمك على رقمك نأكد الطلب.", out)

    def test_a_cart_counts_in_arabic(self):
        self.assertIn("<span>الإجمالي</span>", _render("cart", "ar"))

    def test_an_address_book_keeps_its_rows_in_arabic(self):
        out = _render("account_addresses", "ar")
        for label in ("افتراضي", "اسم المستلم", "العنوان", "حفظ العنوان"):
            self.assertIn(label, out)

    def test_a_wishlist_row_removes_in_arabic(self):
        self.assertIn(">إزالة</button>", _render("account_wishlist", "ar"))

    def test_the_account_block_asks_for_the_phone_in_arabic(self):
        self.assertIn("رقم الهاتف", _render("account", "ar"))


class TheEnglishPageIsUnchanged(unittest.TestCase):
    def test_a_contact_form_keeps_its_english_labels(self):
        out = _render("form", "en", settings={"field_name": True, "field_phone": True})
        for label in (">Name<", ">Email<", ">Phone<", ">Message<", ">Send<"):
            self.assertIn(label, out)
        self.assertNotIn("الاسم", out)

    def test_a_cart_and_a_checkout_keep_their_english_labels(self):
        self.assertIn("<span>Total</span>", _render("cart", "en"))
        out = _render("checkout", "en")
        for label in (">Name<", ">Phone<", ">Address<", ">Notes<", ">Place order<"):
            self.assertIn(label, out)


class TheAuthorsOwnCopyWins(unittest.TestCase):
    def test_a_written_label_beats_the_default_in_both_languages(self):
        content = {"ar": {"name_label": "اسمك", "submit_label": "ابعت"},
                   "en": {"name_label": "Your name", "submit_label": "Go"}}
        on = {"field_name": True, "field_phone": True}
        ar = _render("form", "ar", content, on)
        self.assertIn(">اسمك<", ar)
        self.assertIn(">ابعت<", ar)
        en = _render("form", "en", content, on)
        self.assertIn(">Your name<", en)
        self.assertIn(">Go<", en)

    def test_an_empty_written_label_falls_back_to_the_default(self):
        out = _render("form", "ar", {"ar": {"name_label": ""}}, {"field_name": True})
        self.assertIn(">الاسم<", out)


class TheGapListCannotDrift(unittest.TestCase):
    def test_every_label_without_arabic_is_the_documented_gap(self):
        gaps = {(block, key)
                for block, keys in render._DEFAULT_LABELS.items()
                for key, (ar, _en) in keys.items() if not ar}
        self.assertEqual(gaps, GAPS)

    def test_every_label_carries_an_english_default(self):
        for block, keys in render._DEFAULT_LABELS.items():
            for key, (ar, en) in keys.items():
                with self.subTest(block=block, key=key):
                    self.assertTrue(en, "an English default is always present")
                    self.assertNotEqual(ar, en)

    def test_every_replaced_site_uses_the_table(self):
        # A default left inline in the renderer would print English on an Arabic page.
        with open(render.__file__, encoding="utf-8") as handle:
            source = handle.read()
        self.assertNotRegex(source, r'c\.get\("[a-z_]+"\) or "[A-Z]')


if __name__ == "__main__":
    unittest.main()
