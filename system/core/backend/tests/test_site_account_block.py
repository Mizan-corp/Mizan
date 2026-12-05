"""Offline tests for the Account block (docs/storefront-accounts-design.md D11):
one block, three states on the published runtime, and an inert sample everywhere
else. The visitor route passes the state; the renderer never decides it."""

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
        "title": "Your account",
        "phone_label": "Phone number",
        "send_label": "Send me a code",
        "code_label": "The code",
        "verify_label": "Verify",
        "signed_in_message": "You are signed in.",
        "signout_label": "Sign out",
        "error_text": "That code is not right. Try again.",
    }
}


def tree(**over):
    node = {"id": "acct01", "type": "account", "settings": {}, "content": CONTENT}
    node.update(over)
    return node


def render(account, node=None):
    return render_page(node or tree(), lang="en", validate=False, account=account)


BASE = {"post_base": "/account/site/account", "state": "signed_out", "error": False,
        "name": None, "phone": None}


class SignedOutTests(unittest.TestCase):
    def test_it_posts_the_phone_to_the_code_endpoint(self):
        html = render(BASE)
        self.assertIn('action="/account/site/account/code?lang=en"', html)
        self.assertIn('name="phone"', html)
        self.assertIn("Send me a code", html)
        self.assertIn("Your account", html)
        self.assertNotIn("disabled", html)

    def test_it_carries_the_honeypot_like_every_visitor_form(self):
        self.assertIn('name="website"', render(BASE))


class CodeEntryTests(unittest.TestCase):
    def account(self, error=False):
        return {**BASE, "state": "code_entry", "error": error}

    def test_it_posts_phone_and_code_to_verify(self):
        html = render(self.account())
        self.assertIn('action="/account/site/account/verify?lang=en"', html)
        self.assertIn('name="phone"', html)
        self.assertIn('name="code"', html)
        self.assertIn('inputmode="numeric"', html)
        self.assertIn("Verify", html)

    def test_a_bad_code_shows_the_error_copy(self):
        html = render(self.account(error=True))
        self.assertIn("That code is not right. Try again.", html)
        self.assertIn('role="alert"', html)

    def test_no_error_copy_without_an_error(self):
        self.assertNotIn('role="alert"', render(self.account()))


class SignedInTests(unittest.TestCase):
    def test_it_greets_the_visitor_and_offers_sign_out(self):
        html = render({**BASE, "state": "signed_in", "name": "منى", "phone": "+201012345678"})
        self.assertIn("You are signed in.", html)
        self.assertIn("منى", html)
        self.assertIn('action="/account/site/account/signout?lang=en"', html)
        self.assertIn("Sign out", html)
        self.assertNotIn('name="code"', html)

    def test_a_visitor_without_a_name_falls_back_to_the_phone(self):
        html = render({**BASE, "state": "signed_in", "name": None, "phone": "+201012345678"})
        self.assertIn("+201012345678", html)


class InertSampleTests(unittest.TestCase):
    def test_previews_and_exports_never_post(self):
        html = render(None)
        self.assertNotIn("<form", html)
        self.assertIn("disabled", html)
        self.assertIn("Send me a code", html)


class EscapingTests(unittest.TestCase):
    def test_content_is_escaped(self):
        node = tree(content={"en": {**CONTENT["en"], "title": "<script>x</script>"}})
        html = render(BASE, node)
        self.assertNotIn("<script>x</script>", html)
        self.assertIn("&lt;script&gt;", html)


if __name__ == "__main__":
    unittest.main()
