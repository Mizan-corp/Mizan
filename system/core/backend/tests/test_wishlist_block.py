"""Offline tests for the wishlist blocks (docs/storefront-accounts-design.md D9):
the save-for-later entry the card projection appends, and the list it fills. The
entry is live only for a signed-in visitor; everything else is inert."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.render import render_page

TOGGLE = {"en": {"label": "Save for later", "product": "3f2b1c1e-9d1a-4f0a-9d3f-7a0b6a2f9c11"}}
LIST = {
    "en": {
        "title": "Saved items",
        "empty_text": "You have not saved anything yet.",
        "signin_text": "Sign in to see your saved items.",
        "remove_label": "Remove",
    }
}
BASE = {"post_base": "/account/site/account", "state": "signed_in", "error": False,
        "name": None, "phone": None}
PRODUCT = "3f2b1c1e-9d1a-4f0a-9d3f-7a0b6a2f9c11"


def render(node, account):
    return render_page(node, lang="en", validate=False, account=account)


def toggle():
    return {"id": "wsh01", "type": "wishlist_toggle", "settings": {}, "content": TOGGLE}


def wishlist():
    return {"id": "wl01", "type": "account_wishlist", "settings": {}, "content": LIST}


class ToggleTests(unittest.TestCase):
    def test_a_signed_in_visitor_gets_a_live_form(self):
        html = render(toggle(), BASE)
        self.assertIn('action="/account/site/account/wishlist/add?lang=en"', html)
        self.assertIn(f'value="{PRODUCT}"', html)
        self.assertIn("Save for later", html)
        self.assertNotIn("disabled", html)

    def test_the_form_carries_the_honeypot(self):
        self.assertIn('name="website"', render(toggle(), BASE))

    def test_a_signed_out_visitor_gets_an_inert_button(self):
        html = render(toggle(), {**BASE, "state": "signed_out"})
        self.assertNotIn("<form", html)
        self.assertIn("mz-wish-inert", html)
        self.assertIn("disabled", html)

    def test_previews_get_an_inert_button_and_no_endpoint(self):
        html = render(toggle(), None)
        self.assertNotIn("<form", html)
        self.assertNotIn("/wishlist/", html)
        self.assertIn("disabled", html)


class ListTests(unittest.TestCase):
    def test_it_lists_saved_products_with_a_remove_form_each(self):
        html = render(wishlist(), {**BASE, "wishlist": [
            {"product_id": PRODUCT, "name": "Chosen product"},
            {"product_id": "11111111-1111-1111-1111-111111111111", "name": "Another"},
        ]})
        self.assertEqual(html.count('action="/account/site/account/wishlist/remove?lang=en"'), 2)
        self.assertIn("Chosen product", html)
        self.assertIn("Remove", html)

    def test_the_empty_state_says_so(self):
        html = render(wishlist(), {**BASE, "wishlist": []})
        self.assertIn("You have not saved anything yet.", html)
        self.assertNotIn("/wishlist/remove", html)

    def test_a_signed_out_visitor_is_asked_to_sign_in(self):
        html = render(wishlist(), {**BASE, "state": "signed_out"})
        self.assertIn("Sign in to see your saved items.", html)
        self.assertNotIn("<form", html)

    def test_previews_get_an_inert_sample(self):
        html = render(wishlist(), None)
        self.assertNotIn("<form", html)
        self.assertIn("mz-form-inert", html)
        self.assertIn("Sample product", html)

    def test_a_hostile_product_name_is_escaped(self):
        html = render(wishlist(), {**BASE, "wishlist": [
            {"product_id": PRODUCT, "name": "<script>alert(1)</script>"}]})
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
