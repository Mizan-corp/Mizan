"""The typefaces a shop's site can use (ADR-021 D8, PLAN M1-11): a short list, self-hosted and cut to
Arabic and Latin (`assets/fonts`, served by fonts.py; every family is under the Open Font License, its
text beside the files).

A theme picks one family for Arabic and one for Latin letters, digits and prices. When they differ, the
Latin one comes first in the stack and the Arabic one draws what it has no letters for. Each file has one
@font-face: a variable family is one file per script for every weight, so a page never downloads the same
bytes twice (SYSTEM-REVIEW R14). Standard library only: the web image runs it on a bare Python.
"""
from __future__ import annotations

from dataclasses import dataclass

URL = "/site/assets/fonts/"
SCRIPTS = {
    "arabic": "U+0600-06FF,U+0750-077F,U+0870-088E,U+0890-0891,U+0898-08E1,U+08E3-08FF,U+200C-200E,U+2010-2011,"
              "U+204F,U+2E41,U+FB50-FDFF,U+FE70-FEFF",
    "latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,"
             "U+2074,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD",
}


@dataclass(frozen=True)
class Typeface:
    family: str
    stem: str  # its files are <stem>-<weight or var>-<script>.woff2
    scripts: tuple[str, ...] = ("arabic", "latin")
    weights: tuple[int, ...] = ()  # one file per weight; none: one variable file, 400 to 800

    def files(self, script: str) -> list[tuple[str, str]]:
        """[(font-weight, file)] of one script."""
        if script not in self.scripts:
            return []
        if not self.weights:
            return [("400 800", f"{self.stem}-var-{script}.woff2")]
        return [(str(w), f"{self.stem}-{w}-{script}.woff2") for w in self.weights]


TYPEFACES = {
    "plex-arabic": Typeface("IBM Plex Sans Arabic", "IBMPlexSansArabic", weights=(400, 500, 600, 700)),
    "cairo": Typeface("Cairo", "Cairo"),
    "alexandria": Typeface("Alexandria", "Alexandria"),
    "exo-2": Typeface("Exo 2", "Exo2", scripts=("latin",)),
}


def _faces(arabic: str, latin: str) -> list[tuple[Typeface, str]]:
    """(typeface, script) for what a page in these two families may download."""
    return [(TYPEFACES[latin], "latin"), (TYPEFACES[arabic], "arabic")]


def stack(arabic: str, latin: str) -> str:
    """The font-family value: Latin first where it is a family of its own."""
    names = dict.fromkeys(TYPEFACES[t].family for t in (latin, arabic))
    return ",".join([*(f"'{n}'" for n in names), "system-ui", "sans-serif"])


def for_script(script: str) -> tuple[str, ...]:
    """The faces with letters for `arabic` or `latin`, the ones an owner can pick there."""
    return tuple(name for name, face in TYPEFACES.items() if script in face.scripts)


def css(arabic: str, latin: str) -> str:
    """The @font-face rules of the two families, one per file."""
    return "".join(
        f"@font-face{{font-family:'{face.family}';font-style:normal;font-weight:{weight};font-display:swap;"
        f"src:url({URL}{file}) format('woff2');unicode-range:{SCRIPTS[script]}}}"
        for face, script in _faces(arabic, latin) for weight, file in face.files(script))


def first_view(arabic: str, latin: str, lang: str, heading_weight: int) -> list[str]:
    """The files the top of a page in `lang` needs, to preload: its own script's, for the text and the
    headings. One file where the family is variable, two where each weight is its own."""
    script = "arabic" if lang in ("ar", "fa", "ur") else "latin"
    face = TYPEFACES[arabic if script == "arabic" else latin]
    wanted = {"400 800", "400", str(max((w for w in face.weights if w <= heading_weight), default=400))}
    return [URL + file for weight, file in face.files(script) if weight in wanted]
