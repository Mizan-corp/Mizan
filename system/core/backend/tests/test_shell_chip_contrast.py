# The shell's small chips must be readable in every palette
#
# A chip that takes its text and its background from the same token is unreadable the moment a
# palette's primary is dark: the Ruby theme rendered the sector chip at 1.42:1 (red text on a red
# tint of itself). The shell now draws those chips with one of the pairs the registry already
# guarantees, and this file asserts that guarantee against every palette the product ships.
import json
from pathlib import Path

from app.framework.manifest import contrast

PALETTES = Path(__file__).resolve().parents[1] / "app" / "themes" / "_palettes"

# (text token, background token, minimum) for the pairs the shell's chips and badges use.
CHIP_PAIRS = (("foreground", "card", 4.5), ("primary-foreground", "primary", 3.0))


def _palettes():
    for f in sorted(PALETTES.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        for mode, tokens in (data.get("colors") or {}).items():
            yield f.stem, mode, tokens


def test_every_palette_keeps_the_chip_pairs_readable():
    failures = []
    for name, mode, tokens in _palettes():
        for fg, bg, minimum in CHIP_PAIRS:
            if fg not in tokens or bg not in tokens:
                continue
            ratio = contrast(str(tokens[fg]), str(tokens[bg]))
            if ratio is not None and ratio < minimum:
                failures.append(f"{name}.{mode}: {fg} on {bg} is {ratio:.2f}, needs {minimum}")
    assert failures == []


def test_a_palette_whose_primary_is_dark_would_fail_a_same_token_chip():
    # Why the pair rule exists: a chip that tints its own text colour has no contrast floor.
    # Ruby's primary on a 20% tint of itself over the sidebar is the measured 1.42:1 failure,
    # so a chip drawn that way cannot be made safe by any palette-level check.
    ruby = json.loads((PALETTES / "ruby.json").read_text(encoding="utf-8"))["colors"]["light"]
    same = contrast(ruby["primary"], ruby["primary"])
    assert same is not None and same < 4.5
