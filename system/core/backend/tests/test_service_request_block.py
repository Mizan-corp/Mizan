"""The service request block: registry validation and the render modes.

The block lets a visitor ask for one of the Help Desk services the merchant
published. The request lands in Help Desk as an enquiry, never an order, so the form
carries no price and nothing payable. On the published runtime it is a real POST form
to /requests/...; previews, exports and the Studio canvas get a disabled sample that
can never post.
"""
import unittest

from app.framework.manifest import page_problems
from app.platform.site.render import render_page

KEY_A = "11111111-1111-4111-8111-111111111111"
KEY_B = "22222222-2222-4222-8222-222222222222"


def request_tree(content=None, lang="en"):
    return {
        "id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
            "children": [{
                "id": "n_col001", "type": "column", "settings": {}, "content": {},
                "children": [{
                    "id": "n_req001", "type": "service_request",
                    "settings": {"desktop": {}}, "content": {lang: content or {}},
                }],
            }],
        }],
    }


def published(*rows):
    return {"items": list(rows)}


ROWS = (
    {"key": KEY_A, "name": "Bathroom repair", "description": "Leaks.", "starting_price": "350 EGP"},
    {"key": KEY_B, "name": "Kitchen fitting", "description": None, "starting_price": None},
)


class ServiceRequestBlockTests(unittest.TestCase):
    def test_in_registry_and_validates(self):
        self.assertEqual(page_problems(request_tree()), [])
        self.assertEqual(page_problems(request_tree({"title": "x" * 121})) != [], True)

    def test_published_runtime_renders_a_post_form_with_the_published_services(self):
        html = render_page(request_tree({"title": "Request a service"}), lang="en",
                           form_action_base="/forms/site/home", services=published(*ROWS))
        self.assertIn('method="post" action="/requests/site/home/n_req001?lang=en"', html)
        self.assertIn(f'<option value="{KEY_A}">Bathroom repair</option>', html)
        self.assertIn(f'<option value="{KEY_B}">Kitchen fitting</option>', html)
        for name in ("name", "phone", "service", "note", "website"):
            self.assertIn(f'name="{name}"', html)

    def test_no_price_or_description_is_ever_rendered_in_the_form(self):
        html = render_page(request_tree(), lang="en", form_action_base="/forms/site/home",
                           services=published(*ROWS))
        self.assertNotIn("350", html)
        self.assertNotIn("EGP", html)
        self.assertNotIn("Starting from", html)
        self.assertNotIn("Leaks.", html)

    def test_the_visitor_sees_the_success_message_after_a_request(self):
        html = render_page(request_tree({"success_message": "Got it."}), lang="en",
                           form_action_base="/forms/site/home", form_sent="n_req001",
                           services=published(*ROWS))
        self.assertIn('<p class="mz-form-success" role="status">Got it.</p>', html)
        other = render_page(request_tree({"success_message": "Got it."}), lang="en",
                            form_action_base="/forms/site/home", form_sent="n_other1",
                            services=published(*ROWS))
        self.assertNotIn("mz-form-success", other)

    def test_the_success_message_shows_a_valid_reference_escaped_and_ignores_others(self):
        def render(ref):
            rows = published(*ROWS)
            rows["sent_ref"] = ref
            return render_page(request_tree({"success_message": "Got it."}), lang="en",
                               form_action_base="/forms/site/home", form_sent="n_req001", services=rows)
        self.assertIn('Your request number: <bdi dir="ltr">ENQ-0A1B2C3D4E</bdi>', render("ENQ-0A1B2C3D4E"))
        for bad in ("ENQ-<script>", "ENQ-0a1b2c3d4e", "ENQ-0A1B2C3D4EF", "x", "", None):
            self.assertNotIn("mz-form-ref", render(bad), bad)
        other = render_page(request_tree({}), lang="en", form_action_base="/forms/site/home",
                            form_sent="n_other1", services={**published(*ROWS), "sent_ref": "ENQ-0A1B2C3D4E"})
        self.assertNotIn("ENQ-0A1B2C3D4E", other)

    def test_nothing_published_shows_the_empty_message_and_no_form(self):
        html = render_page(request_tree({"empty_message": "Nothing yet."}), lang="en",
                           form_action_base="/forms/site/home", services=published())
        self.assertIn("Nothing yet.", html)
        self.assertNotIn("<form", html)

    def test_a_service_without_a_key_cannot_be_chosen(self):
        html = render_page(request_tree(), lang="en", form_action_base="/forms/site/home",
                           services=published({"name": "No key", "description": None,
                                               "starting_price": None}))
        self.assertNotIn("<form", html)

    def test_previews_and_exports_get_an_inert_sample_that_can_never_post(self):
        html = render_page(request_tree(), lang="en")
        self.assertIn("mz-form-inert", html)
        self.assertNotIn("<form", html)
        self.assertIn("disabled", html)
        self.assertNotIn('name="website"', html)

    def test_service_names_are_escaped(self):
        html = render_page(request_tree(), lang="en", form_action_base="/forms/site/home",
                           services=published({"key": KEY_A, "name": "<script>x</script>",
                                               "description": None, "starting_price": None}))
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)


if __name__ == "__main__":
    unittest.main()
