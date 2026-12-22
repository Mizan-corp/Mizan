# Picking a theme sets its palette with it.
#
# Theme and palette are two controls, and a workspace on Ruby kept the red recolor after
# switching the theme to Mizan: the shell stayed red under a teal theme. A recolor belongs to
# the theme it was chosen for, so a theme change drops it unless the caller names one.
from app.platform.themes.service import palette_after


def test_a_new_theme_drops_the_previous_recolor():
    before = {"name": "ruby", "hue": 0, "palette": "ruby", "fonts": {"body": "Tajawal"}}
    after = palette_after(before, "mizan", None, None)
    assert after["name"] == "mizan"
    assert "palette" not in after
    assert after["fonts"] == {"body": "Tajawal"}  # fonts are a separate choice and survive


def test_an_explicit_recolor_is_kept():
    before = {"name": "ruby", "hue": 0, "palette": "ruby"}
    after = palette_after(before, "cobalt", "ocean", None)
    assert after["name"] == "cobalt" and after["palette"] == "ocean"


def test_an_empty_palette_means_the_themes_own():
    before = {"name": "cobalt", "hue": 250, "palette": "ocean"}
    after = palette_after(before, "cobalt", "", None)
    assert "palette" not in after


def test_reselecting_the_same_theme_keeps_its_recolor():
    # Save with no palette named, same theme: the workspace's own recolor is not a mistake.
    before = {"name": "cobalt", "hue": 250, "palette": "ocean"}
    after = palette_after(before, "cobalt", None, None)
    assert after["palette"] == "ocean"
