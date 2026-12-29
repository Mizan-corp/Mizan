"""The themes a shop's site can wear (ADR-021 D8, PLAN M1-10): token packages, never markup.

A theme is `app/themes/site/<id>/theme.json` (`"kind": "site_theme"`, checked by
`framework.manifest.theme_problems`). It sets colours, type, space, shape, depth and motion; a section's
variant, content and order never depend on it. Its stylesheet is one file, `/_m/<hash>/theme-<id>.css`
(runtime_files.py), linked after the base:

- `:root` carries every token the base and the section types read (`--mz-*`), with the colours of the
  `default` surface;
- each other surface (`paper`, `soft`, `ink`, `brand`) maps the same colour roles again, so a section put
  on it, its cards and its buttons all read there (`tokens.site_surfaces`).

An owner's own colours, families and motion go on top (`customised`, PLAN M1-12). That stylesheet is the
site's alone, so the page carries it instead of linking the file.
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

from app.framework.manifest import theme_problems

from . import typefaces
from .tokens import HEX, PHOTO_COVER, SEEDS, beside_photo, over_photo, reseeded, site_surfaces

THEMES_DIR = Path(__file__).resolve().parents[2] / "themes" / "site"
FIRST = "classic"  # what a new site wears, and any site whose theme is gone
log = logging.getLogger(__name__)

_SHADOWS = {
    "none": ("none", "none"),
    "soft": ("0 1px 2px rgb(17 24 39 / .06),0 4px 16px rgb(17 24 39 / .05)", "0 12px 32px -16px rgb(17 24 39 / .28)"),
    "deep": ("0 1px 1px rgb(0 23 31 / .06),0 10px 30px -12px rgb(0 23 31 / .28)", "0 20px 40px -20px rgb(0 0 0 / .6)"),
}
# From one page to the next (sections/_nav.css): `app` moves as an app on a phone does and rises in on a computer.
_PAGES = {"none": "none", "calm": "fade", "lively": "app"}
# fast, base and sheet (what opens over the page), as measured on allwirya.live (ADR-021 D9).
_DURATIONS = {"none": ("0ms", "0ms", "0ms"), "calm": ("180ms", "250ms", "360ms"), "lively": ("180ms", "250ms", "360ms")}
# The faint pattern on dark bands (the hero, page headers): a chip's outline, tilted and staggered.
_CHIP = ("M-15-9a6 6 0 0 1 6-6H9a6 6 0 0 1 6 6V9a6 6 0 0 1-6 6H-9a6 6 0 0 1-6-6zM-5-5H5V5H-5zM-7-15v-6M7-15v-6M-7 15v6M7 15v6"
         "M-15-7h-6M-15 7h-6M15-7h6M15 7h6")
_TEXTURES = {"none": "none", "chips": (
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='168' height='120' fill='none' stroke='%23fff' "
    "stroke-width='3.5' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath transform='translate(40 32) rotate(-24)' "
    f"d='{_CHIP}'/%3E%3Cpath transform='translate(124 92) rotate(-24)' d='{_CHIP}'/%3E%3C/svg%3E\")")}
_TRACKING = {"normal": "0", "tight": "-.02em"}
_NOT_LENGTHS = ("heading_weight", "arabic", "latin", "tracking")
_LENGTHS = {"type": "text", "space": "gap", "shape": "radius"}
_NAMES = {("space", "gutter"): "gutter", ("space", "wrap"): "wrap", ("space", "section"): "section-pad"}


@lru_cache(maxsize=1)
def themes() -> dict[str, dict]:
    """id -> theme, in the order an owner sees them. One that fails its checks is left out."""
    found = []
    for path in sorted(THEMES_DIR.glob("*/theme.json")):
        try:
            theme = json.loads(path.read_text(encoding="utf-8"))
            problems = theme_problems(theme) or ([] if theme["id"] == path.parent.name else ["id isn't the folder's name"])
        except ValueError as err:
            problems = [f"not JSON: {err}"]
        if problems:
            log.error("site theme %s left out: %s", path.parent.name, "; ".join(problems))
        else:
            found.append(theme)
    return {t["id"]: t for t in sorted(found, key=lambda t: (t.get("order", 100), t["id"]))}


def known(theme_id) -> str:
    """The theme a site is drawn in: its own, or the first one when that is not there any more."""
    return theme_id if isinstance(theme_id, str) and theme_id in themes() else FIRST


def faces(theme: dict) -> str:
    """The theme's @font-face rules, inline on the page so its text starts loading with it."""
    kind = theme["type"]
    return typefaces.css(kind["arabic"], kind["latin"])


