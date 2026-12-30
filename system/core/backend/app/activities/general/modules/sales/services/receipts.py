"""The till's receipt of a sale, its return or a quotation, on the workspace's roll, from the shared parts of
a receipt (platform/printing/receipt.py), in Arabic or English."""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.services import papers
from app.activities.general.modules.sales.services.papers import Paper, way
from app.framework.units import UNITS
from app.platform.printing import receipt as roll_parts
from app.platform.printing.roll import DEFAULT_WIDTH, WIDTHS, receipt_words, roll_width, said_in
from app.platform.printing.sheet import Html, Line, Shop, code, currency, h, shop_on_paper
from app.platform.printing.sheet import WORDS as SHEET_WORDS
from app.platform.settings.vat import line_tax, vat_settings
from app.platform.tenancy import clock


def page(p: Paper, shop: Shop, notes: tuple[str | None, str | None], width: str, *, dialog: bool = True) -> str:
    """`notes`: what the shop's receipts say above and below."""
    w = p.w
    title = w["receipt" if p.kind == "invoice" else p.kind]
    under = (Html(" · ".join(x for x in (roll_parts.moment(p.at, p.lang), f"<bdi>{h(p.seller)}</bdi>" if p.seller else "") if x)), p.branch,
             f"{w['customer']}: {p.customer}" if p.customer and not p.owed else "",
             Html(f"{h(w['original'])} {code(p.original)}") if p.original else "")

    above = [(w["less"], -(p.line_less + p.less)), (w["rounding"], -p.rounding), (w["delivery"], p.delivery)]
    above = [(name, value) for name, value in above if value]
    if above:
        above.insert(0, (w["gross"] if p.line_less or p.less else w["subtotal"], p.before))
    if p.tax is not None:
        above += [(w["net"], p.total - p.tax), (w["rate"].format(rate=p.rate) if p.rate else w["vat"], p.tax)]

    label, words = w["total"], p.closing(notes[1])
    after = [(way(w["how"], m, wallet), value) for m, value, wallet in p.ways]
    if p.kind == "return":
        words = ""
        after = [(way(w["refunded"], m, wallet), value) for m, value, wallet in p.ways]
        label, after = (after[0][0], []) if len(after) == 1 else (w["refund"], after)
    elif p.kind == "quotation":
        confirm = papers.quotation_words(p, shop)
        words = Html(f"<b>{h(confirm[0])}</b>\n{confirm[1]}") if confirm else ""
    owed = w["owed_by"].format(customer=p.customer) if p.customer else w["owed"]
    after += p.since + ([(owed, p.owed, True)] if p.owed else [])

    return roll_parts.page(
        shop, title, p.number, roll_parts.heading(shop, notes[0], tax_number=p.tax is not None),
        roll_parts.about(title, p.number, under, w[p.void] if p.void else ""),
        roll_parts.items(p.lines, p.lang), roll_parts.sums(shop, above, label, p.total, after),
        roll_parts.foot(words, p.number, width), width=width, dialog=dialog)


async def receipt(db: AsyncSession, sale_id: uuid.UUID, lang: str = "ar") -> str:
    p = await papers.read(db, sale_id, lang)
    return page(p, papers.at_branch(await shop_on_paper(db, p.lang, black=True), p), await receipt_words(db, p.lang), await roll_width(db))


SOLD = "<!--sold-->"  # where the till writes the sale
TEMPORARY = ("temporary", "temporary_void", "gross", "subtotal", "less", "rounding", "vat", "total", "how", "owed_by", "owed", "customer")


async def blank(db: AsyncSession, lang: str) -> dict:
    """The shop's receipt with no sale on it. The till keeps it, and fills it for a sale made without a connection
    (the frontend's pos/temporaryReceipt.ts writes the same parts as printing/receipt.py). Not an invoice, so
    it has no tax number."""
    width, shop = await roll_width(db), await shop_on_paper(db, lang, black=True)
    above, below = await receipt_words(db, lang)
    w = papers.WORDS[shop.lang]
    return {"lang": shop.lang, "width_mm": WIDTHS[width], "currency": currency(shop),
            # Read only by a till page opened before the units were in units.json; the till has its own copy of that file now.
            "units": {u: x["en"][1] for u, x in UNITS.items() if "en" in x} if shop.lang == "en" else {},
            "words": {**{k: w[k] for k in TEMPORARY}, "off": roll_parts.LESS[shop.lang], "am": SHEET_WORDS[shop.lang]["am"], "pm": SHEET_WORDS[shop.lang]["pm"]},
            "page": roll_parts.page(shop, w["temporary"], "", roll_parts.heading(shop, above), SOLD, roll_parts.foot(below, "", width),
                                    width=width, dialog=False)}


async def sample(db: AsyncSession, *, width: str, lang: str, notes: tuple[str | None, str | None], cashier: str) -> str:
    """The printer settings' preview and test print: this shop's own receipt, saved or not, with two made-up lines."""
    ar, vat = lang != "en", await vat_settings(db)
    lines = [Line(name="أرز مصري" if ar else "Egyptian rice", qty="1.25", unit="كجم" if ar else "kg", price="38"),
             Line(name="زيت عباد الشمس 800 مل" if ar else "Sunflower oil 800 ml", qty="3", price="90.20", less="15")]
    tax = line_tax("303.10", "standard", vat.registered, vat.prices_include_vat)
    total = Decimal(str(tax.gross))
    p = Paper(lang="ar" if ar else "en", kind="tax_invoice" if vat.registered else "invoice", number="INV-000000", at=clock.now(), seller=cashier,
              void="sample", lines=lines, before=Decimal("318.10"), line_less=Decimal("15"), total=total,
              tax=Decimal(str(tax.tax)) if vat.registered else None, ways=[("cash", total, None)])
    return page(p, await shop_on_paper(db, p.lang, black=True), tuple(said_in(p.lang, n) for n in notes),
                width if width in WIDTHS else DEFAULT_WIDTH, dialog=False)
