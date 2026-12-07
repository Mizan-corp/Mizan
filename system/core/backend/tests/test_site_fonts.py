"""Offline tests for the self-hosted website fonts: the theme emits @font-face rules only for
families that ship files, the body and heading stacks stay allow-listed, settings validation
accepts the new ids and nothing else, and the public route serves only the recorded files.
"""

import asyncio
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException

from app.platform.site import fonts, render, service


class FontFaceRules(unittest.TestCase):
    def test_plex_arabic_declares_arabic_and_latin_faces_and_a_body_stack(self):
        css = render._theme_style({"typography": {"family": "plex-arabic"}})
        self.assertIn("/site/assets/fonts/IBMPlexSansArabic-400-arabic.woff2", css)
        self.assertIn("/site/assets/fonts/IBMPlexSansArabic-700-latin.woff2", css)
        self.assertIn("unicode-range:U+0600-06FF", css)
        self.assertIn("font-display:swap", css)
        self.assertIn("body{font-family:'IBM Plex Sans Arabic'", css)
        self.assertNotIn("h1,h2,h3,h4{", css)
        self.assertEqual(css.count("@font-face"), 8)  # 4 weights x arabic + latin

    def test_display_family_adds_the_heading_rule_and_its_own_faces(self):
        css = render._theme_style({"typography": {"family": "plex-arabic", "display": "cairo"}})
        self.assertIn("h1,h2,h3,h4{font-family:'Cairo'", css)
        self.assertIn("/site/assets/fonts/Cairo-700-arabic.woff2", css)
        self.assertEqual(css.count("@font-face"), 14)  # 8 plex + 6 cairo

    def test_the_same_family_for_text_and_headings_declares_faces_once(self):
        css = render._theme_style({"typography": {"family": "plex-arabic", "display": "plex-arabic"}})
        self.assertEqual(css.count("@font-face"), 8)
        self.assertIn("h1,h2,h3,h4{font-family:'IBM Plex Sans Arabic'", css)

    def test_system_families_emit_no_faces_and_unknown_values_emit_nothing(self):
        self.assertNotIn("@font-face", render._theme_style({"typography": {"family": "serif"}}))
        self.assertEqual(render._theme_style({"typography": {"family": "comic"}}), "")
        self.assertEqual(
            render._theme_style({"typography": {"family": "plex-arabic", "display": "comic"}}).count("@font-face"), 8)

    def test_every_declared_file_ships_with_the_kernel(self):
        for family in ("plex-arabic", "cairo"):
            css_name, stem, weights = render._FONT_FACE_FILES[family]
            for weight in weights:
                for subset in render._FONT_SUBSETS:
                    name = f"{stem}-{weight}-{subset}.woff2"
                    self.assertIn(name, fonts.FONT_FILES, name)
        for family in ("exo",):
            css_name, stem, weights, subsets = render._FONT_VARIABLE_FACES[family]
            for subset in subsets:
                name = f"{stem}-{subset}.woff2"
                self.assertIn(name, fonts.FONT_FILES, name)

    def test_a_latin_only_family_ships_the_arabic_fallback_faces(self):
        # Exo has no Arabic glyphs: the stack falls through to IBM Plex Sans Arabic, so the
        # page has to carry those faces too or Arabic lands on whatever the visitor has.
        css = render._theme_style({"typography": {"family": "exo"}})
        self.assertIn("body{font-family:'Exo','IBM Plex Sans Arabic'", css)
        self.assertIn("/site/assets/fonts/Exo-var-latin.woff2", css)
        self.assertIn("/site/assets/fonts/IBMPlexSansArabic-400-arabic.woff2", css)
        self.assertEqual(css.count("@font-face"), 10)  # 2 exo subsets + 8 plex


class SettingsValidation(unittest.TestCase):
    def test_accepts_the_self_hosted_text_and_heading_families(self):
        out = service.check_settings({"typography": {"family": "plex-arabic", "display": "cairo"}})
        self.assertEqual(out["typography"], {"family": "plex-arabic", "display": "cairo"})
        self.assertEqual(service.check_settings({"typography": {"family": "plex-arabic"}}),
                         {"typography": {"family": "plex-arabic"}})

    def test_refuses_unknown_families_and_unknown_typography_keys(self):
        for value in ({"family": "comic"}, {"family": "sans-serif", "display": "comic"}, {"display": "cairo"}):
            with self.assertRaises(HTTPException) as ctx:
                service.check_settings({"typography": value})
            self.assertEqual(ctx.exception.status_code, 422)


class FontRoute(unittest.TestCase):
    def test_only_recorded_files_are_listed(self):
        self.assertTrue(fonts.FONT_FILES)
        self.assertIn("IBMPlexSansArabic-400-arabic.woff2", fonts.FONT_FILES)

    def test_unknown_and_traversal_names_are_not_found(self):
        for name in ("nope.woff2", "../service.py", "../../app/main.py",
                     "IBMPlexSansArabic-400-arabic.woff2.txt", "..%2Fapp.py"):
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(fonts.font_file(name))
            self.assertEqual(ctx.exception.status_code, 404)

    def test_a_recorded_file_is_served_as_woff2_with_a_long_cache(self):
        response = asyncio.run(fonts.font_file("Cairo-700-arabic.woff2"))
        self.assertEqual(response.media_type, "font/woff2")
        self.assertEqual(response.headers["cache-control"], "public, max-age=31536000, immutable")
        self.assertTrue(Path(response.path).is_file())


if __name__ == "__main__":
    unittest.main()
