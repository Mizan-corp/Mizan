"""A refused phone number on the site says what to write, in the page's language (E1-03).

The checkout, the account sign-up and the Help Desk request form take the number through the
country profile's phone.normalize(); when it refuses, the visitor is sent back to the form and the
form shows the profile's message instead of a bare error.
"""
import unittest

from app.platform.site.render import render_document, render_page
from tests.test_checkout_block import POST_BASE, checkout_tree
from tests.test_service_request_block import ROWS, published, request_tree
from tests.test_site_account_block import BASE, tree as account_tree

AR = "اكتب رقم موبايل مصري، زي 01012345678."
EN = "Enter an Egyptian mobile number, like 01012345678."


class CheckoutPhoneTests(unittest.TestCase):
    def test_the_checkout_says_what_to_write(self):
        for lang, text in (("en", EN), ("ar", AR)):
            html = render_page(checkout_tree(), lang=lang, checkout={"post_base": POST_BASE, "ordered": None},
                               cart={"error": "phone"})
            # Beside the phone field (sf7 trial), which the reason describes.
            self.assertIn(f'<p class="mz-form-error mz-field-error" id="mz-f-n_chk001-phone-err">{text}</p>', html)


class AccountPhoneTests(unittest.TestCase):
    def test_the_sign_up_says_what_to_write_and_still_offers_the_form(self):
        for lang, text in (("en", EN), ("ar", AR)):
            html = render_page(account_tree(), lang=lang, validate=False, account={**BASE, "marker": "phone"})
            self.assertIn(f'<p class="mz-form-error" role="alert">{text}</p>', html)
            self.assertIn('name="phone"', html)
            self.assertIn('/code?lang=', html)

    def test_no_message_without_the_marker(self):
        self.assertNotIn('role="alert"', render_page(account_tree(), lang="en", validate=False, account=BASE))


class RequestPhoneTests(unittest.TestCase):
    def test_the_request_form_names_the_phone_problem(self):
        rows = {**published(*ROWS), "error_node": "n_req001", "error_field": "phone"}
        html = render_page(request_tree(), lang="en", form_action_base="/forms/site/home", services=rows)
        self.assertIn(f'<p class="mz-form-error" role="alert">{EN}</p>', html)

    def test_another_failure_keeps_the_general_message(self):
        rows = {**published(*ROWS), "error_node": "n_req001"}
        html = render_page(request_tree(), lang="en", form_action_base="/forms/site/home", services=rows)
        self.assertIn('class="mz-form-error" role="alert"', html)
        self.assertNotIn(EN, html)


class DocumentCountryTests(unittest.TestCase):
    def test_a_published_page_reads_its_workspace_country(self):
        meta = {"canonical": "https://shop.example/site/s/checkout", "titles": {"en": "Checkout"}}
        html = render_document(checkout_tree(), meta, lang="en", checkout={"post_base": POST_BASE, "ordered": None},
                               cart={"error": "phone"}, country="eg")
        self.assertIn(EN, html)
        # A refused checkout's page carries the error styles (sf7 trial); a plain one does not.
        refused = render_document(checkout_tree(), meta, lang="en", cart={"error": "phone"},
                                  checkout={"post_base": POST_BASE, "ordered": None, "draft": None})
        self.assertIn(".mz-form-input[aria-invalid=true]", refused)
        self.assertNotIn(".mz-form-input[aria-invalid=true]", html)
        with self.assertRaises(KeyError):
            render_document(checkout_tree(), meta, lang="en", country="zz")
