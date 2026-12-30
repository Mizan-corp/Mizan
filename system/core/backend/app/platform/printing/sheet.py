"""One family of documents on a sheet of paper: the shop at the top, who it is for, the lines, the total,
then the shop's words and the document's barcode. A module builds its own document from these parts and
serves it itself; nothing here knows what a sale is.

Black carries everything. The shop's colour appears twice, on the rule and the total, darkened until it
reads on white, so a black-and-white printer loses nothing. Digits are Latin in both languages.

Every part takes plain text and escapes it, except where it says `Html`.

A document that fits one page has its foot at the bottom of the page, and no page number. A longer one
repeats the headings of its lines, names itself and numbers its pages, and keeps its last line, the total
and the foot on the same page: they are the end of the lines' own table (`lines(end=…)`), since Chrome forgets
`break-before: avoid` after a table once that has crossed a page.
CSS can't ask how long a document is, so the page's script does (and html_to_pdf for a PDF, `on_one_page`):
without either it still prints, unnumbered.
"""
from __future__ import annotations

import asyncio
import base64
import html
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, tzinfo
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.manifest import color_rgb, contrast
from app.platform.printing import typefaces
from app.platform.printing.amount_words import in_words
from app.platform.printing.barcodes import encode
from app.platform.printing.engine import Html
from app.platform.settings.countries import money
from app.platform.settings.vat import format_tax_number
from app.platform.tenancy import clock

logger = logging.getLogger(__name__)

AR_MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")
EN_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
WORDS = {"ar": {"page": "صفحة", "of": "من", "tax_number": "رقم التسجيل الضريبي", "item": "الصنف", "qty": "الكمية", "price": "السعر",
                "less": "الخصم", "line": "الإجمالي", "code": "الكود", "notes": "ملاحظات", "am": "ص", "pm": "م"},
         "en": {"page": "Page", "of": "of", "tax_number": "Tax registration no.", "item": "Item", "qty": "Qty", "price": "Price",
                "less": "Discount", "line": "Total", "code": "Code", "notes": "Notes", "am": "AM", "pm": "PM"}}
PIECE = "عدد"  # a product's unit when none was chosen: "3" says as much as "3 عدد"
# The units Mizan itself offers (a new product's, the till's «وحدات بتتباع بالكسر», the import's examples), on an English paper.
UNITS_EN = {"قطعة": "pcs", "علبة": "box", "كيلو": "kg", "كيلوجرام": "kg", "كجم": "kg", "كغ": "kg", "جرام": "g", "جم": "g", "طن": "ton",
            "متر": "m", "م": "m", "سم": "cm", "متر مربع": "m²", "م2": "m²", "متر مكعب": "m³", "م3": "m³", "لتر": "L", "ل": "L", "مل": "ml",
            "ياردة": "yd", "قدم": "ft"}
INK = "#111111"
HEIGHT_MM = 296  # of A4's 297: a sheet as tall as the page can push out an empty one
WIDE_MM = 209  # the same, of a page on its side

