"""One family of receipts on a roll, 80 or 58 mm wide: the shop at the top, what it is, its lines or facts, the
total, then the shop's words and the document's number as bars. A module builds its own receipt from these
parts, as it does its A4 documents from sheet.py's, and roll.py gives the page the roll's width and its length.

A receipt printer's head prints black or nothing: no greys, no hairlines and nothing under 8.5 points. Every
part takes plain text and escapes it, except where it says `Html`."""
from __future__ import annotations

from datetime import UTC, datetime, tzinfo
from decimal import Decimal

from app.framework.units import stands_apart
from app.platform.printing import typefaces
from app.platform.printing.barcodes import encode
from app.platform.printing.engine import Html
from app.platform.printing.roll import PRINTED, WIDTHS, roll_page
from app.platform.printing.sheet import WORDS, Line, Shop, amount, beside, code, currency, dec, h, percent, quantity, text, unit
from app.platform.tenancy import clock

LESS = {"ar": "خصم", "en": "less"}
AT = {"ar": "بسعر", "en": "at"}  # before the price where the unit has a «×» of its own: «30 × كرتونة 24 بسعر 96.00»
_CSS = """*{box-sizing:border-box;margin:0;padding:0}
body{width:WIDEmm;margin:0 auto;padding:4mm 0 6mm;background:#fff;font:400 10pt/1.5 STACK;color:#000;overflow-wrap:anywhere}
bdi{font-variant-numeric:tabular-nums lining-nums}.m{white-space:nowrap;direction:ltr;unicode-bidi:isolate}
header{text-align:center}header img{display:block;max-height:12mm;max-width:46mm;margin:0 auto 1.5mm}
.wordmark{display:block;font-size:16pt;font-weight:700;line-height:1.4}
.about{border-top:.5mm solid #000;margin-top:2.5mm;padding-top:2mm}.about h1{font-size:11.5pt;font-weight:700}
.void{border:.6mm solid #000;margin-top:1.5mm;text-align:center;font-size:12pt;font-weight:700}
.items{border:solid #000;border-width:.3mm 0;margin:2mm 0 1.5mm;padding:1mm 0;list-style:none}
.items li{padding:1.1mm 0}.items b{display:block;font-weight:600}.items small{display:block;font-size:8.5pt}
/* The total's own rule closes the lines when nothing stands between them. */
.items:has(+.sums>.grand:first-child){border-bottom:0;margin-bottom:0}
.items p{display:flex;justify-content:space-between;gap:3mm}.items em{font-style:normal;font-weight:700}
.less{white-space:nowrap}.items i{font-style:normal}.items .one{display:flex;justify-content:space-between;gap:3mm;align-items:baseline}
.sums div{display:flex;justify-content:space-between;align-items:baseline;gap:4mm;padding:.4mm 0}
.sums .grand{border:solid #000;border-width:.6mm 0;margin:1.5mm 0;padding:1mm 0;font-size:12pt;align-items:center}
.sums .grand{flex-wrap:wrap;column-gap:2mm;overflow-wrap:normal}.sums .grand b{white-space:nowrap;margin-inline-start:auto}.sums .grand .m{font-size:21pt;font-weight:700;line-height:1.25}.sums .grand small{font-size:10pt;font-weight:600}.sums .owed{font-size:11.5pt;font-weight:700}
footer{text-align:center;margin-top:3mm;font-size:9pt}footer p{white-space:pre-line}footer svg{display:block;margin:3mm auto .5mm}
footer .m{font-size:10pt;font-weight:600}
"""
_NARROW = """body{font-size:9pt}.less{display:block}.items i{display:none}header img{max-height:9.5mm}.wordmark{font-size:13pt}.about h1{font-size:10pt}
.sums .grand{font-size:10.5pt}.sums .grand .m{font-size:15.5pt}.sums .grand small{font-size:8.5pt}footer{font-size:8.5pt}"""


