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


SENT = {"phone": "+201001234567", "masked": "+20 100 \u2022\u2022\u2022 \u2022\u202267", "via": "whatsapp",
        "minutes": 5, "resend_after": 60, "can_resend": False}


class CodeSentTests(unittest.TestCase):
    """sf9 trial: after «أرسل لي الكود» the code step says where the code went, for how long it
    works and when a new one may be asked for, with the way back to the number."""

    def account(self, lang="en", **sent):
        return render_page(tree(), lang=lang, validate=False,
                           account={**BASE, "state": "code_entry", "error": False, "code": {**SENT, **sent}})

    def test_whatsapp_names_the_masked_number_above_the_code_field(self):
        html = self.account()
        line = ('<p class="mz-form-success mz-account-sent" role="status">We sent a code on WhatsApp to '
                '<bdi dir="ltr">+20 100 \u2022\u2022\u2022 \u2022\u202267</bdi>.</p>')
        self.assertIn(line, html)
        self.assertLess(html.index(line), html.index('name="code"'))
        self.assertIn("The code works for 5 minutes. You can ask for a new code after a minute.", html)
        self.assertIn('<a class="mz-account-change" href="?lang=en">Change number</a>', html)
        # The full number is only the form's own hidden value; nothing asks for it again.
        self.assertIn('<input type="hidden" name="phone" value="+201001234567">', html)
        self.assertNotIn('id="mz-acct-acct01-phone"', html)
        self.assertEqual(html.count("+201001234567"), 1)
        self.assertNotIn("Send again", html)

    def test_the_shop_passing_it_on_says_so(self):
        html = self.account(via="shop")
        self.assertIn("The shop will contact you on <bdi dir=\"ltr\">+20 100", html)
        self.assertNotIn("WhatsApp", html)
        ar = self.account("ar", via="shop")
        self.assertIn("المحل هيتواصل معاك على <bdi dir=\"ltr\">+20 100", ar)
        self.assertIn("ويقولك الكود.", ar)

    def test_arabic(self):
        html = self.account("ar")
        self.assertIn('بعتنالك كود على واتساب على <bdi dir="ltr">+20 100', html)
        self.assertIn("الكود صالح 5 دقايق. تقدر تطلب كود جديد بعد دقيقة.", html)
        self.assertIn('href="?lang=ar">غيّر الرقم</a>', html)

    def test_send_again_once_a_new_code_is_taken(self):
        html = self.account(can_resend=True)
        self.assertNotIn("after a minute", html)
        self.assertIn('<form class="mz-account-resend" method="post" action="/account/site/account/code?lang=en">'
                      '<input type="hidden" name="phone" value="+201001234567">', html)
        self.assertIn(">Send again</button>", html)
        self.assertIn(">ابعت تاني</button>", self.account("ar", can_resend=True))

    def test_without_a_live_code_the_step_is_as_before(self):
        html = render({**BASE, "state": "code_entry", "error": False, "code": None})
        self.assertIn('id="mz-acct-acct01-phone"', html)
        self.assertNotIn("mz-account-sent", html)

    def test_the_page_carries_the_lines_style_only_with_them(self):
        from app.platform.site.render import render_document

        page = {"id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
                "children": [{"id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
                              "children": [{"id": "n_col001", "type": "column", "settings": {}, "content": {},
                                            "children": [tree(id="n_acct001")]}]}]}
        meta = {"titles": {"en": "Account"}, "languages": ["en"]}
        code = {**BASE, "state": "code_entry", "error": False}
        self.assertIn(".mz-account-hint{", render_document(page, meta, lang="en", account={**code, "code": SENT}))
        self.assertNotIn(".mz-account-hint{", render_document(page, meta, lang="en", account=code))

    def test_a_code_asked_for_twice_says_one_is_there_and_when_to_ask_again(self):
        # The button pressed twice, or a number whose code is a moment old (sf12): not a refusal.
        for lang, line in (("en", "A code was asked for this number a moment ago. Enter it here, or ask for a new one in a minute."),
                           ("ar", "فيه كود اتطلب للرقم ده من شوية. اكتبه هنا، أو اطلب كود جديد بعد دقيقة.")):
            html = render_page(tree(), lang=lang, validate=False,
                               account={**BASE, "state": "code_entry", "error": False, "marker": "wait"})
            self.assertIn(f'<p class="mz-form-success" role="status">{line}</p>', html)
            self.assertIn('name="phone"', html)
            self.assertIn('name="code"', html)
        # The browser that asked has the code's own line, which says both already.
        self.assertNotIn("a moment ago", self.account(marker="wait"))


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


IN = {**BASE, "state": "signed_in", "name": "منى", "phone": "+201012345678"}


class DeleteMyAccountTests(unittest.TestCase):
    """A visitor can delete their own account: a link, a step that asks, and the delete is that
    step's POST. Showing the step never deletes anything."""

    def page(self, lang="en", **account):
        return render_page(tree(), lang=lang, validate=False, account={**IN, **account})

    def test_signed_in_offers_the_link_to_the_step_that_asks(self):
        html = self.page()
        self.assertIn('<p class="mz-account-delete-link"><a href="?account=delete&amp;lang=en">Delete my account</a></p>',
                      html)
        self.assertNotIn("/delete?", html)  # no form that deletes until the visitor asks
        self.assertIn('href="?account=delete&amp;lang=ar">احذف حسابي</a>', self.page("ar"))

    def test_the_step_says_what_goes_and_what_stays_then_posts_yes(self):
        html = self.page(marker="delete")
        self.assertIn('<p class="mz-account-delete-title" role="alert">Delete your account?</p>', html)
        self.assertIn("Orders you placed stay with the shop", html)
        self.assertIn('<form class="mz-account-delete" method="post" action="/account/site/account/delete?lang=en">'
                      '<input type="hidden" name="confirm" value="yes">', html)
        self.assertIn('name="website"', html)  # the honeypot, like every visitor form
        self.assertIn(">Yes, delete my account</button>", html)
        self.assertIn('<a class="mz-account-delete-no" href="?lang=en">No, go back</a>', html)
        self.assertNotIn("/signout?", html)
        ar = self.page("ar", marker="delete")
        self.assertIn("تحذف حسابك؟", ar)
        self.assertIn(">أيوه، احذف حسابي</button>", ar)
        self.assertIn(">لا، ارجع</a>", ar)

    def test_a_signed_out_visitor_never_gets_the_step(self):
        html = render({**BASE, "marker": "delete"})
        self.assertNotIn("/delete?", html)
        self.assertIn('action="/account/site/account/code?lang=en"', html)


class WhatJustHappenedTests(unittest.TestCase):
    def out(self, marker, lang="en"):
        return render_page(tree(), lang=lang, validate=False, account={**BASE, "marker": marker})

    def test_signing_out_says_so(self):
        # sf10 trial: sign-out landed on ?account=out with nothing said.
        self.assertIn('<p class="mz-form-success" role="status">You\'re signed out.</p>', self.out("out"))
        self.assertIn('role="status">تم تسجيل خروجك.</p>', self.out("out", "ar"))

    def test_a_deleted_account_says_so(self):
        self.assertIn('role="status">Your account is deleted. Orders you placed stay with the shop.</p>',
                      self.out("deleted"))
        self.assertIn('role="status">اتمسح حسابك. طلباتك اللي اتعملت فاضلة عند المحل.</p>', self.out("deleted", "ar"))

    def test_nothing_is_said_on_a_plain_visit(self):
        self.assertNotIn('role="status"', self.out(None))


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
