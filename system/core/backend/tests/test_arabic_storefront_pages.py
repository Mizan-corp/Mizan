"""The Arabic storefront pages the rebuild proof published, rendered the way the visitor route does.

The proof tenant built /services, /cart and /checkout from the Studio presets, which store a
block's copy in English only. On the Arabic page that meant: the catalogue's price line read
"Starting from: 50 EGP", the cart and checkout printed Quantity / Update / Remove / Total /
Name / Phone / Address / Notes / Place order, and the blocks' own titles ("Our services",
"Request a service") were dropped. The labels now take the product's Arabic default; a title the
author wrote in one language only falls back to that language, the way a card section's plan
does, rather than being invented or dropped. A title that is still the preset's own English line
renders as the preset's Arabic line.
"""
import json
import unittest
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

from app.activities.general.modules.helpdesk.storefront import provider as prov
from app.framework.storefront_runtime import SourceContext
from app.platform.site.render import render_page
from app.platform.tenancy.context import current_tenant_id

# The preset copy, exactly as nativePresets.ts seeds it: English only.
SERVICES_CATALOG = {"title": "Our services", "empty_message": "No services are listed yet.",
                    "starting_price_label": "Starting from"}
SERVICE_REQUEST = {"title": "Request a service", "intro": "Tell us what you need and we will call you.",
                   "name_label": "Your name", "phone_label": "Phone number", "service_label": "Service",
                   "note_label": "What do you need?", "submit_label": "Send request"}
CART = {"title": "Shopping cart", "empty_message": "Your cart is empty.", "qty_label": "Quantity",
        "update_label": "Update", "remove_label": "Remove", "total_label": "Total"}
CHECKOUT = {"title": "Checkout", "name_label": "Name", "phone_label": "Phone", "address_label": "Address",
            "notes_label": "Notes", "submit_label": "Place order",
            "success_message": "Thank you! We will call you to confirm your order.", "order_label": "Order number"}

PRODUCT = "b2c975ac-32ac-4813-9b35-e43069616c5f"


def page(*blocks):
    """A page as the Studio saves it: section > columns > column > block, plus a bilingual h1."""
    heading = {"id": "n_head01", "type": "heading", "settings": {"desktop": {"level": 1}},
               "content": {"ar": {"text": "الخدمات"}, "en": {"text": "Services"}}}
    children = [heading] + [{"id": f"n_block{i}", "type": ntype, "settings": {"desktop": {}}, "content": content}
                            for i, (ntype, content) in enumerate(blocks)]
    return {"id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
            "children": [{"id": "n_cols01", "type": "columns", "settings": {"desktop": {}}, "content": {},
                          "children": [{"id": "n_col001", "type": "column", "settings": {}, "content": {},
                                        "children": children}]}]}


def services(price):
    return {"items": [{"key": "k1", "name": "فك كلمة مرور الجهاز", "description": None, "starting_price": price}]}


class TheArabicServicesPage(unittest.TestCase):
    def setUp(self):
        self.html = render_page(page(("services_catalog", {"en": SERVICES_CATALOG}),
                                     ("service_request", {"en": SERVICE_REQUEST})),
                                lang="ar", form_action_base="/forms/site/services",
                                services=services("50 ج.م"))

    def test_the_price_line_is_arabic(self):
        self.assertIn('<p class="mz-service-price">يبدأ من: 50 ج.م</p>', self.html)
        self.assertNotIn("Starting from", self.html)

    def test_an_untouched_preset_title_renders_the_presets_arabic(self):
        # The English line is the Studio preset's own default (test_preset_default_titles.py).
        self.assertIn('<p class="mz-form-title">خدماتنا</p>', self.html)
        self.assertIn('<p class="mz-form-title">اطلب خدمة</p>', self.html)
        self.assertIn('<p class="mz-form-note">أخبرنا بما تحتاجه وسنتصل بك.</p>', self.html)
        self.assertNotIn("Our services", self.html)

    def test_an_english_only_title_the_owner_wrote_still_falls_back(self):
        html = render_page(page(("services_catalog", {"en": {**SERVICES_CATALOG, "title": "Repairs we do"}})),
                           lang="ar", services=services("50 ج.م"))
        self.assertIn('<p class="mz-form-title" lang="en" dir="auto">Repairs we do</p>', html)

    def test_the_request_form_keeps_its_arabic_labels(self):
        for label in ("الاسم", "رقم الهاتف", "إرسال الطلب"):
            self.assertIn(label, self.html)
        self.assertNotIn("Your name", self.html)

    def test_the_page_heading_is_unchanged(self):
        self.assertIn(">الخدمات</h1>", self.html)

    def test_an_arabic_title_wins_and_carries_no_fallback_marker(self):
        html = render_page(page(("services_catalog", {"en": SERVICES_CATALOG, "ar": {"title": "خدماتنا"}})),
                           lang="ar", services=services("50 ج.م"))
        self.assertIn('<p class="mz-form-title">خدماتنا</p>', html)
        self.assertNotIn("Our services", html)

    def test_the_english_page_is_unchanged(self):
        html = render_page(page(("services_catalog", {"en": SERVICES_CATALOG})), lang="en",
                           services=services("50 EGP"))
        self.assertIn('<p class="mz-form-title">Our services</p>', html)
        self.assertIn('<p class="mz-service-price">Starting from: 50 EGP</p>', html)

    def test_an_empty_catalogue_says_so_in_arabic(self):
        html = render_page(page(("services_catalog", {"en": SERVICES_CATALOG})), lang="ar",
                           services={"items": []})
        self.assertIn("لا توجد خدمات متاحة حاليًا.", html)


