"""The language switch: the same address in another language (sf10 trial).

The switch led to the page's canonical address, which names the page alone, so a visitor on
`/shop?q=لوجيتك` who pressed «EN» landed on the whole shop in English. The switch now keeps the
address the visitor is on, its path and every query parameter in their order (the search, the
category, the filters, the page, an order confirmation's token), and changes only `lang`: the
default language has none, any other `lang=<code>`. The canonical and hreflang links stay the
page's own address, without the query.
"""
from urllib.parse import parse_qsl, quote, urlencode

_MAX = 2000  # longer than any address a page links to; a longer one switches to the page alone


def switch_href(here: str | None, code: str, default: str, fallback: str) -> str:
    """`here` (the path and query the visitor asked for) in language `code`; `fallback` (the
    page's address) when `here` is not a path of this site."""
    if not isinstance(here, str) or not here.startswith("/") or here.startswith("//") or len(here) > _MAX:
        here = fallback
    path, _, query = here.partition("?")
    pairs = [(k, v) for k, v in parse_qsl(query, keep_blank_values=True) if k != "lang"]
    if code != default:
        pairs.append(("lang", code))
    return path + ("?" + urlencode(pairs, quote_via=quote) if pairs else "")
