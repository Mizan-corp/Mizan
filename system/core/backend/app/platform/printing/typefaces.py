"""The typefaces of a printed document, written into the page itself: it reads the same on any computer,
without a connection, and in the PDFs the server draws. The Arabic faces are the sites' own files; Manrope
draws the Latin letters and the digits, so it comes first in the stack."""
from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARABIC = HERE.parent / "site" / "assets" / "fonts"
STACK = "Manrope,'IBM Plex Sans Arabic',sans-serif"


@lru_cache
def faces(weights: tuple[int, ...] = (400, 600, 700)) -> str:
    """The @font-face rules of these weights."""
    files = [("Manrope", w, HERE / "fonts" / f"Manrope-{w}.woff2") for w in weights]
    files += [("IBM Plex Sans Arabic", w, ARABIC / f"IBMPlexSansArabic-{w}-arabic.woff2") for w in weights]
    return "".join(f"@font-face{{font-family:'{family}';font-weight:{weight};src:url(data:font/woff2;base64,"
                   f"{base64.b64encode(path.read_bytes()).decode()}) format('woff2')}}" for family, weight, path in files)
