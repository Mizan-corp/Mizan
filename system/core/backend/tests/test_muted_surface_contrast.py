"""Text on the quiet surface (`bg-muted`: table heads, notes, key hints) is readable in every palette,
light and dark: the quiet text and the normal text, 4.5:1 (WCAG AA)."""
import json
from pathlib import Path

import pytest

from app.framework.manifest import contrast

PALETTES = Path(__file__).resolve().parents[1] / "app" / "themes" / "_palettes"
CASES = [(f.stem, mode, colors) for f in sorted(PALETTES.glob("*.json"))
         for mode, colors in json.loads(f.read_text(encoding="utf-8"))["colors"].items()]


@pytest.mark.parametrize("name,mode,colors", CASES, ids=[f"{n}-{m}" for n, m, _ in CASES])
def test_text_on_muted(name, mode, colors):
    for ink in ("foreground", "muted-foreground"):
        assert contrast(colors[ink], colors["muted"]) >= 4.5, ink
