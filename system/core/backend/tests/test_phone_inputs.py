"""Phone inputs and the phone-or-email contact form (round-7 trial).

Every phone input the public renderer draws is type="tel" with inputmode="tel",
autocomplete="tel" and dir="ltr", so a phone shows the number keypad and the number reads
left to right on an Arabic page: the contact form, the service request, the checkout, the
account sign-in, the address book and the repair tracker.

A contact form with a phone field takes the phone or the email (public_forms.py checks at
least one): neither input is required, a line above them says so in the page's language, and
a post sent back with ?form_error=<node> shows that line as the error. A form without a phone
field keeps its email required.
"""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import render  # noqa: E402
from app.platform.site.render import render_page  # noqa: E402

TEL = ('type="tel"', 'inputmode="tel"', 'autocomplete="tel"', 'dir="ltr"')
NEEDED = {"ar": "اكتب رقم موبايلك أو إيميلك", "en": "Enter your phone number or email"}


def tree(ntype, node_id="n_blk001", settings=None, content=None):
    return {"id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
            "children": [{"id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
                          "children": [{"id": "n_col001", "type": "column", "settings": {}, "content": {},
                                        "children": [{"id": node_id, "type": ntype,
                                                      "settings": {"desktop": settings or {}},
                                                      "content": content or {}}]}]}]}


def inputs(html, name):
    return re.findall(r'<input[^>]*\bname="%s"[^>]*>' % name, html)


def phone_inputs(html):
    return re.findall(r'<input[^>]*type="tel"[^>]*>', html)


class EveryPhoneInputShowsTheNumberKeypad(unittest.TestCase):
    def assert_tel(self, html, name="phone", count=1):
        found = inputs(html, name) if name else phone_inputs(html)
        self.assertEqual(len(found), count, html)
        for tag in found:
            for attr in TEL:
                self.assertIn(attr, tag)
            self.assertNotIn('type="text"', tag)

    def test_the_contact_form(self):
        for lang in ("ar", "en"):
            html = render_page(tree("form", settings={"field_name": True, "field_phone": True}), lang,
                               form_action_base="/forms/site/contact")
            self.assert_tel(html)

    def test_the_service_request(self):
        services = {"items": [{"key": "11111111-1111-4111-8111-111111111111", "name": "صيانة"}]}
        self.assert_tel(render_page(tree("service_request"), "ar", form_action_base="/forms/site/home",
                                    services=services))
        self.assert_tel(render_page(tree("service_request"), "ar"))  # the inert sample too

    def test_the_checkout(self):
        self.assert_tel(render_page(tree("checkout"), "ar",
                                    checkout={"post_base": "/cart/site/checkout/checkout", "ordered": None}))

    def test_the_account_sign_in_and_its_code_step(self):
        for state in ("signed_out", "code_entry"):
            account = {"state": state, "post_base": "/account/site/account"}
            self.assert_tel(render_page(tree("account"), "ar", validate=False, account=account))
        self.assert_tel(render_page(tree("account"), "ar", validate=False), name=None)  # inert sample

    def test_the_address_book(self):
        account = {"state": "signed_in", "post_base": "/account/site/account",
                   "addresses": [{"id": "a1", "label": "البيت", "recipient_name": "منى",
                                  "phone_e164": "+201001234567", "address_text": "السويس", "is_default": True}]}
        html = render_page(tree("account_addresses"), "ar", validate=False, account=account)
        found = inputs(html, "phone")
        self.assertGreaterEqual(len(found), 1)
        for tag in found:
            for attr in TEL:
                self.assertIn(attr, tag)

    def test_the_repair_tracker(self):
        self.assert_tel(render_page(tree("maintenance_track"), "ar", validate=False,
                                    track={"post_base": "/track/site/track"}))

    def test_no_other_input_is_drawn_as_a_phone(self):
        html = render_page(tree("form", settings={"field_name": True, "field_phone": True}), "ar")
        for name in ("name", "email"):
            self.assertNotIn('inputmode="tel"', inputs(html, name)[0])


class ThePhoneOrEmailContactForm(unittest.TestCase):
    BOTH = {"field_name": True, "field_phone": True}

    def test_neither_is_required_and_a_line_says_one_is_enough(self):
        for lang in ("ar", "en"):
            html = render_page(tree("form", settings=self.BOTH), lang, form_action_base="/forms/site/contact")
            email, phone = inputs(html, "email")[0], inputs(html, "phone")[0]
            self.assertNotIn("required", email)
            self.assertNotIn("required", phone)
            hint = f'<p class="mz-form-note" id="mz-f-n_blk001-contact">{NEEDED[lang]}</p>'
            self.assertIn(hint, html)
            self.assertIn('aria-describedby="mz-f-n_blk001-contact"', email)
            self.assertIn('aria-describedby="mz-f-n_blk001-contact"', phone)
            self.assertNotIn('role="alert"', html)
            # The message is still required.
            self.assertRegex(html, r'<textarea[^>]*name="message"[^>]*required')

    def test_a_post_sent_back_shows_the_line_as_the_error(self):
        for lang in ("ar", "en"):
            html = render_page(tree("form", settings=self.BOTH), lang, form_action_base="/forms/site/contact",
                               form_error="n_blk001")
            self.assertIn(f'<p class="mz-form-error" id="mz-f-n_blk001-contact" role="alert">{NEEDED[lang]}</p>',
                          html)
            self.assertNotIn('class="mz-form-note"', html)

    def test_the_error_is_only_for_its_own_form_and_never_after_a_success(self):
        other = render_page(tree("form", settings=self.BOTH), "ar", form_error="n_other01")
        self.assertNotIn('role="alert"', other)
        sent = render_page(tree("form", settings=self.BOTH), "ar", form_error="n_blk001", form_sent="n_blk001")
        self.assertNotIn('class="mz-form-error"', sent)
        junk = render_page(tree("form", settings=self.BOTH), "ar", form_error='"><script>')
        self.assertNotIn("<script>", junk)
        self.assertNotIn('role="alert"', junk)

    def test_the_error_does_not_leak_into_the_next_render(self):
        render_page(tree("form", settings=self.BOTH), "ar", form_error="n_blk001")
        self.assertIsNone(render._FORM_ERROR.get())
        self.assertNotIn('role="alert"', render_page(tree("form", settings=self.BOTH), "ar"))

    def test_render_document_carries_the_error(self):
        html = render.render_document(tree("form", settings=self.BOTH), {"titles": {"ar": "تواصل"},
                                                                          "languages": ["ar"]},
                                      lang="ar", form_action_base="/forms/site/contact", form_error="n_blk001")
        self.assertIn(f'role="alert">{NEEDED["ar"]}</p>', html)

    def test_a_form_without_a_phone_keeps_its_email_required_and_no_line(self):
        for settings in ({"field_name": True}, {"field_name": True, "field_phone": False}):
            html = render_page(tree("form", settings=settings), "ar", form_action_base="/forms/site/contact",
                               form_error="n_blk001")
            self.assertIn("required", inputs(html, "email")[0])
            self.assertNotIn(NEEDED["ar"], html)

    def test_a_phone_only_form_has_no_email_line(self):
        html = render_page(tree("form", settings={"field_phone": True, "field_email": False}), "ar")
        self.assertEqual(inputs(html, "email"), [])
        self.assertNotIn(NEEDED["ar"], html)


if __name__ == "__main__":
    unittest.main()
