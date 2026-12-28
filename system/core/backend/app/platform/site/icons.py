"""The icons the site's own parts draw (header, phone bars, menus), and the page icons an owner picks from
(manifest.PAGE_ICONS): one stroke set, inline, in the text's colour."""
from __future__ import annotations

from markupsafe import Markup

_PATHS = {
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "user": '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    "heart": '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5'
             ' 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>',
    "compare": '<path d="M8 3 4 7l4 4"/><path d="M4 7h16"/><path d="m16 21 4-4-4-4"/><path d="M20 17H4"/>',
    "cart": '<circle cx="8" cy="21" r="1"/><circle cx="19" cy="21" r="1"/><path d="M2.05 2.05h2l2.66 12.42a2 2 0 0 0 2'
            ' 1.58h9.78a2 2 0 0 0 1.95-1.57l1.65-7.43H5.12"/>',
    "whatsapp": '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>',
    "phone": '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0'
             ' 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16'
             ' 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>',
    "grid": '<rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/>'
            '<rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/>',
    "chevron": '<path d="m6 9 6 6 6-6"/>',
}


def icon(name: str | None) -> Markup:
    """The icon as inline SVG (hidden from screen readers: the words beside it, or its link's label, say it).
    Nothing for a name in neither set."""
    if not name:
        return Markup("")
    paths = _PATHS.get(name)
    if paths is None:
        from .render import _ICON_MARKUP
        paths = _ICON_MARKUP.get(name)
    if paths is None:
        return Markup("")
    return Markup('<svg class="mz-i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" '  # noqa: S704
                  f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{paths}</svg>')