def moment(value: datetime, lang: str, zone: tzinfo = clock.TZ, *, short: bool = False) -> Html:
    """«28/12/2026، 2:41 م», on the shop's clock. `short`: only the time, when it is today."""
    at = (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(zone)
    day = "" if short and at.date() == clock.now().astimezone(zone).date() else f"{at:%d/%m/%Y}{', ' if lang == 'en' else '، '}"
    return Html(f"{day}{at.hour % 12 or 12}:{at:%M} {WORDS[lang]['pm' if at.hour >= 12 else 'am']}")


def heading(shop: Shop, note: str | None = "", *, tax_number: bool = False) -> Html:
    """The shop, and what it says at the top of its receipts."""
    name = f'<img src="{h(shop.logo)}" alt=""><b dir="auto">{h(shop.name)}</b>' if shop.logo else f'<b class="wordmark" dir="auto">{h(shop.name)}</b>'
    lines = (h(shop.address), code(shop.phone) if shop.phone else "",
             f"{h(WORDS[shop.lang]['tax_number'])} {code(shop.tax_number)}" if tax_number and shop.tax_number else "", text(note or ""))
    return Html(f'<header>{name}{"".join(f"<p>{x}</p>" for x in lines if x)}</header>')


def about(title: str, number: str = "", under=(), void: str = "") -> Html:
    """What it is and its number. `under`: the lines below; `void`: why it doesn't count («ملغاة»)."""
    return Html(f'<section class="about"><h1>{h(title)}{f" {code(number)}" if number else ""}</h1>'
                + "".join(f"<p>{text(x)}</p>" for x in under if x) + (f'<p class="void">{h(void)}</p>' if void else "") + "</section>")


def items(lines: list[Line], lang: str) -> Html:
    """Each line's name, and under it how many at what price. One piece at its own price needs no second line."""
    rows = []
    for i in lines:
        gross, off = dec(i.qty) * dec(i.price), dec(i.less)
        said = unit(i, lang)
        of, at = f" {beside(said)}" if said else "", AT[lang] if stands_apart(said) else "×"
        note, total = f"<small>{i.note}</small>" if i.note else "", f"<em>{amount(gross - off)}</em>"
        if dec(i.qty) == 1 and not off and not of:
            rows.append(f'<li><div class="one"><b dir="auto">{h(i.name)}</b>{total}</div>{note}</li>')
            continue
        less = f'<i> · </i><span class="less">{LESS[lang]} {percent(off, gross) or amount(off)}</span>' if off else ""
        rows.append(f'<li><b dir="auto">{h(i.name)}</b>{note}<p><span><bdi class="m">{quantity(i.qty)}</bdi>{of} {at} {amount(i.price)}{less}</span>{total}</p></li>')
    return Html(f'<ul class="items">{"".join(rows)}</ul>')


def sums(shop: Shop, rows, label: str, total, after=()) -> Html:
    """The rows that make the total, the total, and the ones after it: (label, amount), or (label, amount,
    True) for what is still owed."""
    def row(name, value, kind: str = "") -> str:
        return f'<div{f" class={kind}" if kind else ""}><span>{h(name)}</span>{amount(value)}</div>'

    grand = f'<div class="grand"><span>{h(label)}</span><b>{amount(total)} <small>{h(currency(shop))}</small></b></div>'
    return Html('<section class="sums">' + "".join(row(*r) for r in rows) + grand
                + "".join(row(name, value, "owed" if owed else "") for name, value, *owed in after) + "</section>")


def foot(words: str | None, number: str, width: str) -> Html:
    """What the shop says, and the number as the widest bars a scanner can read off this roll."""
    bars = encode(number) if number else None
    wide = bars and bars.module_mm(Decimal(WIDTHS[width]), Decimal(WIDTHS[width] - PRINTED[width]) / 2)
    drawn = f"{bars.svg(wide, Decimal(12))}{code(number)}" if wide else ""
    return Html(f'<footer>{f"<p dir=auto>{text(words)}</p>" if words else ""}{drawn}</footer>')


def page(shop: Shop, title: str, number: str, *parts: str, width: str, dialog: bool = True, css: str = "") -> str:
    """The receipt. `dialog`: the page sets its own length and opens the print dialog; `css`: of the module's own parts."""
    css = _CSS.replace("WIDE", str(PRINTED[width])) + (_NARROW if width == "58mm" else "") + css
    return (f'<!DOCTYPE html><html lang="{shop.lang}" dir="{"ltr" if shop.lang == "en" else "rtl"}"><head><meta charset="utf-8">'
            f"<title>{h(title)} {h(number)}</title>{roll_page(width, autoprint=dialog)}<style>{typefaces.faces()}{css.replace('STACK', typefaces.STACK)}</style></head>"
            f'<body>{"".join(parts)}</body></html>')
