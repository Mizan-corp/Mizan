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


# ── Shop site themes (ADR-021 D8, PLAN M1-10) ────────────────────────────────────

SURFACES = ("default", "paper", "soft", "ink", "brand")
# What a theme leaves out: states that read on white, and the pages' neutral card.
_SITE_DEFAULTS = {"card": WHITE, "success": "#12805C", "warning": "#B45309", "danger": "#B42318"}
# The pairs every surface guarantees: (foreground role, background role, ratio). Tests and the gallery
# walk them.
SURFACE_PAIRS = (
    *((role, on, TEXT) for role in ("fg", "heading", "muted", "link", "success", "warning", "danger")
      for on in ("bg", "surface-2")),
    ("primary-fg", "primary", TEXT), ("primary-fg", "primary-hover", TEXT),
    ("ring", "bg", UI), ("accent", "bg", TEXT), ("accent-large", "bg", UI), ("border-strong", "bg", UI), ("border-strong", "surface-2", UI),
)


def _reads(colour: str | None, on: tuple[str, ...], ratio: float = TEXT) -> bool:
    return colour is not None and all(contrast(colour, b) >= ratio for b in on)


def _label(fill: str, ink: str) -> str:
    """The text on a filled button: white where it reads, else the theme's ink, else black."""
    return next((c for c in (WHITE, ink) if contrast(c, fill) >= TEXT), on_text(fill))


# What a theme says of a colour an owner replaced; the rest is worked out again from the new one.
_OF_SEED = {"primary": ("link", "soft", "on_ink_link"), "accent": (),
            "ink": ("ink_card", "on_ink", "on_ink_muted", "on_ink_link"),
            "background": ("soft", "border", "muted", "foreground")}
SEEDS = tuple(_OF_SEED)


def reseeded(colors: dict, seeds: dict) -> dict:
    """A theme's colours with the owner's own (ADR-021 D8): `primary`, `ink`, `background`, `accent`. `site_surfaces`
    keeps every role readable whatever they are."""
    out = dict(colors)
    new = {k: v.upper() for k, v in seeds.items() if k in _OF_SEED and v and v.upper() != str(colors.get(k, "")).upper()}
    for seed in new:
        for role in _OF_SEED[seed]:
            out.pop(role, None)
    out.update(new)
    if "ink" in new:
        out["heading"] = new["ink"]
    if "background" in new:
        light = luminance(new["background"]) > 0.4
        out["card"] = out["paper"] = WHITE if light else mix(new["background"], WHITE, 0.08)
    return out


