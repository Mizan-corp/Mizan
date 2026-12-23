"""Storefront theme tokens derived from the owner's colours (ADR-020 D2).

The owner chooses eight colours (`colors.light`, `service.COLOR_TOKENS`). The storefront chrome needs
more: a link colour that reads on white, text on the brand colour, muted text, hairlines, a soft
brand tint, an accent that reads on the dark bands. Each one is derived here with a contrast rule,
so no palette, however chosen, produces unreadable text. The owner's colours are never refused:
the derived tokens move until they pass.

Pure functions only. `derive()` is mirrored in the Studio canvas (`studio/storefrontTokens.ts`);
`tests/fixtures/storefront_chrome/tokens.json` holds the expected output for a grid of palettes,
and both test suites check against it.
"""
from __future__ import annotations

import re

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

# The renderer's own fallbacks (render._BASE_CSS) for a colour the site did not set.
DEFAULTS = {
    "background": "#FAF6F0", "foreground": "#262321", "card": "#FFFFFF", "primary": "#651E2C",
    "primary-foreground": "#FAF6F0", "dark": "#20303C", "dark-foreground": "#F3EEE4",
}
WHITE = "#FFFFFF"
NEAR_BLACK = "#111111"
BLACK = "#000000"

# Required ratios (WCAG 2.2: 4.5:1 text, 3:1 large text and UI component edges).
TEXT = 4.5
UI = 3.0
QUIET_ON_DARK = 4.5


def rgb(hex_value: str) -> tuple[int, int, int]:
    return int(hex_value[1:3], 16), int(hex_value[3:5], 16), int(hex_value[5:7], 16)


def to_hex(values) -> str:
    return "#" + "".join(f"{max(0, min(255, round(v))):02X}" for v in values)


def luminance(hex_value: str) -> float:
    def channel(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in rgb(hex_value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a: str, b: str, weight_b: float) -> str:
    """`a` moved toward `b` by `weight_b` (0..1), in sRGB like CSS color-mix(in srgb, …)."""
    ra, rb = rgb(a), rgb(b)
    return to_hex(x + (y - x) * weight_b for x, y in zip(ra, rb))


def on_colour(background: str) -> str:
    """White or near-black, whichever reads better on the colour (the kit's rule)."""
    return WHITE if contrast(WHITE, background) >= contrast(NEAR_BLACK, background) else NEAR_BLACK


def on_text(background: str) -> str:
    """`on_colour`, falling back to pure black or white for the mid tones where near-black and
    white both stay under 4.5:1; one of the two always reaches it (≥ 4.58:1)."""
    choice = on_colour(background)
    if contrast(choice, background) >= TEXT:
        return choice
    return WHITE if contrast(WHITE, background) >= contrast(BLACK, background) else BLACK


def _toward_contrast(colour: str, against: tuple[str, ...], ratio: float) -> str:
    """`colour` moved in 5% steps toward black or white (whichever gains contrast against the
    first surface) until it reaches `ratio` on every surface in `against`."""
    target = BLACK if luminance(against[0]) > 0.18 else WHITE
    for step in range(21):
        candidate = mix(colour, target, step * 0.05)
        if all(contrast(candidate, s) >= ratio for s in against):
            return candidate
    return target


def _quietest(strong: str, surface: str, others: tuple[str, ...], ratio: float, start: float) -> str:
    """The colour nearest `surface` on the line from `strong` that still keeps `ratio` against
    `surface` and `others`; `start` is the most it may move toward the surface."""
    weight = start
    while weight > 0:
        candidate = mix(strong, surface, weight)
        if all(contrast(candidate, s) >= ratio for s in (surface, *others)):
            return candidate
        weight = round(weight - 0.02, 2)
    return strong


def palette(colors: dict | None) -> dict:
    """The eight owner colours with the renderer's fallbacks filled in, upper-case hex."""
    out = dict(DEFAULTS)
    if isinstance(colors, dict):
        for key, value in colors.items():
            if key in DEFAULTS and isinstance(value, str) and HEX.fullmatch(value):
                out[key] = value.upper()
    return out


def derive(colors: dict | None, radius: int | None = None) -> dict:
    """{css custom property name: value} for the storefront chrome. Every text pair meets 4.5:1
    , every edge that marks a control meets 3:1."""
    p = palette(colors)
    primary, card, background = p["primary"], p["card"], p["background"]
    dark, dark_fg, fg = p["dark"], p["dark-foreground"], p["foreground"]
    on_primary = on_text(primary)
    # Hover moves away from the text colour, so the label only gains contrast.
    hover = mix(primary, BLACK if luminance(on_primary) > 0.5 else WHITE, 0.12)
    tokens = {
        "--sf-primary": primary,
        "--sf-on-primary": on_primary,
        "--sf-primary-hover": hover,
        "--sf-link": _toward_contrast(primary, (card, background), TEXT),
        "--sf-primary-soft": mix(card, primary, 0.12),
        "--sf-primary-on-dark": _toward_contrast(primary, (dark,), TEXT),
        "--sf-dark": dark,
        "--sf-on-dark": dark_fg if contrast(dark_fg, dark) >= TEXT else on_text(dark),
        "--sf-dark-raised": mix(dark, WHITE if luminance(dark) < 0.18 else BLACK, 0.07),
        "--sf-background": background,
        "--sf-card": card,
        "--sf-foreground": fg if contrast(fg, card) >= TEXT and contrast(fg, background) >= TEXT else on_text(card),
    }
    tokens["--sf-on-dark-muted"] = _quietest(tokens["--sf-on-dark"], dark, (), QUIET_ON_DARK, 0.4)
    tokens["--sf-muted"] = _quietest(tokens["--sf-foreground"], card, (background,), TEXT, 0.6)
    tokens["--sf-line"] = mix(card, tokens["--sf-foreground"], 0.14)
    tokens["--sf-line-strong"] = _quietest(tokens["--sf-foreground"], card, (), UI, 0.8)
    r = radius if isinstance(radius, int) and not isinstance(radius, bool) and 0 <= radius <= 64 else 12
    tokens["--sf-radius"] = f"{r}px"
    tokens["--sf-radius-s"] = f"{round(r * 0.7)}px"
    return tokens


# The pairs the guarantee covers: (foreground token, background token, ratio). Tests walk them.
CHECKED_PAIRS = (
    ("--sf-on-primary", "--sf-primary", TEXT),
    ("--sf-on-primary", "--sf-primary-hover", TEXT),
    ("--sf-link", "--sf-card", TEXT),
    ("--sf-link", "--sf-background", TEXT),
    ("--sf-primary-on-dark", "--sf-dark", TEXT),
    ("--sf-on-dark", "--sf-dark", TEXT),
    ("--sf-on-dark-muted", "--sf-dark", QUIET_ON_DARK),
    ("--sf-foreground", "--sf-card", TEXT),
    ("--sf-foreground", "--sf-background", TEXT),
    ("--sf-muted", "--sf-card", TEXT),
    ("--sf-muted", "--sf-background", TEXT),
    ("--sf-line-strong", "--sf-card", UI),
)


def style_rule(colors: dict | None, radius: int | None = None) -> str:
    """The `:root{…}` rule with every derived token."""
    return ":root{" + ";".join(f"{k}:{v}" for k, v in derive(colors, radius).items()) + "}"
