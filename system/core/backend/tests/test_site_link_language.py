"""Every internal link on a published page keeps the visitor's language.

The site serves its default language at the bare address and every other language only at
?lang=<code> (a /en/ path prefix is a 404). A page served in English whose links left the code
out dropped the visitor back into Arabic on their next click: the card, the product's name and
picture, the header buttons and the logo all did. The rule lives in one place
(render._site_link), so these tests render whole documents and read the links back.
"""
import html as _html
import re
import unittest

from app.framework.manifest import page_problems
from app.platform.site.render import _site_link, _with_lang, render_document

BASE = "/site/wirya"
SLUG = "ماوس-لوجيتك-b100-سلك"


def node(i, t, content=None, settings=None, children=None):
    out = {"id": i, "type": t, "settings": settings or {}, "content": content or {}}
    if children is not None:
        out["children"] = children
    return out


def both(**fields):
    return {"ar": dict(fields), "en": dict(fields)}


def tree():
    def text(i, value):
        return node(i, "text", {"ar": {"html": f"<p>{value}</p>"}, "en": {"html": f"<p>{value}</p>"}})
    return node("n_root01", "section", children=[node("n_cols01", "columns", children=[
        node("n_col001", "column", children=[
            node("n_btn001", "button", both(label="Shop", href="/shop")),
            node("n_btn002", "button", both(label="Out", href="https://example.org/x")),
            node("n_btn003", "button", both(label="Top", href="#top")),
            node("n_btn004", "button", both(label="Mail", href="mailto:hi@example.org")),
            node("n_btn005", "button", both(label="Find", href="/shop?q=mouse#list")),
            node("n_btn006", "button", both(label="Arabic", href="/shop?lang=ar")),
            node("n_card01", "card", both(href="/services"), children=[text("n_ctxt01", "Repairs")]),
            node("n_head01", "heading", both(text="Mouse", href=f"/product/{SLUG}")),
            node("n_img001", "image", both(src="/uploads/m.png", alt="Mouse", href=f"/product/{SLUG}")),
        ]),
    ])])


THEME = {
    "header": {
        "brand": "Wirya",
        "links": [{"href": "/shop", "label": "Shop"}, {"href": "https://example.org", "label": "Partner"}],
        "actions": [{"href": "/contact", "label": "Contact"}],
        "bar_links": [{"href": "/category", "label": "Categories"}],
        "bar_cta_label": "Offers", "bar_cta_href": "/offers",
        "icons": [{"icon": "cart", "label": "Cart", "href": "/cart"}],
        "search_enabled": True, "search_target": "/shop",
    },
    "footer": {
        "links": [{"href": "/policies", "label": "Policies"}],
        "groups": [{"title": "Help", "links": [{"href": "/faq", "label": "FAQ"}]}],
        "socials": [{"icon": "facebook", "label": "Facebook", "href": "https://facebook.com/wirya"}],
    },
}


def document(lang, languages=("ar", "en"), theme=THEME, **kwargs):
    meta = {"canonical": "https://wirya.example/site/wirya/home", "titles": {c: "Home" for c in languages},
            "languages": list(languages), "default_language": "ar"}
    return render_document(tree(), meta, theme, lang=lang, link_base=BASE, brand_href=BASE, **kwargs)


def hrefs(html):
    return [_html.unescape(h) for h in re.findall(r'href="([^"]*)"', html)]