def customised(theme_id: str, overrides: dict | None, workspace: dict | None = None, still: bool = False) -> dict:
    """The theme with the owner's own choices on top (ADR-021 D8): four colours, two families, motion.
    `workspace`: its colours, for a site that follows them; one the owner picked for the site wins.
    `still`: «قلّل الحركة لكل الزوار». A theme updated later changes under them. An owner who chose
    nothing gets the theme itself, the same object."""
    theme, own = themes()[theme_id], overrides if isinstance(overrides, dict) else {}
    picked = {**((workspace or {}) if own.get("workspace_colors") is True else {}),
              **{k: v for k, v in own.items() if v is not None}}
    seeds = {k: picked[k] for k in SEEDS if isinstance(picked.get(k), str) and HEX.fullmatch(picked[k])}
    families = {k: own[k] for k in ("arabic", "latin") if own.get(k) in typefaces.for_script(k)}
    motion = {"personality": "none", "smooth_scroll": False} if still else {
        **({"personality": own["motion"]} if own.get("motion") in _DURATIONS else {}),
        **({"smooth_scroll": own["smooth_scroll"]} if isinstance(own.get("smooth_scroll"), bool) else {})}
    out = {**theme, "colors": reseeded(theme["colors"], seeds), "type": {**theme["type"], **families},
           "motion": {**theme["motion"], **motion}}
    return theme if out == theme else out


def motion_of(personality: str, slot: str, presets: tuple[str, ...]) -> str:
    """What a theme plays in a slot of a section left on «زي الثيم» (ADR-021 D9). `lively`: the variant's first preset.
    `calm`: a fade where the variant has one, small hovers, nothing tied to the scroll or the pointer. `none`: nothing."""
    if personality == "none" or (personality == "calm" and slot in ("scroll", "pointer", "signature")):
        return "none"
    if personality == "calm" and slot == "entrance" and "fade" in presets:
        return "fade"
    return presets[0]


def preloads(theme: dict, lang: str) -> list[str]:
    """The font files the top of a page in `lang` needs."""
    kind = theme["type"]
    return typefaces.first_view(kind["arabic"], kind["latin"], lang, kind["heading_weight"])


def light_surfaces(theme: dict) -> frozenset[str]:
    """The surfaces that put a photo beside the words, not behind them."""
    return frozenset(name for name, roles in site_surfaces(theme["colors"]).items() if beside_photo(roles["bg"]))


def _roles(roles: dict[str, str]) -> str:
    return ";".join(f"--mz-{name}:{value}" for name, value in roles.items())


def stylesheet(theme: dict) -> str:
    """The theme's CSS: its tokens on :root, the colour roles again for each other surface, and what changes in
    each where the words lie over a photo."""
    surfaces = site_surfaces(theme["colors"])
    ink, brand = surfaces["ink"], surfaces["brand"]
    tokens = {
        "ink": ink["bg"], "on-ink": ink["heading"], "on-ink-muted": ink["muted"], "brand": brand["bg"],
        "on-brand": brand["fg"], "soft": surfaces["soft"]["bg"], "paper": surfaces["paper"]["bg"],
        **{_NAMES.get((group, key), f"{prefix}-{key}"): value for group, prefix in _LENGTHS.items()
           for key, value in theme[group].items() if key not in _NOT_LENGTHS},
        "font": typefaces.stack(theme["type"]["arabic"], theme["type"]["latin"]),
        "heading-weight": str(theme["type"]["heading_weight"]), "tracking": _TRACKING[theme["type"]["tracking"]],
        "shadow-paper": _SHADOWS[theme["depth"]["shadow"]][0], "shadow-raised": _SHADOWS[theme["depth"]["shadow"]][1],
        "texture": _TEXTURES[theme["depth"]["texture"]], "photo-cover": f"{PHOTO_COVER:.0%}",
        **dict(zip(("dur-fast", "dur-base", "dur-sheet"), _DURATIONS[theme["motion"]["personality"]])),
        "motion": "0" if theme["motion"]["personality"] == "none" else "1", "page": _PAGES[theme["motion"]["personality"]],
        "ease": "cubic-bezier(.16,1,.3,1)",
    }
    rules = [":root{" + _roles({**surfaces["default"], **tokens}) + "}"]
    rules += [f".mz-surface-{name}{{{_roles(surfaces[name])};background:var(--mz-bg);color:var(--mz-fg)}}"
              for name in surfaces if name != "default"]
    rules += [f".mz-surface-{name}>.mz-over-photo{{{_roles(over_photo(roles))}}}" for name, roles in surfaces.items() if over_photo(roles)]
    if theme["motion"]["personality"] != "none":  # between two pages the browser loads whole, as when the language changes
        rules.append("@media (prefers-reduced-motion:no-preference){@view-transition{navigation:auto}}")
    return "\n".join(rules) + "\n"
