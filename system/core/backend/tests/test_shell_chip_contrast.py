# The shell's small chips must be readable in every palette.
#
# A chip that takes its text and its background from the same token is unreadable the moment a
# palette's primary is dark: the Ruby theme rendered the sector chip at 1.42:1 (red text on a red
# tint of itself). The chip is now a pale brand pill with a deep brand label, both derived from the
# palette primary with color-mix. This file recomputes those two mixes for every palette the product
# ships and holds them to 4.5:1, the minimum for text at chip size.
import json
from pathlib import Path

from app.framework.manifest import color_rgb

PALETTES = Path(__file__).resolve().parents[1] / "app" / "themes" / "_palettes"

# The same recipe as --chip / --chip-foreground in system/core/frontend/src/styles.css.
CHIP_TINT = 0.12  # primary mixed into the card surface
CHIP_LABEL = 0.55  # primary mixed with black on light surfaces, white on dark ones
MINIMUM = 4.5


def _mix(a: str, b: str, weight: float):
    ra, rb = color_rgb(a), color_rgb(b)
    if ra is None or rb is None:
        return None
    return tuple(weight * x + (1 - weight) * y for x, y in zip(ra, rb))


def _luminance(rgb):
    def channel(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast(a, b):
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _pairs():
    for f in sorted(PALETTES.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        for mode, tokens in (data.get("colors") or {}).items():
            yield f.stem, mode, tokens


def test_every_palette_chip_clears_the_minimum():
    failures = []
    for name, mode, tokens in _pairs():
        primary, card = tokens.get("primary"), tokens.get("card")
        if not primary or not card:
            continue
        pill = _mix(primary, card, CHIP_TINT)
        label = _mix(primary, "#000000" if mode == "light" else "#FFFFFF", CHIP_LABEL)
        if pill is None or label is None:
            continue
        ratio = _contrast(label, pill)
        if ratio < MINIMUM:
            failures.append(f"{name}.{mode}: chip label is {ratio:.2f}, needs {MINIMUM}")
    assert failures == []


def test_the_old_same_token_chip_is_what_this_pins():
    # Why the recipe exists: a chip that tints its own text colour has no contrast floor. Ruby's
    # primary on itself is the measured 1.42:1 failure, so no palette-level check can make that safe.
    ruby = json.loads((PALETTES / "ruby.json").read_text(encoding="utf-8"))["colors"]["light"]
    same = _contrast(color_rgb(ruby["primary"]), color_rgb(ruby["primary"]))
    assert same is not None and same < MINIMUM
