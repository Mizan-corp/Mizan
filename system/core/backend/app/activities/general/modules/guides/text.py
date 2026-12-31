"""A guide's text cut into the blocks the website draws: its headings, and what is written between them."""
import re
from html import escape

from app.framework import rich_text

MAX_HEADING = 200     # the limits of a saved page's own `heading` and `text` blocks (framework/manifest.py)
MAX_BLOCK = 20_000
MAX_HEADINGS = 60

_TAG = re.compile(r'<(/?)([a-z][a-z0-9]*)(?:\s+[a-z-]+="[^"]*")*\s*/?>')
_LEVELS = {"h3": 2, "h4": 3}  # under the guide's title, which is the page's own


class BlockTooLong(ValueError):
    """One paragraph or list is longer than a page's block can hold."""


def _whole(markup: str) -> list[tuple[str, str]]:
    """The outermost elements in order, as (tag, markup), with the text between them under "". `markup` is what
    rich_text.clean stored: every element is closed."""
    out, depth, start = [], 0, 0
    for m in _TAG.finditer(markup):
        if m.group(2) == "br":
            continue
        if not m.group(1):
            if depth == 0:
                if m.start() > start:
                    out.append(("", markup[start:m.start()]))
                start = m.start()
            depth += 1
        else:
            depth -= 1
            if depth == 0:
                out.append((m.group(2), markup[start:m.end()]))
                start = m.end()
    if start < len(markup):
        out.append(("", markup[start:]))
    return out


def blocks(body: str) -> list[tuple[int, str]]:
    """In order: (2 or 3, a heading's words) or (0, the markup between two headings)."""
    out: list[tuple[int, str]] = []
    headings = 0
    for tag, markup in _whole(rich_text.to_html(body)):
        words = " ".join(rich_text.to_text(markup).split())
        if not words:
            continue
        if tag in _LEVELS:
            if len(words) <= MAX_HEADING and headings < MAX_HEADINGS:
                headings += 1
                out.append((_LEVELS[tag], words))
                continue
            markup = f"<p><strong>{escape(words, quote=False)}</strong></p>"
        if len(markup) > MAX_BLOCK:
            raise BlockTooLong
        if out and out[-1][0] == 0 and len(out[-1][1]) + len(markup) <= MAX_BLOCK:
            out[-1] = (0, out[-1][1] + markup)
        else:
            out.append((0, markup))
    return out


def nodes(body: str, language: str) -> tuple[dict, ...]:
    """The blocks as nodes of a page (framework/public_pages.py)."""
    return tuple(
        {"id": f"n_guide{i:04d}", "type": "heading", "settings": {"desktop": {"level": level}}, "content": {language: {"text": value}}} if level
        else {"id": f"n_guide{i:04d}", "type": "text", "settings": {}, "content": {language: {"html": value}}}
        for i, (level, value) in enumerate(blocks(body)))


def opening(body: str, length: int) -> str:
    """How the text begins, headings aside: at most `length` characters, cut between two words."""
    words = " ".join(" ".join(rich_text.to_text(value) for level, value in blocks(body) if not level).split())
    return words if len(words) <= length else words[:length - 1].rsplit(" ", 1)[0].rstrip(" .,،؛:") + "…"