# START and END are the page's own sides: the PDF engine reads no logical properties. The first part, with the
# shop's heading, is also a page's that a module lays out itself.
BASE = """*{box-sizing:border-box;margin:0;padding:0}
html{background:#dedad5}
body{font:400 10.5pt/1.6 STACK;color:#111;-webkit-print-color-adjust:exact;print-color-adjust:exact}
bdi{font-variant-numeric:tabular-nums lining-nums}.m{white-space:nowrap;direction:ltr;unicode-bidi:isolate}
small{font-size:8.5pt;color:#4d4d4d}
.top{display:flex;justify-content:space-between;align-items:flex-start;padding-bottom:6mm;border-bottom:1.1mm solid SHOP}
.brand{max-width:100mm}.brand img{display:block;max-height:15mm;max-width:62mm;margin-bottom:3mm}
.wordmark{display:block;font-size:22pt;font-weight:700;line-height:1.4;color:SHOP}
.brand p{font-size:9.5pt;color:#4d4d4d;line-height:1.7}.brand p b{color:#111;font-weight:600}
.doc{text-align:END;white-space:nowrap}.doc h1{font-size:28pt;font-weight:700;line-height:1.3}
.doc p{color:#4d4d4d}.doc .no{font-size:14pt;color:#111;font-weight:700}
.void{display:inline-block;border:.6mm solid #111;padding:0 3mm;margin-START:2mm;font-size:12pt;line-height:1.5;color:#111}
"""
_CSS = """.sheet{width:210mm;margin:5mm auto;padding:13mm 15mm 10mm;background:#fff}
.party{display:flex;justify-content:space-between;padding:6mm 0 8mm}.party>div:first-child{max-width:110mm}
.party span{display:block;font-size:9pt;color:#4d4d4d}.party b{font-size:13.5pt;font-weight:700;line-height:1.5}.party p{color:#4d4d4d}
.state{text-align:END}
.lines{width:100%;border-collapse:collapse}
.lines thead{display:table-header-group}.lines>*>tr,.lines .last{break-inside:avoid}
.lines th{font-size:9pt;font-weight:600;color:#4d4d4d;text-align:START;padding:0 0 2mm;border-bottom:.45mm solid #111;white-space:nowrap}
.lines>*>tr>td{padding:2.6mm 0;border-bottom:.2mm solid #c9c9c9;vertical-align:baseline}
.lines .ix{width:8mm;color:#4d4d4d;font-size:9pt}.lines .nm{overflow-wrap:anywhere}.lines .nm b{font-weight:600}.lines .nm small{display:block;line-height:1.5}
.lines .n{text-align:right;width:1%;white-space:nowrap;padding-START:8mm}.lines td.n small{display:block;line-height:1.3}
.lines .cd{width:1%;white-space:nowrap;padding-START:8mm;color:#4d4d4d;font-size:9pt}
.lines .q{text-align:center}.lines td.q small{display:inline}
.lines .t{font-weight:700;width:32mm}.lines th.t{font-weight:600}
.dense .lines>*>tr>td{padding:1.75mm 0}.dense .lines>*>tr>td.n{padding-START:8mm}.sheet .lines>*>tr>.end{padding:0;border:0}.dense .party{padding:4.5mm 0 5mm}
.sum{display:flex;justify-content:space-between;align-items:flex-start;margin-top:5mm}
.words{width:90mm;padding-top:1mm}.words p+p{margin-top:3mm;color:#4d4d4d;font-size:9.5pt;white-space:pre-line;overflow-wrap:anywhere}
.sum table{width:84mm;border-collapse:collapse}.sum td{padding:1.1mm 0;color:#4d4d4d;vertical-align:baseline}.sum td+td{text-align:END;color:#111;white-space:nowrap}
/* The small totals stand in the lines' own column of totals. */
.sum .m{display:inline-block;width:24mm;text-align:right}.sum .grand .m{width:auto}
.sum .grand td{border-top:.45mm solid #111;border-bottom:.45mm solid #111;padding:2mm 0;color:#111;font-size:13pt;font-weight:700;vertical-align:middle}
.sum .grand td+td{font-size:22pt;line-height:1.3;color:SHOP}.sum .grand small{font-size:10.5pt;font-weight:400}
.sum .owed td{color:#111;font-weight:700;font-size:13pt}
.foot{display:flex;justify-content:space-between;align-items:flex-end;padding-top:8mm}
.policy{max-width:95mm;font-size:9.5pt;line-height:1.75;white-space:pre-line}.policy h2{font-size:10.5pt;font-weight:700}
.sign{border-top:.3mm solid #111;padding-top:1.5mm;margin-top:14mm;width:58mm;text-align:center;font-size:9.5pt}
.code{text-align:center;line-height:1.4}.code svg{display:block;margin:0 auto 1mm}.code span{font-weight:600;font-size:9.5pt}
@page{size:A4;margin:20mm 15mm 17mm}
@page long:first{margin-top:13mm}
@page one{margin:0}
@media print{html{background:#fff}.sheet{page:long;width:auto;margin:0;padding:0}}
.one .sheet{page:one;position:relative;width:210mm;height:296mm;margin:0;padding:13mm 15mm 10mm}
.one .foot{position:absolute;bottom:12mm;left:15mm;right:15mm}
@media screen{.one .sheet{margin:5mm auto}}
"""
# The heading and the number of each page of a long document. The first page has the whole heading.
_NUMBERS = """@page long{@top-START{content:TITLE;font:600 10pt STACK;color:#111}
@bottom-center{content:PAGE counter(page) OF counter(pages);font:400 8.5pt STACK;color:#4d4d4d}}
@page long:first{@top-START{content:none}}
"""
_FIT = 'if(document.querySelector(".sheet").getBoundingClientRect().height*25.4/96<=%d)document.documentElement.className="one";'