def site_surfaces(colors: dict) -> dict[str, dict[str, str]]:
    """surface -> {role: colour} for a shop site's theme. A role the theme names is kept where it
    reads on that surface and moved until it does where it does not, so a section on any surface is
    readable whatever the palette (SURFACE_PAIRS)."""
    c = {**_SITE_DEFAULTS, **{k: v.upper() for k, v in colors.items()}}
    primary, ink = c["primary"], c["ink"]

    def surface(bg: str, card: str, fg: str | None, heading: str | None, muted: str | None, link: str,
                border: str | None, fill: str, on_fill: str, accent: str | None = None) -> dict[str, str]:
        on = (bg, card)
        fg = fg if _reads(fg, on) else next((x for x in (on_text(bg), WHITE, BLACK) if _reads(x, on)), None)
        if fg is None:  # a card too far from its surface for one text colour: the card gives way
            fg = on_text(bg)
            card = mix(bg, BLACK if luminance(fg) > 0.5 else WHITE, 0.08)
            on = (bg, card)

        def moved(colour: str) -> str:
            """The colour, moved until it reads here, or the text colour where no shade of it does."""
            out = _toward_contrast(colour, on, TEXT)
            return out if _reads(out, on) else fg

        hover = mix(fill, BLACK if luminance(on_fill) > 0.5 else WHITE, 0.12)
        return {
            "bg": bg, "surface-2": card, "fg": fg, "heading": heading if _reads(heading, on) else fg,
            "muted": muted if _reads(muted, on) else _quietest(fg, bg, (card,), TEXT, 0.6),
            "border": border or mix(bg, fg, 0.16), "border-strong": _quietest(fg, bg, (card,), UI, 0.8),
            "link": moved(link), "ring": _toward_contrast(link, (bg,), UI),
            "accent": moved(accent or link),
            # For words of 24 px and more, which may be this much nearer the brand's own colour.
            "accent-large": _toward_contrast(accent or primary, (bg,), UI),
            "primary": fill, "primary-hover": hover, "primary-fg": on_fill,
            **{k: moved(c[k]) for k in ("success", "warning", "danger")},
        }

    on_primary = _label(primary, ink)
    out = {name: surface(bg, c["card"], c.get("foreground"), c.get("heading"), c.get("muted"), c.get("link", primary),
                         c.get("border"), primary, on_primary, accent=c.get("accent"))
           for name, bg in (("default", c["background"]), ("paper", c.get("paper", c["background"])),
                            ("soft", c.get("soft", mix(c["background"], primary, 0.1))))}
    on_ink = _toward_contrast(primary, (ink,), UI)
    out["ink"] = surface(ink, c.get("ink_card", mix(ink, WHITE, 0.08)), c.get("on_ink", WHITE), WHITE,
                         c.get("on_ink_muted"), c.get("on_ink_link", primary), None, on_ink, _label(on_ink, ink), accent=c.get("accent") or on_ink)
    # On the brand colour itself the button turns round: the text colour filled, the brand on it.
    turned = on_primary
    out["brand"] = surface(primary, mix(primary, BLACK if luminance(on_primary) > 0.5 else WHITE, 0.1), on_primary, None,
                           None, on_primary, None, turned, primary)
    b = out["brand"]
    b["primary-hover"] = mix(turned, primary, 0.1)
    b["primary-fg"] = _toward_contrast(primary, (turned, b["primary-hover"]), TEXT)
    return out


# How much of the surface's colour lies between a photo and the words over it, at the least.
PHOTO_COVER = 0.78


def behind_words(bg: str) -> tuple[str, str, str]:
    """What may lie behind words over a photo: the colour alone, and over a black and a white photo."""
    return bg, mix(BLACK, bg, PHOTO_COVER), mix(WHITE, bg, PHOTO_COVER)


def beside_photo(bg: str) -> bool:
    """Whether a surface is so light that its words go beside a photo and not over it: a light layer looks like a mist."""
    return luminance(bg) > 0.4


def over_photo(roles: dict[str, str]) -> dict[str, str]:
    """The roles of a surface that change where its words lie over a photo, whatever the photo is; none for a light one
    (`beside_photo`). Its colour gives way first, darker until white reads over it."""
    if beside_photo(roles["bg"]):
        return {}
    bg = next(c for c in (mix(roles["bg"], BLACK, step * 0.05) for step in range(21))
              # a tenth of the words' own colour: the tint of a chip
              if all(contrast(WHITE, mix(b, WHITE, 0.1)) >= TEXT for b in behind_words(c)))
    on = behind_words(bg)
    fg = roles["fg"] if _reads(roles["fg"], on) else WHITE
    out = {"bg": bg, "fg": fg, "heading": roles["heading"] if _reads(roles["heading"], on) else fg,
           "muted": roles["muted"] if _reads(roles["muted"], on) else fg,
           **{k: _toward_contrast(roles[k], on, TEXT) for k in ("link", "accent")},
           **{k: _toward_contrast(roles[k], on, UI) for k in ("accent-large", "ring")}}
    if bg != roles["bg"]:  # and the button still stands out on it
        fill = _toward_contrast(roles["primary"], (bg,), UI)
        label = _label(fill, NEAR_BLACK)
        out |= {"primary": fill, "primary-fg": label, "primary-hover": mix(fill, BLACK if label == WHITE else WHITE, 0.12)}
    return {k: v for k, v in out.items() if v != roles[k]}


def surface_contrasts(roles: dict[str, str]) -> list[tuple[str, str, float, float]]:
    """[(foreground role, background role, the ratio it has, the ratio it needs)] of one surface."""
    return [(a, b, round(contrast(roles[a], roles[b]), 2), need) for a, b, need in SURFACE_PAIRS]