class TheArabicCartAndCheckout(unittest.TestCase):
    def test_the_cart_line_and_total_are_arabic(self):
        cart = {"lines": [{"id": PRODUCT, "name": "ماوس لوجيتك", "qty": 1, "unit": "265 ج.م", "total": "265 ج.م"}],
                "total": "265 ج.م", "set_base": "/cart/site/cart/set"}
        html = render_page(page(("cart", {"en": CART})), lang="ar", cart=cart)
        for label in (">الكمية<", ">تحديث</button>", ">إزالة</button>", "<span>الإجمالي</span>"):
            self.assertIn(label, html)
        for english in ("Quantity", ">Update<", ">Remove<", ">Total<"):
            self.assertNotIn(english, html)
        self.assertIn('<p class="mz-cart-title">سلة التسوق</p>', html)

    def test_the_checkout_form_is_arabic(self):
        html = render_page(page(("checkout", {"en": CHECKOUT})), lang="ar",
                           cart={"lines": [], "total": "", "set_base": "/cart/site/cart/set"},
                           checkout={"post_base": "/cart/site/checkout/checkout"})
        for label in (">الاسم<", ">رقم الهاتف<", ">العنوان<", ">ملاحظات<", ">تأكيد الطلب</button>"):
            self.assertIn(label, html)
        for english in (">Name<", ">Phone<", ">Address<", ">Notes<", ">Place order<"):
            self.assertNotIn(english, html)


class TheStartingPriceIsWrittenThePagesWay(unittest.IsolatedAsyncioTestCase):
    async def _price(self, language, amount=Decimal("50.00"), currency="EGP"):
        db = AsyncMock()
        db.scalar.return_value = json.dumps({"schema": prov.SCHEMA_V1, "offerings": [PRODUCT],
                                             "show_description": False, "show_starting_price": True})
        result = MagicMock()
        result.all.return_value = [(PRODUCT, "فك كلمة مرور الجهاز", "Device password unlock", amount, currency, "starting_at")]
        db.execute.return_value = result
        from uuid import UUID
        tid = UUID(PRODUCT)
        token = current_tenant_id.set(tid)
        try:
            items = await prov.helpdesk_providers(db)[0].read(SourceContext(tid, language, frozenset({"helpdesk"})), 8)
        finally:
            current_tenant_id.reset(token)
        return items[0]["starting_price"]

    async def test_an_arabic_page_reads_arabic_money(self):
        self.assertEqual(await self._price("ar"), "50 ج.م")
        self.assertEqual(await self._price("ar", Decimal("1500.50")), "1,500.50 ج.م")

    async def test_an_english_page_is_unchanged(self):
        self.assertEqual(await self._price("en"), "50 EGP")

    async def test_a_currency_outside_the_money_bound_keeps_its_plain_text(self):
        self.assertEqual(await self._price("ar", currency="QAR"), "50.00 QAR")


if __name__ == "__main__":
    unittest.main()
