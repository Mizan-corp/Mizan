"""Offline tests for the address book block (docs/storefront-accounts-design.md
D8): the visitor's saved addresses with edit-in-place, make-default and delete,
an inert sample everywhere else, and no form at all when nobody is signed in."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.render import render_page

CONTENT = {
    "en": {
        "title": "Your addresses",
        "empty_text": "You have not saved an address yet.",
        "label_label": "Label",
        "name_label": "Recipient name",
        "phone_label": "Phone",
        "address_label": "Address",
        "save_label": "Save address",
        "delete_label": "Delete",
        "default_label": "Make default",
        "default_badge": "Default",
        "saved_text": "Saved.",
        "error_text": "Check the name, phone and address.",
        "full_text": "You can save up to ten addresses.",
        "signin_text": "Sign in to see your addresses.",
    }
}


def tree(**over):
    node = {"id": "addr01", "type": "account_addresses", "settings": {}, "content": CONTENT}
    node.update(over)
    return node


def render(account, node=None):
    return render_page(node or tree(), lang="en", validate=False, account=account)


BASE = {"post_base": "/account/site/account", "state": "signed_in", "error": False,
        "name": None, "phone": None}

SAVED = [
    {"id": "11111111-1111-1111-1111-111111111111", "label": "Home", "recipient_name": "Ammar",
     "phone_e164": "+201012345678", "address_text": "12 Nile street, Suez", "is_default": True},
    {"id": "22222222-2222-2222-2222-222222222222", "label": "Work", "recipient_name": "Ammar",
     "phone_e164": "+201012345678", "address_text": "5 Canal road", "is_default": False},
]


class InertSampleTests(unittest.TestCase):
    def test_previews_get_a_sample_with_no_form_element(self):
        html = render(None)
        self.assertNotIn("<form", html)
        self.assertIn("mz-form-inert", html)
        self.assertIn("Your addresses", html)
        self.assertIn("Sample recipient", html)
        self.assertIn("Save address", html)
        self.assertIn("disabled", html)

    def test_the_sample_never_names_a_real_endpoint(self):
        html = render(None)
        self.assertNotIn("/address/", html)


class SignedOutTests(unittest.TestCase):
    def test_it_asks_the_visitor_to_sign_in_and_renders_no_form(self):
        html = render({**BASE, "state": "signed_out"})
        self.assertIn("Sign in to see your addresses.", html)
        self.assertNotIn("<form", html)
        self.assertNotIn("/address/", html)


class SignedInTests(unittest.TestCase):
    def account(self, **over):
        return {**BASE, "addresses": SAVED, **over}

    def test_each_address_is_editable_in_place(self):
        html = render(self.account())
        self.assertEqual(html.count('action="/account/site/account/address/save?lang=en"'), 3)
        self.assertIn('value="11111111-1111-1111-1111-111111111111"', html)
        self.assertIn("12 Nile street, Suez", html)
        self.assertIn("5 Canal road", html)

    def test_the_default_carries_the_badge_and_no_make_default_button(self):
        html = render(self.account())
        self.assertIn("Default", html)
        self.assertEqual(html.count('action="/account/site/account/address/default?lang=en"'), 1)

    def test_delete_is_offered_for_every_address(self):
        html = render(self.account())
        self.assertEqual(html.count('action="/account/site/account/address/delete?lang=en"'), 2)

    def test_the_empty_state_offers_only_the_add_form(self):
        html = render(self.account(addresses=[]))
        self.assertIn("You have not saved an address yet.", html)
        self.assertEqual(html.count('action="/account/site/account/address/save?lang=en"'), 1)
        self.assertNotIn("/address/delete", html)

    def test_every_form_carries_the_honeypot(self):
        html = render(self.account())
        self.assertEqual(html.count('name="website"'), html.count("<form"))

    def test_the_marker_speaks(self):
        self.assertIn("Saved.", render(self.account(marker="addr_ok")))
        self.assertIn("Check the name, phone and address.",
                      render(self.account(marker="addr_bad")))
        self.assertIn("You can save up to ten addresses.",
                      render(self.account(marker="addr_full")))

    def test_edited_copy_is_escaped(self):
        saved = [dict(SAVED[0], recipient_name='<img src=x onerror=alert(1)>')]
        html = render(self.account(addresses=saved))
        self.assertNotIn("<img", html)
        self.assertIn("&lt;img", html)
