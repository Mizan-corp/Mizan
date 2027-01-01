"""Rich text on records (E1-06, ERP-GAPS G5): a product's description, in Arabic and in English.

A stored value is either plain text (every description written before E1-06, the Excel import,
the API) or HTML from the ERP's editor. `clean()` runs on save: markup is cut down to the tags
below, and plain text is kept as typed. `to_html()` draws either on a page, `to_text()` is what a
visitor reads (meta description, JSON-LD, the length limit).
"""
import html
import re

import nh3

# The editor's marks and blocks; the same set as a schema-2 `rich_text` field with `long`
# (platform/site/sections/kinds.py). No styles, classes, images or frames.
TAGS = frozenset({"p", "br", "strong", "b", "em", "i", "a", "ul", "ol", "li", "h3", "h4", "blockquote"})
MAX_TEXT = 5000          # what a visitor reads
MAX_MARKUP = 20000       # the stored value, markup included

_MARKUP = re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>]*)?/?>")
_TAG = re.compile(r"<[^>]*>")
# Chrome's contentEditable writes a line as <div>: it becomes a paragraph, not glued to the next.
_DIV_OPEN = re.compile(r"<div(?:\s[^>]*)?>", re.I)
_DIV_CLOSE = re.compile(r"</div\s*>", re.I)
_LINE_END = re.compile(r"<br\s*/?>|</(?:p|li|h3|h4|blockquote|ul|ol)>", re.I)
_BLOCK_OPEN = re.compile(r"<(p|li|h3|h4|blockquote)>")
# One line typed in the editor with no marks comes as text, with these written the way a browser writes them.
_WRITTEN = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&nbsp;": " "}


def _typed(text: str) -> str:
    return re.sub("|".join(_WRITTEN), lambda m: _WRITTEN[m[0]], text)


def is_markup(value) -> bool:
    return isinstance(value, str) and _MARKUP.search(value) is not None


def _sanitize(markup: str) -> str:
    markup = _DIV_CLOSE.sub("</p>", _DIV_OPEN.sub("<p>", markup))
    return nh3.clean(markup, tags=set(TAGS), attributes={"a": {"href"}},
                     url_schemes={"https", "http", "mailto", "tel"}, clean_content_tags={"script", "style"},
                     strip_comments=True).strip()


def to_text(value) -> str:
    """The text a visitor reads, one line per paragraph or list item."""
    if not isinstance(value, str):
        return ""
    if not is_markup(value):
        return _typed(value).strip()
    text = _TAG.sub("", _LINE_END.sub("\n", _sanitize(value)))
    lines = (" ".join(html.unescape(line).split()) for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def visible_length(value) -> int:
    return len(to_text(value))


def clean(value) -> str | None:
    """The value to store: markup sanitized ("" when it holds no text), plain text as typed."""
    if not isinstance(value, str):
        return None
    if not is_markup(value):
        return value
    out = _sanitize(value)
    return out if to_text(out) else ""


def to_html(value) -> str:
    """The value for a page: markup sanitized again, plain text one paragraph a line. Every block
    finds its own direction, so an English line in an Arabic description reads left to right."""
    if not isinstance(value, str):
        return ""
    if is_markup(value):
        return _BLOCK_OPEN.sub(r'<\1 dir="auto">', _sanitize(value))
    return "".join(f'<p dir="auto">{html.escape(line.strip(), quote=False)}</p>'
                   for line in _typed(value).split("\n") if line.strip())
