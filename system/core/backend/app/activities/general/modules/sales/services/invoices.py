"""The A4 document of a sale: an invoice, a quotation or a return, from the shared parts of a sheet
(platform/printing/sheet.py), in Arabic or English. The page a browser prints and the PDF are the same one."""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.services import papers
from app.activities.general.modules.sales.services.papers import Paper, way
from app.platform.printing import sheet
from app.platform.printing.roll import receipt_words
from app.platform.printing.sheet import Html, amount, code, h

MANY = 12  # lines from which they are set closer


def _state(p: Paper, shop: sheet.Shop) -> tuple | None:
    """Across from the customer, the one thing they look for: what is owed, how it was paid, what it is a return of."""
    w = p.w
    if p.kind == "return":
        return w["original"], code(p.original), ""
    if p.kind == "quotation" or p.void:
        return None
    if p.owed:
        return w["payment"], Html(f'{h(w["still"])} {amount(p.owed)} {h(sheet.currency(shop))}'), ""
    if p.on_account and p.back and p.back >= p.total:  # all of it came back, paid or not
        return w["payment"], w["returned"], ""
    if [m for m, _, _ in p.ways] == ["cod"]:
        return w["payment"], w["how"]["cod"], ""
    return w["payment"], w["paid_in_full"], way(w["how"], p.ways[0][0], p.ways[0][2]) if len(p.ways) == 1 and not p.later else ""


async def document(db: AsyncSession, sale_id: uuid.UUID, lang: str = "ar", *, dialog: bool = False) -> tuple[str, Paper]:
    """(the page, what it says). `dialog`: it opens the print dialog once it is laid out."""
    p = await papers.read(db, sale_id, lang)
    w, shop = p.w, papers.at_branch(await sheet.shop_on_paper(db, p.lang), p)

    above = [(w["line_discounts"], -p.line_less), (w["discount"], -p.less), (w["rounding"], -p.rounding), (w["delivery"], p.delivery)]
    above = [(name, value) for name, value in above if value]
    if p.tax is not None:
        above += [(w["net"], p.total - p.tax), (f"{w['vat']} {p.rate}".strip(), p.tax)]
    if above:
        above.insert(0, (w["subtotal"], p.before))

    label, after = w["total"], []
    if p.kind == "return":
        given = [(way(w["refunded"], m, wallet), value) for m, value, wallet in p.ways]
        label, after = (given[0][0], []) if len(given) == 1 else (w["refund"], given)
    elif p.owed or p.since or len(p.ways) > 1:
        after = [(way(w["paid"], m, wallet), value) for m, value, wallet in p.ways] + p.since + ([(w["owed"], p.owed, True)] if p.owed else [])

    if p.kind == "quotation":
        end = sheet.foot(*(papers.quotation_words(p, shop) or ()), number=p.number)
    elif p.kind == "return":
        end = sheet.foot(w["money_back"] if {m for m, _, _ in p.ways} - {"credit", "held"} else "", sign=w["sign"], number=p.number)
    else:
        end = sheet.foot(words=p.closing((await receipt_words(db, p.lang))[1]), number=p.number)
    return sheet.page(
        shop, w[p.kind], p.number,
        sheet.heading(shop, w[p.kind], p.number, (sheet.moment(p.at, p.lang), " · ".join(x for x in (p.branch, p.seller) if x)),
                      tax_number=p.tax is not None, void=w[p.void] if p.void else ""),
        sheet.party(w["for"] if p.kind == "quotation" else w["from"] if p.kind == "return" else w["to"], p.customer or w["walk_in"],
                    (Html(" · ".join(x for x in (code(p.phone) if p.phone else "", h(p.address)) if x)), p.details), _state(p, shop)),
        sheet.lines(p.lines, p.lang, end=(sheet.sums(shop, above, label, p.total, after, p.notes), end)),
        many=len(p.lines) > MANY, dialog=dialog), p


async def render_file(db: AsyncSession, sale_id: uuid.UUID, lang: str = "ar") -> tuple[bytes, str, str, Paper]:
    """(content, media type, extension, what it says): the document as a PDF, or as a printable page where the
    server can't render PDFs (#118)."""
    from app.platform.printing.fallback import pdf_or_page

    page, paper = await document(db, sale_id, lang)
    content, media, ext = await pdf_or_page(page)
    return content, media, ext, paper
