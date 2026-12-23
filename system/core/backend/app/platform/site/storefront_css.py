"""The Studio canvas copy of the storefront stylesheet (ADR-020 D8).

`assets/storefront.css` is written for the public page: plain selectors, `@media` width queries and
a fixed tab bar. The advanced Studio draws pages inside `.preview-frame`, a container whose width is
the device being previewed, so its copy needs every selector scoped to the frame, width queries as
`@container` queries, and the tab bar `sticky` (the frame scrolls; `fixed` would pin it to the
editor window). `canvas_css()` is that transform; `python -m app.platform.site.storefront_css`
writes `system/erp/frontend/src/platform/site/studio/storefront.generated.css`, and
tests/test_storefront_chrome.py fails when the committed file differs from the transform.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent / "assets" / "storefront.css"
REPO = Path(__file__).resolve().parents[6]
TARGET = REPO / "system" / "erp" / "frontend" / "src" / "platform" / "site" / "studio" / "storefront.generated.css"
# The shop's blocks (ADR-020 P2-D7): the canvas inserts their server-rendered markup, styled by this copy.
SHOP_SOURCE = SOURCE.parent / "shop.css"
SHOP_TARGET = TARGET.parent / "shop.generated.css"
HEADER = ("/* GENERATED from system/core/backend/app/platform/site/assets/storefront.css by\n"
          "   `python -m app.platform.site.storefront_css` (ADR-020 D8). Do not edit by hand. */\n")
FRAME = ".preview-frame"


def _scope(selectors: str) -> str:
    return ",".join(f"{FRAME} {sel.strip()}" for sel in selectors.split(","))


def _rules(css: str) -> str:
    """Scope every rule of a flat block (no nested at-rules) to the frame."""
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        selectors, body = m.group(1).strip(), m.group(2).strip()
        body = re.sub(r"position\s*:\s*fixed", "position:sticky", body)
        out.append(f"{_scope(selectors)}{{{body}}}")
    return "".join(out)


def canvas_css(source: str, origin: str = "storefront.css") -> str:
    css = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    css = re.sub(r"\s+", " ", css)
    out = []
    pos = 0
    for m in re.finditer(r"@media\s*([^{]+)\{", css):
        if m.start() < pos:
            continue
        out.append(_rules(css[pos:m.start()]))
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        query = m.group(1).strip()
        inner = _rules(css[m.end():i - 1])
        if re.fullmatch(r"\((max|min)-width\s*:\s*\d+px\)", query):
            out.append(f"@container {query}{{{inner}}}")
        else:
            out.append(f"@media {query}{{{inner}}}")
        pos = i
    out.append(_rules(css[pos:]))
    text = "".join(out)
    text = re.sub(r"\s*([{};,>])\s*", r"\1", text).replace(";}", "}")
    return HEADER.replace("storefront.css by", f"{origin} by") + text + "\n"


def main() -> int:
    TARGET.write_text(canvas_css(SOURCE.read_text(encoding="utf-8")), encoding="utf-8")
    SHOP_TARGET.write_text(canvas_css(SHOP_SOURCE.read_text(encoding="utf-8"), "shop.css"), encoding="utf-8")
    print(f"wrote {TARGET} and {SHOP_TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
