"""Printing on a receipt roll: the one width the workspace's receipts have (the till's printer settings,
integrations/pos_hardware), and a page that fits it. Every module's receipts
(a sale's, a repair's) print through here; the parts they are made of are in receipt.py.

A roll is cut after the page, so the page must be as long as the receipt. CSS has no word for that
("80mm auto" is not a size, and browsers then print on A4), so the page measures itself once it is
laid out, sets its own size and opens the print dialog.
"""
from __future__ import annotations

from sqlalchemy import and_, case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import Base
from app.platform.tenancy.context import bound_tenant_id

WIDTHS = {"80mm": 80, "58mm": 58}
PRINTED = {"80mm": 72, "58mm": 48}  # the millimetres of the roll the print head reaches
DEFAULT_WIDTH = "80mm"

# The notes a workspace starts with (integrations/pos_hardware). An owner's own words print as
# written in both languages; these are ours, so an English receipt says them in English.
HEADER_NOTE = "أهلاً وسهلاً بكم — نسعد بخدمتكم دائماً"
FOOTER_NOTE = "البضاعة المباعة ترد وتستبدل خلال 14 يوماً بموجب الفاتورة"
OUR_NOTES = {HEADER_NOTE: "Welcome. We're glad to serve you",
             FOOTER_NOTE: "Goods can be returned or exchanged within 14 days with this receipt"}

# The tab a receipt was opened in closes once the print dialog does. (A phone's browser reports the end
# of printing at once, so its tab stays.)
_DIALOG = """
  if (!/Android|iPhone|iPad/.test(navigator.userAgent)) addEventListener("afterprint", function () { window.close(); });
  setTimeout(function () { window.print(); }, 100);"""
# Rolls are never wider than long: some printer drivers turn such a page on its side.
_FIT = """
  var mm = Math.ceil(document.body.getBoundingClientRect().height * 25.4 / 96) + 1;
  document.getElementById("page").textContent = "@page{size:%(mm)dmm " + Math.max(mm, %(mm)d + 1) + "mm;margin:0}";"""


def _script(steps: str) -> str:
    """Once the page has its pictures and its fonts: both change how long it is."""
    return f'<script>\naddEventListener("load", function () {{ document.fonts.ready.then(function () {{{steps}\n}}); }});\n</script>'


def roll_page(width: str, *, autoprint: bool = True) -> str:
    """The head of a page `width` wide: its size and, with `autoprint`, the script that gives it its own
    length and opens the print dialog. Without scripts it still has the roll's width, and a long page's
    length."""
    mm = WIDTHS[width]
    return f'<style id="page">@page{{size:{mm}mm 297mm;margin:0}}</style>' + (
        _script(_FIT % {"mm": mm} + _DIALOG) if autoprint else "")


def _profiles():
    """The till's printer settings: their table by name, as the platform imports no module."""
    return Base.metadata.tables["pos_hardware_profiles"]


async def roll_width(db: AsyncSession) -> str:
    """The width of the workspace's roll."""
    t = _profiles()
    found = await db.scalar(select(t.c.paper_width).where(t.c.tenant_id == bound_tenant_id())
                            .order_by(t.c.is_default.desc()).limit(1))
    return found if found in WIDTHS else DEFAULT_WIDTH


def said_in(lang: str, note: str | None) -> str | None:
    return OUR_NOTES.get(note, note) if lang == "en" else note


async def receipt_words(db: AsyncSession, lang: str = "ar") -> tuple[str | None, str | None]:
    """What the shop's receipts say above and below, from the till's printer settings. Our own words on
    returns are a promise: they print only once the shop has saved those settings with them."""
    t = _profiles()
    row = (await db.execute(select(t.c.header_note, t.c.footer_note, (t.c.updated_at > t.c.created_at).label("saved"))
                            .where(t.c.tenant_id == bound_tenant_id()).order_by(t.c.is_default.desc()).limit(1))).first()
    above, below, saved = row or (HEADER_NOTE, None, False)
    return said_in(lang, above), said_in(lang, own_note(below, saved))


def own_note(note: str | None, saved: bool) -> str | None:
    """The line below a receipt, unless it is the one we started the settings with and the shop never saved."""
    return note if saved or note != FOOTER_NOTE else None


async def set_receipt_words(db: AsyncSession, header_note: str, footer_note: str) -> None:
    """Change what the shop's receipts say above and below ("": nothing), both at once: so what is kept
    is what the shop saw when it saved. The caller commits."""
    await _write(db, header_note=header_note.strip() or None, footer_note=footer_note.strip() or None)


async def set_roll_width(db: AsyncSession, width: str, *, chosen: bool = False) -> None:
    """Change the width of the workspace's roll, for every receipt it prints. `chosen`: someone set the
    printer up, so the same width is an answer too (tenancy/first_steps.py). The caller commits."""
    if width == await roll_width(db) and not chosen:
        return
    t = _profiles()
    # A new width saves nobody's words on returns: ours, never saved, go.
    unsaved = and_(t.c.footer_note == FOOTER_NOTE, t.c.updated_at <= t.c.created_at)
    await _write(db, paper_width=width, footer_note=case((unsaved, None), else_=t.c.footer_note))


async def _write(db: AsyncSession, **values) -> None:
    """On the workspace's printer settings, made if it has none. They were saved once they are newer than
    they were made (own_note), in the same transaction too: hence the clock."""
    t = _profiles()
    own = select(t.c.id).where(t.c.tenant_id == bound_tenant_id()).order_by(t.c.is_default.desc()).limit(1).scalar_subquery()
    write = update(t).where(t.c.id == own).values(**values, updated_at=func.clock_timestamp())
    if not (await db.execute(write)).rowcount:
        await db.execute(t.insert().values(tenant_id=bound_tenant_id()))
        await db.execute(write)
