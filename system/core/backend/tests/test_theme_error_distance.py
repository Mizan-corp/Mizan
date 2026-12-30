# What a shop sees as "its colour" must not be what it sees as "an error". Ruby's brand and error colours
# were one value, #f03e3e: every button, active menu row and link of the shop was painted as an error.
import json
import math
from pathlib import Path

from app.framework.manifest import color_rgb

PALETTES = Path(__file__).resolve().parents[1] / "app" / "themes" / "_palettes"
# The error colour of a palette that names none (system/core/frontend/src/tokens.css).
DEFAULT_ERROR = {"light": "#C14E50", "dark": "#FF7452"}
# Oklab distance. Mizan's own dark look, the closest approved pair, is 0.103.
MINIMUM = 0.10


def _oklab(value: str) -> tuple[float, float, float]:
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in color_rgb(value))
    lc = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    mc = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    sc = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * lc + 0.7936177850 * mc - 0.0040720468 * sc,
            1.9779984951 * lc - 2.4285922050 * mc + 0.4505937099 * sc,
            0.0259040371 * lc + 0.7827717662 * mc - 0.8086757660 * sc)


def test_no_brand_colour_looks_like_an_error():
    close = []
    for f in sorted(PALETTES.glob("*.json")):
        for mode, tokens in json.loads(f.read_text(encoding="utf-8"))["colors"].items():
            error = tokens.get("destructive") or DEFAULT_ERROR[mode]
            distance = math.dist(_oklab(tokens["primary"]), _oklab(error))
            if distance < MINIMUM:
                close.append(f"{f.stem}.{mode}: {tokens['primary']} is {distance:.3f} from the error colour {error}")
    assert close == []


def test_the_generator_keeps_what_was_moved():
    """Rebuilding the themes from Open Color must not bring the old values back."""
    source = (PALETTES.parents[2] / "scripts" / "build_oc_themes.py").read_text(encoding="utf-8")
    scope: dict = {}
    exec(source[source.index("OVERRIDES = {"):source.index("GRAY = OC")], scope)
    for name, modes in scope["OVERRIDES"].items():
        colors = json.loads((PALETTES / f"{name}.json").read_text(encoding="utf-8"))["colors"]
        for mode, own in modes.items():
            assert {k: colors[mode][k] for k in own} == own, name