def h(value) -> str:
    return html.escape(str(value)) if value is not None else ""


def text(value) -> str:
    """Plain text as Html; a piece that already is one stays as it is."""
    return value if isinstance(value, Html) else h(value)


# ── Values ────────────────────────────────────────────────────────────────────

def dec(value) -> Decimal:
    return Decimal(str(value or 0))


def amount(value) -> Html:
    value = dec(value)
    return Html(f'<bdi class="m">{"−" if value < 0 else ""}{abs(value):,.2f}</bdi>')


def code(value) -> Html:
    """A phone or a document's number: left to right in both languages. The PDF engine doesn't isolate a
    bare <bdi>, and turned «0100 555 0101» into «0101 555 0100»."""
    return Html(f'<bdi class="m" dir="ltr">{h(value)}</bdi>')


def quantity(value) -> str:
    """As sold: up to the three decimals stock keeps, none for whole ones."""
    whole, _, part = f"{dec(value):,.3f}".partition(".")
    return whole + (f".{part.rstrip('0')}" if part.rstrip("0") else "")


def percent(part, of) -> str:
    """«5%» when the discount is a whole percentage, to the cent; "" for any other."""
    part, of = dec(part), dec(of)
    if part <= 0 or of <= 0:
        return ""
    whole = (part * 100 / of).to_integral_value(ROUND_HALF_UP)
    return f"{whole:f}%" if (of * whole / 100).quantize(Decimal("0.01"), ROUND_HALF_UP) == part else ""