class LinkLanguage(unittest.TestCase):
    def test_the_fixture_is_a_valid_page(self):
        self.assertEqual(page_problems(tree(), ("en", "ar")), [])

    def test_english_keeps_english_on_every_internal_link(self):
        html = document("en")
        links = hrefs(html)
        for target in ("/shop", "/services", f"/product/{SLUG}", "/contact", "/category",
                       "/offers", "/cart", "/policies", "/faq"):
            self.assertIn(f"{BASE}{target}?lang=en", links, target)
        # The product's name and its picture both lead to the English product page.
        self.assertEqual(links.count(f"{BASE}/product/{SLUG}?lang=en"), 2)
        # The logo / brand is the way home, in the visitor's language.
        self.assertIn(f'class="mz-site-brand-link" href="{BASE}?lang=en"', html)
        # An existing query and a fragment stay where they belong.
        self.assertIn(f"{BASE}/shop?q=mouse&lang=en#list", links)
        # A link that names its language on purpose keeps the one it names.
        self.assertIn(f"{BASE}/shop?lang=ar", links)
        # No internal link is left without the language.
        internal = [h for h in links if h.startswith("/")]
        self.assertTrue(internal)
        self.assertEqual([h for h in internal if "lang=" not in h], [])

    def test_external_anchor_mail_and_switch_links_are_untouched(self):
        links = hrefs(document("en"))
        for target in ("https://example.org/x", "https://example.org", "#top",
                       "mailto:hi@example.org", "https://facebook.com/wirya"):
            self.assertIn(target, links)
        # The language switch still leads to the bare (default language) address.
        self.assertIn("https://wirya.example/site/wirya/home", links)

    def test_the_default_language_keeps_bare_addresses(self):
        links = hrefs(document("ar"))
        self.assertIn(f"{BASE}/shop", links)
        self.assertIn(f"{BASE}/product/{SLUG}", links)
        self.assertIn(BASE, links)
        self.assertEqual([h for h in links if h.startswith("/") and "lang=en" in h], [])

    def test_a_one_language_site_adds_nothing(self):
        links = hrefs(document("en", languages=("en",)))
        self.assertIn(f"{BASE}/shop", links)
        self.assertEqual([h for h in links if "lang=en" in h], [])

    def test_the_search_form_carries_the_language_as_a_field(self):
        # A GET form throws its action's query away, so the language rides as a field.
        html = document("en")
        self.assertIn(f'action="{BASE}/shop" method="get"', html)
        self.assertIn('<input type="hidden" name="lang" value="en">', html)
        self.assertNotIn('name="lang"', document("ar"))

    def test_posts_keep_the_language_they_already_carried(self):
        forms = node("n_root02", "section", children=[node("n_cols02", "columns", children=[
            node("n_col002", "column", children=[
                node("n_atc001", "add_to_cart", {"en": {"label": "Add", "product": "p1"},
                                                 "ar": {"label": "أضف", "product": "p1"}}),
            ]),
        ])])
        self.assertEqual(page_problems(forms, ("en", "ar")), [])
        meta = {"titles": {"ar": "ت", "en": "T"}, "languages": ["ar", "en"], "default_language": "ar"}
        html = render_document(forms, meta, lang="en", link_base=BASE, cart_add_base="/cart/wirya/shop/add")
        self.assertIn('action="/cart/wirya/shop/add?lang=en"', html)


class WithLang(unittest.TestCase):
    def test_shapes(self):
        self.assertEqual(_with_lang("/site/w", "en"), "/site/w?lang=en")
        self.assertEqual(_with_lang("/site/w/shop?", "en"), "/site/w/shop?lang=en")
        self.assertEqual(_with_lang("/site/w/shop?p=2", "en"), "/site/w/shop?p=2&lang=en")
        self.assertEqual(_with_lang("/site/w/shop#x", "en"), "/site/w/shop?lang=en#x")
        self.assertEqual(_with_lang("/site/w/shop?language=x", "en"), "/site/w/shop?language=x&lang=en")
        self.assertEqual(_with_lang("/site/w/shop?lang=ar", "en"), "/site/w/shop?lang=ar")
        self.assertEqual(_with_lang("/site/w", None), "/site/w")
        self.assertEqual(_with_lang("/site/w", "en&x=1"), "/site/w")

    def test_site_link_only_touches_root_relative_links(self):
        self.assertEqual(_site_link("/a", BASE, "en"), f"{BASE}/a?lang=en")
        self.assertEqual(_site_link("/a", None, "en"), "/a?lang=en")
        self.assertEqual(_site_link("/a", BASE), f"{BASE}/a")
        for href in ("//evil.example/a", "https://x.example/a", "#a", "tel:+201000000000"):
            self.assertEqual(_site_link(href, BASE, "en"), href)


if __name__ == "__main__":
    unittest.main()
