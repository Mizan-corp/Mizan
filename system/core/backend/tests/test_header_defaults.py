"""The rich header's default look, and the CTA ink that a specificity clash was eating.

The reference the owner compared against (allwirya.live, measured at a 1440px viewport)
has a header whose call to action is deep brand text on the brand fill, a wider and taller
search field with an unfilled icon button, 40px side padding, a 49px second band, and a
1px hairline at 8% instead of a rule at 12-14%.

The ink was the real defect: `.mz-header-cta` set `color: var(--primary-foreground)` but
`.mz-site-header a { color: inherit }` is one class plus one element, so it won and the CTA
took the dark header's white. On the Wirya palette that is white on #00A8E8, 2.7:1, while
the palette's own `--primary-foreground` (#00171F) is 6.8:1 on the same fill. The palette
was right; the block was overriding it.
"""
import unittest

from app.platform.site import render


class HeaderDefaultTests(unittest.TestCase):
    def test_the_cta_keeps_its_own_ink_against_the_header_link_rule(self):
        # The higher-specificity rule is what stops `.mz-site-header a { color: inherit }`.
        self.assertIn(".mz-site-header a.mz-header-cta{color:var(--primary-foreground,#FAF6F0)}", render._BASE_CSS)
        self.assertIn("color:var(--primary-foreground,#FAF6F0)", render._BASE_CSS)

    def test_the_cta_is_a_pill_with_weight(self):
        cta = next(rule for rule in render._BASE_CSS.split("}") if rule.startswith(".mz-header-cta{"))
        self.assertIn("border-radius:999px", cta)
        self.assertIn("font-weight:600", cta)
        self.assertIn("font-size:14px", cta)

    def test_the_search_field_is_the_reference_size_with_an_unfilled_button(self):
        self.assertIn("max-width:672px", render._BASE_CSS)
        self.assertIn("min-height:52px", render._BASE_CSS)
        button = next(rule for rule in render._BASE_CSS.split("}") if rule.startswith(".mz-header-search button{"))
        self.assertIn("background:none", button)
        self.assertNotIn("var(--primary", button)

    def test_the_bands_keep_the_reference_padding(self):
        self.assertIn("padding:12px 40px", render._BASE_CSS)
        self.assertIn("padding:6px 40px;min-height:49px", render._BASE_CSS)

    def test_the_hairline_stays_a_hint(self):
        self.assertIn("border-bottom:1px solid color-mix(in srgb,currentColor 8%,transparent)", render._BASE_CSS)
        self.assertIn("border-bottom-color:color-mix(in srgb,var(--dark-foreground,#F3EEE4) 8%,transparent)", render._BASE_CSS)


if __name__ == "__main__":
    unittest.main()
