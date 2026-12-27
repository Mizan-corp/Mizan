"""The widths today's storefront pages offer (platform/site/photos.py): product cards, the product
page's gallery and thumbnails, the cart's lines and the logo.

A photo the media pipeline knows gets AVIF and WebP `srcset`, `sizes` as wide as it is drawn and its
own `width` and `height`; a copy no smaller than the original is never offered. A photo it doesn't
know is drawn exactly as before.
"""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import shop_render  # noqa: E402
from app.platform.site.photos import contained, photo_html, srcsets  # noqa: E402
from tests.test_shop_render import P1, THEME, card, doc, listing_data, node, page  # noqa: E402

PHOTO = "/uploads/t/abc/product_image/p1-0123456789ab.webp"
LOGO = "/uploads/t/abc/site_image/file-0123456789ab.png"


def facts(w, h, size=50_000, webp=((320, 5_000), (640, 12_000), (1000, 30_000)), avif=((320, 3_000), (640, 8_000), (1000, 20_000))):
    return {"width": w, "height": h, "focal": [0.5, 0.5], "size": size, "widths": [
        {"w": x, "h": round(x * h / w), "type": f"image/{t}", "url": f"/uploads/t/abc/product_image_width/{x}.{t}", "size": n}
        for t, ladder in (("webp", webp), ("avif", avif)) for x, n in ladder]}


def listed(srcset):
    return {int(w): url for url, w in re.findall(r"(\S+) (\d+)w", srcset)}


class SrcsetTests(unittest.TestCase):
    def test_both_types_smallest_first(self):
        webp, avif = srcsets(facts(1000, 1000), PHOTO)
        self.assertEqual(list(listed(webp)), [320, 640, 1000])
        self.assertEqual(list(listed(avif)), [320, 640, 1000])

    def test_a_copy_no_smaller_than_the_original_is_never_offered(self):
        # The full-width copies came out bigger than the 10 KB original: the original stands at its
        # own width, and AVIF, which can't take it, is not offered at all.
        webp, avif = srcsets(facts(1000, 1000, size=10_000), PHOTO)
        self.assertEqual(listed(webp), {320: "/uploads/t/abc/product_image_width/320.webp", 1000: PHOTO})
        self.assertEqual(avif, "")
        # The AVIF at full width is smaller, the WebP is not: each list still reaches full width.
        webp, avif = srcsets(facts(1000, 1000, size=25_000), PHOTO)
        self.assertEqual(listed(webp)[1000], PHOTO)
        self.assertEqual(list(listed(avif)), [320, 640, 1000])

    def test_no_copy_worth_offering_leaves_the_original_alone(self):
        self.assertEqual(srcsets(facts(1000, 1000, size=100), PHOTO), ("", ""))
        self.assertNotIn("srcset", photo_html(PHOTO, facts(1000, 1000, size=100), sizes="56px"))

    def test_an_original_wider_than_the_ladder_is_not_put_back(self):
        # 4000 px: the widest copy is 2560, and no page should be offered the 4000 px file.
        ladder = ((320, 1), (2560, 90_000))
        webp, _ = srcsets(facts(4000, 3000, size=50_000, webp=ladder, avif=ladder), PHOTO)
        self.assertEqual(list(listed(webp)), [320])


class SizesTests(unittest.TestCase):
    def test_a_portrait_photo_is_drawn_narrower_than_its_square_box(self):
        self.assertEqual(contained("(max-width:768px) 100px, 200px", facts(600, 1200)),
                         "(max-width:768px) calc(100px * 0.500), calc(200px * 0.500)")
        self.assertEqual(contained("(max-width:768px) calc(35.2vw - 24px), 210px", facts(750, 1000)),
                         "(max-width:768px) calc(calc(35.2vw - 24px) * 0.750), calc(210px * 0.750)")
        self.assertEqual(contained("56px", facts(600, 1200), 0.84), "calc(56px * 0.840)")

    def test_a_landscape_or_square_photo_is_as_wide_as_its_box(self):
        for w, h in ((1600, 1000), (1000, 1000)):
            self.assertEqual(contained("56px", facts(w, h)), "56px")

    def test_the_sizes_are_the_widths_measured_in_the_browser(self):
        """Every box drawn at 390 and 1440 (and at each layout's edges), within 2 px."""
        def at(sizes, vw):
            for part in re.split(r", (?=\(|\d)", sizes):
                limit = re.match(r"\(max-width:(\d+)px\) (.*)", part)
                if limit is None or vw <= int(limit[1]):
                    length = limit[2] if limit else part
                    c = re.fullmatch(r"calc\(([\d.]+)vw - (\d+)px\)", length)
                    return float(c[1]) * vw / 100 - int(c[2]) if c else float(length.removesuffix("px"))
        measured = {"RAIL_SIZES": {340: 96, 390: 113, 768: 246, 769: 123, 1024: 174, 1200: 210, 1440: 210, 1920: 210},
                    "GRID_SIZES": {340: 105, 390: 125, 768: 276, 769: 169, 1024: 237, 1025: 122, 1200: 157, 1440: 157},
                    "PRODUCT_SIZES": {340: 232, 390: 274, 768: 591, 769: 282, 1024: 394, 1200: 472, 1440: 472}}
        for name, boxes in measured.items():
            for vw, width in boxes.items():
                self.assertAlmostEqual(at(getattr(shop_render, name), vw), width, delta=2, msg=(name, vw))