def day(value, lang: str) -> str:
    """«28 ديسمبر 2026», on the shop's clock for a moment; a plain date stays as it is."""
    if isinstance(value, datetime):
        value = (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(clock.TZ)
    elif not isinstance(value, date):
        value = date.fromisoformat(str(value))
    return f"{value.day} {(EN_MONTHS if lang == 'en' else AR_MONTHS)[value.month - 1]} {value.year}"


def moment(value: datetime, lang: str, zone: tzinfo = clock.TZ) -> str:
    """The day and the time of it."""
    at = (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(zone)
    return f"{day(at.date(), lang)}{', ' if lang == 'en' else '، '}{at.hour % 12 or 12}:{at:%M} {WORDS[lang]['pm' if at.hour >= 12 else 'am']}"


def on_paper(color: str | None) -> str:
    """The shop's colour, darkened until it reads on white paper; black for one that isn't a colour."""
    rgb = color_rgb(color) if color else None
    if rgb is None:
        return INK
    for step in range(11):
        shade = "#" + "".join(f"{round(max(0.0, c) * 255 * (1 - step / 10)):02x}" for c in rgb)
        if (contrast(shade, "#ffffff") or 0) >= 4.5:
            return shade
    return INK


# ── The shop ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Shop:
    """The shop as its documents in one language name it."""
    lang: str
    name: str
    logo: str = ""
    phone: str = ""
    address: str = ""
    contacts: tuple[tuple[str, str], ...] = ()  # (whose, phone)
    tax_number: str = ""
    currency: str | None = None
    color: str = INK


LOGO_PX = (740, 180)  # its largest place on the sheet, 62 × 15 mm, at the 300 dots an inch of a printer


def _printed(data: bytes, black: bool) -> str:
    """An image as a data: address, no larger than it prints. `black`: for a head that prints black or
    nothing, on white and as dark as it gets."""
    from PIL import Image, ImageOps

    out = BytesIO()
    with Image.open(BytesIO(data)) as img:
        img = img.convert("RGBA")
        img.thumbnail(LOGO_PX)
        if black:
            img = ImageOps.autocontrast(Image.alpha_composite(Image.new("RGBA", img.size, "white"), img).convert("L"))
        img.save(out, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


async def _logo(db: AsyncSession, url, black: bool = False) -> str:
    """The logo the shop uploaded, inside the page itself: a PDF reads no address of the shop's files.
    Any other is only an https address or one of the app's own paths: no file:, data: or javascript:."""
    from app.framework import files

    url = str(url or "").strip()
    if not url.startswith(("https://", "/")) or url.startswith("//"):
        return ""
    if await db.scalar(select(files.WorkspaceFile.id).where(files.WorkspaceFile.url == url, files.WorkspaceFile.kind == "logo").limit(1)):
        try:
            if data := await files.read_public(db, url):
                return await asyncio.to_thread(_printed, data, black)
        except Exception:  # a logo that can't be read never stops a document
            logger.warning("could not read the logo for a document", exc_info=True)
    return url


async def shop_on_paper(db: AsyncSession, lang: str, *, black: bool = False) -> Shop:
    """The shop from its settings. `black`: for a receipt printer, which has no colours."""
    from app.platform.printing.routes import get_settings
    from app.platform.tenancy.context import bound_tenant_id
    from app.platform.tenancy.models import Tenant
    from app.platform.themes.service import print_color

    s = await get_settings(db)
    profile = s.get("business_profile") if isinstance(s.get("business_profile"), dict) else {}
    # The colour of its documents, when the workspace set one; else its theme's (ADR-010 D3).
    color = s.get("primary_color")
    if not color and (tenant := await db.get(Tenant, bound_tenant_id())):
        color = await print_color(db, tenant)
    contacts = s.get("contact_phones") if isinstance(s.get("contact_phones"), list) else []
    return Shop(
        lang=lang, name=str(s.get(f"company_name_{lang}") or s.get("store_name") or "").strip(), logo=await _logo(db, s.get("logo_url"), black),
        phone=str(s.get("store_phone") or ""), address=str((lang == "en" and profile.get("address_en")) or s.get("store_address") or ""),
        contacts=tuple((str(c.get("name") or ""), str(c["phone"])) for c in contacts if isinstance(c, dict) and c.get("phone")),
        tax_number=format_tax_number(s.get("tax_number")) if s.get("tax_number") else "", currency=s.get("currency") or None,
        color=INK if black else on_paper(color))


# ── The parts ─────────────────────────────────────────────────────────────────

def heading(shop: Shop, title: str, number: str = "", under=(), *, tax_number: bool = False, void: str = "") -> Html:
    """Whose document it is, what it is and its number. `under`: the lines below the number; `void`: why
    it doesn't count («ملغاة»)."""
    name = (f'<img src="{h(shop.logo)}" alt="">' if shop.logo else "") + (
        "" if shop.logo else f'<b class="wordmark" dir="auto">{h(shop.name)}</b>')
    reach = " · ".join(x for x in (f"<b>{code(shop.phone)}</b>" if shop.phone else "", h(shop.address)) if x)
    rest = [f"<b>{h(shop.name)}</b>" if shop.logo else "", reach,
            " · ".join(f"{h(who)} <b>{code(phone)}</b>".strip() for who, phone in shop.contacts if phone != shop.phone),
            f"{h(WORDS[shop.lang]['tax_number'])} <b>{code(shop.tax_number)}</b>" if tax_number and shop.tax_number else ""]
    which = " ".join(x for x in (code(number) if number else "", f'<b class="void">{h(void)}</b>' if void else "") if x)
    return Html(f'<header class="top"><div class="brand">{name}<p>{"<br>".join(x for x in rest if x)}</p></div>'
                f'<div class="doc"><h1>{h(title)}</h1>{f'<p class="no">{which}</p>' if which else ""}'
                + "".join(f"<p>{text(x)}</p>" for x in under if x) + "</div></header>")


def party(label: str, name: str, details=(), state: tuple[str, str, str] | None = None) -> Html:
    """Who it is for, and across from them the one thing they look for: (its label, itself, a note)."""
    side = ""
    if state:
        side = f'<div class="state"><span>{h(state[0])}</span><b>{text(state[1])}</b>{f"<p>{text(state[2])}</p>" if state[2] else ""}</div>'
    return Html(f'<div class="party"><div><span>{h(label)}</span><b dir="auto">{h(name)}</b>'
                + "".join(f"<p>{text(x)}</p>" for x in details if x) + f"</div>{side}</div>")


@dataclass(frozen=True)
class Line:
    name: str
    qty: object
    price: object
    unit: str = ""
    less: object = 0
    note: str = ""  # Html
    code: str = ""  # the product's


def unit(line: Line, lang: str) -> str:
    """A line's unit, "" when it says nothing. One of Mizan's own is in the paper's language; the shop's own, as typed."""
    said = (line.unit or "").strip()
    said = "قطعة" if said == "Piece" else said  # what the English form gives a new product
    if lang == "en" and said in UNITS_EN:
        return "pc" if UNITS_EN[said] == "pcs" and dec(line.qty) == 1 else UNITS_EN[said]
    return "" if said == PIECE else said


def lines(items: list[Line], lang: str, *, price: str = "", end: tuple[Html, ...] = ()) -> Html:
    """The lines, with a column for codes and one for discounts only when a line has one. `end`: what follows
    them (`sums`, `foot`), never on a page without a line."""
    w, less, codes = WORDS[lang], any(dec(i.less) for i in items), any(i.code for i in items)
    head = (f'<th class="ix">#</th><th>{h(w["item"])}</th>' + (f'<th class="cd">{h(w["code"])}</th>' if codes else "") + f'<th class="n q">{h(w["qty"])}</th><th class="n">{h(price or w["price"])}</th>'
            + (f'<th class="n">{h(w["less"])}</th>' if less else "") + f'<th class="n t">{h(w["line"])}</th>')
    rows = []
    for at, i in enumerate(items, 1):
        gross, off = dec(i.qty) * dec(i.price), dec(i.less)
        of = f" <small>{h(unit(i, lang))}</small>" if unit(i, lang) else ""
        share = percent(off, gross)
        off_cell = f'{amount(-off)}{f"<small>{share}</small>" if share else ""}' if off else ""
        rows.append(f'<tr><td class="ix">{at}</td><td class="nm"><b dir="auto">{h(i.name)}</b>{f"<small>{i.note}</small>" if i.note else ""}</td>'
                    + (f'<td class="cd">{code(i.code) if i.code else ""}</td>' if codes else "")
                    + f'<td class="n q"><bdi class="m">{quantity(i.qty)}</bdi>{of}</td><td class="n">{amount(i.price)}</td>'
                    + (f'<td class="n">{off_cell}</td>' if less else "") + f'<td class="n t">{amount(gross - off)}</td></tr>')
    if end:
        rows[-1:] = ['</tbody><tbody class="last">', *rows[-1:], f'<tr><td class="end" colspan="{5 + bool(codes) + bool(less)}">{"".join(end)}</td></tr>']
    return Html(f'<table class="lines"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>')


def currency(shop: Shop) -> str:
    """«ج.م», beside a total."""
    return money.format(0, shop.lang, shop.currency).partition(" ")[2]


def sums(shop: Shop, rows, label: str, total, after=(), notes: str = "") -> Html:
    """The total in words, and the rows that make it: (label, amount) before it and after it, the last
    ones (label, amount, True) for what is still owed."""
    said = in_words(total, shop.lang, shop.currency)
    table = [f"<tr><td>{h(name)}</td><td>{amount(value)}</td></tr>" for name, value in rows]
    table.append(f'<tr class="grand"><td>{h(label)}</td><td>{amount(total)} <small>{h(currency(shop))}</small></td></tr>')
    table += [f'<tr class="{"owed" if rest else "paid"}"><td>{h(name)}</td><td>{amount(value)}</td></tr>' for name, value, *rest in after]
    return Html(f'<section class="sum"><div class="words"><p>{h(said)}</p>'
                + (f"<p>{h(WORDS[shop.lang]['notes'])}: {h(notes)}</p>" if notes else "") + f'</div><table>{"".join(table)}</table></section>')


def foot(title: str = "", words: str = "", sign: str = "", number: str = "") -> Html:
    """What the shop says, a place to sign, and the document's number as bars a scanner reads. Without the
    bars, the signature stands in their place."""
    bars = encode(number) if number else None
    signed = f'<p class="sign">{h(sign)}</p>' if sign else ""
    said = (f"<h2>{h(title)}</h2>" if title else "") + (f'<p dir="auto">{text(words)}</p>' if words else "") + (signed if bars else "")
    drawn = f'<div class="code">{bars.svg(Decimal("0.33"), Decimal("11"))}<span>{code(number)}</span></div>' if bars else signed
    return Html(f'<footer class="foot"><div class="policy">{said}</div>{drawn}</footer>')


def when_ready(steps: str = "", *, dialog: bool = True) -> str:
    """What the browser does once the page is laid out with its fonts: `steps`, then the print dialog. The tab
    stays open, so a document can also just be read."""
    opens = "setTimeout(function(){window.print()},100);" if dialog else ""
    return f'<script>addEventListener("load",function(){{document.fonts.ready.then(function(){{{steps}{opens}}})}});</script>'


def style(shop: Shop, css: str) -> str:
    """`css` with STACK, SHOP, START and END filled in: the typefaces, the shop's colour and the language's sides."""
    ltr = shop.lang == "en"
    css = css.replace("STACK", typefaces.STACK).replace("SHOP", shop.color)
    return css.replace("START", "left" if ltr else "right").replace("END", "right" if ltr else "left")


def shell(shop: Shop, title: str, css: str, body: str) -> str:
    """The page itself around a body that is ready, with the typefaces inside it."""
    return (f'<!DOCTYPE html><html lang="{shop.lang}" dir="{"ltr" if shop.lang == "en" else "rtl"}"><head><meta charset="utf-8">'
            f"<title>{h(title)}</title><style>{typefaces.faces()}{css}</style></head><body>{body}</body></html>")


def page(shop: Shop, title: str, number: str, *parts: str, many: bool = False, dialog: bool = False, wide: bool = False) -> str:
    """The document. `many`: enough lines to set them closer; `dialog`: opens the print dialog; `wide`: on A4's side."""
    w, css = WORDS[shop.lang], style(shop, BASE + _CSS + _NUMBERS)
    if wide:
        css = css.replace("210mm", "297mm").replace(f"{HEIGHT_MM}mm", f"{WIDE_MM}mm").replace("size:A4", "size:A4 landscape")
    # The title last: it holds the shop's own words.
    for name, said in (("PAGE", f"{w['page']} "), ("OF", f" {w['of']} "), ("TITLE", " · ".join(x for x in (shop.name, title, number) if x))):
        css = css.replace(name, _css_text(said), 1)
    return shell(shop, f"{title} {number}", css,
                 f'<main class="sheet{" dense" if many else ""}">{"".join(parts)}</main>{when_ready(_FIT % (WIDE_MM if wide else HEIGHT_MM), dialog=dialog)}')


def _css_text(value: str) -> str:
    """A CSS string that can't end itself or the <style> it is in."""
    return '"' + "".join(c for c in value if c not in '"\\<>\n\r') + '"'


def on_one_page(page_html: str) -> str | None:
    """The document laid out for the one page it turned out to need; None for a page of another kind."""
    if '<main class="sheet' not in page_html:
        return None
    return page_html.replace('<html lang="', '<html class="one" lang="', 1)
