"""The public page shows the page-title heading the Studio canvas shows.

A new page is seeded as a card holding a level-1 heading with the page title
(studio/newPage.ts). The public renderer used to drop that heading whenever the page had
any other heading after it (_drop_seeded_page_title, 19610d10), to avoid printing the
title twice under a hero. "Any other heading" included every product name on /shop and
/category, so those pages lost their title, kept the card it sat in, and visitors saw an
empty white box at the top while the owner saw the title in the Studio. The heading now
renders as authored: the visitor sees what the owner sees, and an unwanted title is
removed in the Studio.
"""
import unittest

from app.framework.manifest import page_problems
from app.platform.site.render import render_document

TITLES = {"ar": "المتجر", "en": "Shop"}


def node(i, t, content=None, settings=None, children=None):
    out = {"id": i, "type": t, "settings": settings or {}, "content": content or {}}
    if children is not None:
        out["children"] = children
    return out


def seeded_shop():
    """The live /shop shape: the seeded title card, then a row of product cards."""
    title = node("n_title1", "heading", {"ar": {"text": "المتجر"}, "en": {"text": "Shop"}},
                 {"desktop": {"level": 1}})
    body = node("n_body01", "column", settings={"desktop": {"padding": "l", "background": "card",
                                                            "rounded": True, "shadow": "m"}},
                children=[title])
    products = [node(f"n_prod{i:02d}", "column", children=[
        node(f"n_name{i:02d}", "heading", {"ar": {"text": f"منتج {i}"}, "en": {"text": f"Product {i}"}},
             {"desktop": {"level": 3}})]) for i in range(3)]
    return node("n_root01", "section", children=[
        node("n_cols01", "columns", children=[body]),
        node("n_cols02", "columns", children=products),
    ])


def render(lang, tree=None):
    meta = {"titles": TITLES, "languages": ["ar", "en"], "default_language": "ar"}
    return render_document(tree or seeded_shop(), meta, lang=lang, link_base="/site/wirya")


class PageTitleHeading(unittest.TestCase):
    def test_the_fixture_is_a_valid_page(self):
        self.assertEqual(page_problems(seeded_shop(), ("en", "ar")), [])

    def test_the_title_shows_in_its_card_in_both_languages(self):
        for lang, title in (("ar", "المتجر"), ("en", "Shop")):
            html = render(lang)
            self.assertIn(f'<h1 class="mz-heading" dir="auto">{title}</h1>', html)
            # The product names after it are still there.
            self.assertIn("mz-heading", html.split(title, 1)[1])

    def test_no_empty_card_is_left_at_the_top(self):
        for lang in ("ar", "en"):
            html = render(lang)
            self.assertNotIn('<div class="mz-column"></div>', html)

    def test_a_title_repeated_by_a_hero_is_shown_as_authored(self):
        # The case the old rule was written for: the owner sees both headings on the
        # canvas, so the visitor sees both too, and the owner removes the one they don't want.
        tree = seeded_shop()
        tree["children"][1]["children"][0]["children"][0]["content"] = {"ar": {"text": "المتجر"},
                                                                        "en": {"text": "Shop"}}
        self.assertEqual(render("en", tree).count(">Shop</h"), 2)


if __name__ == "__main__":
    unittest.main()