class PageTests(unittest.TestCase):
    CARD = card(P1, "HP ProBook", "30000.00", image={"src": PHOTO, "alt": "HP"})
    PHOTOS = {PHOTO: facts(1000, 1000), LOGO: {**facts(1434, 442), "widths": facts(1434, 442, webp=((320, 5_000),), avif=((320, 4_000), (1434, 9_000)))["widths"]}}
    WITH_LOGO = {**THEME, "header": {**THEME["header"], "brand": "Wirya", "logo": LOGO}}

    def listing(self, **kw):
        return doc(page(node("n_list01", "product_listing")), {"blocks": {"n_list01": listing_data(items=[self.CARD])}}, **kw)

    def product(self, **kw):
        detail = {**self.CARD, "gallery": [{"src": PHOTO}, {"src": PHOTO}], "specs": [], "description": None,
                  "category": None, "related": [self.CARD], "currency": "EGP"}
        return doc(page(node("n_detl01", "product_detail")), {"blocks": {"n_detl01": detail}, "product_page": True},
                   route_kind="p", **kw)

    def test_a_listing_card_offers_its_widths_and_real_size(self):
        html = self.listing(photos=self.PHOTOS)
        (img,) = re.findall(r'<img src="%s"[^>]*>' % re.escape(PHOTO), html)
        self.assertIn('sizes="(max-width:768px) calc(40vw - 31px), ', img)
        self.assertIn('width="1000" height="1000" loading="eager" decoding="async"', img)
        self.assertIn(f'<picture class="mz-picture"><source type="image/avif" srcset="/uploads/t/abc/product_image_width/320.avif 320w, ', html)
        # The source must stay out of the plate's grid, or it is an empty first row above the photo.
        self.assertIn(".mz-picture{display:contents}.mz-picture>source{display:none}", html)

    def test_the_gallery_its_thumbnails_and_the_related_rail_each_have_their_own_sizes(self):
        html = self.product(photos=self.PHOTOS)
        sizes = re.findall(r'<source type="image/avif"[^>]* sizes="([^"]*)"', html)
        self.assertEqual(sizes.count(shop_render.PRODUCT_SIZES), 2)
        self.assertEqual(sizes.count("52px"), 2)
        self.assertEqual(sizes.count(shop_render.RAIL_SIZES), 1)

    def test_a_cart_line(self):
        from app.platform.site import render
        token = render._PAGE_CTX.set({"photos": self.PHOTOS})
        try:
            html = shop_render.cart_line_photo({"image": PHOTO})
        finally:
            render._PAGE_CTX.reset(token)
        self.assertIn('sizes="56px"', html)
        self.assertTrue(html.startswith('<span class="mz-cart-photo"><picture'))

    def test_the_logo_is_offered_as_wide_as_it_is_drawn(self):
        html = self.listing(theme=self.WITH_LOGO, photos=self.PHOTOS)
        (img,) = re.findall(r'<img class="mz-site-logo"[^>]*>', html)
        self.assertIn('sizes="(max-width:768px) 91px, 117px"', img)  # 28 and 36 px high
        self.assertIn('width="1434" height="442"', img)
        self.assertNotIn("lazy", img)

    def test_a_photo_the_pipeline_never_saw_is_drawn_as_before(self):
        for html in (self.listing(theme=self.WITH_LOGO), self.product(theme=self.WITH_LOGO)):
            self.assertNotIn("srcset", html)
            self.assertNotIn("mz-picture", html)
            self.assertIn(f'<img class="mz-site-logo" src="{LOGO}" alt="Wirya">', html)
        self.assertIn(f'<img src="{PHOTO}" alt="HP" width="240" height="240" loading="eager" decoding="async">', self.listing())
        self.assertIn(f'<img src="{PHOTO}" alt="" width="64" height="64" loading="lazy"></a>', self.product())
        self.assertIn(f'<img src="{PHOTO}" alt="HP ProBook" width="600" height="600" loading="eager" decoding="async">', self.product())


if __name__ == "__main__":
    unittest.main()
