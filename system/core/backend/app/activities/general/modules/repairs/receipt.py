"""Repairs: a ticket's receipt, from the shared parts of a sheet and of a roll (platform/printing/sheet.py and
receipt.py), in Arabic or English. It follows the ticket: the intake receipt, the paper a customer leaves with when
their device stays, then, once it is handed over, the handover receipt they leave with.

The intake receipt says what was taken in: the ticket's code, the customer, the device with the activity's fields
(its condition, what came with it), the fault and any money taken before an invoice, then the shop's own conditions and where to follow
the ticket, if the shop has a page for it. A sensitive field (the device's password) is never printed,
whoever prints. A sheet of A4 is two copies to cut apart, the customer's and the shop's, each signed by the
other; A5 and the rolls are one copy that both sign.

The handover receipt is on the same paper: the day it was handed over, what was done and its price, or how the ticket
ended when it wasn't repaired and what the inspection cost, if the shop charged for it. The amount is the invoice's once
there is one, and the last day its warranty covers when it was given one. It never says the price was paid.
"""
from __future__ import annotations

import json
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import parts, prices, warranty
from app.activities.general.modules.repairs.messages import lang_of
from app.activities.general.modules.repairs.models import RepairTicket
from app.activities.general.modules.repairs.schemas import ReceiptSettings
from app.activities.general.modules.repairs.service import RECORD, fields_of, stages_of
from app.framework import stages as S
from app.framework import tracking
from app.platform.printing import receipt as roll
from app.platform.printing import sheet
from app.platform.printing.barcodes import qr
from app.platform.printing.roll import roll_width, set_roll_width
from app.platform.printing.sheet import Html, code, h
from app.platform.settings import countries
from app.platform.settings.branding import upsert_setting
from app.platform.settings.countries import money
from app.platform.settings.models import StoreSetting
from app.platform.tenancy.context import bound_tenant_id

SETTING_KEY = "repairs.receipt"
WORDS = {
    "title": ("استلام جهاز", "Device received"),
    "handed_over": ("تسليم جهاز", "Device handed over"),
    # Its one name: the tracking page, the band that leads there and the messages say it too.
    "code": ("كود التتبع", "Tracking code"),
    "customer": ("العميل", "Customer"),
    "device": ("الجهاز", "Device"),
    "fault": ("العطل", "Fault"),
    "done": ("اللي اتعمل", "What was done"),
    "price": ("السعر", "Price"),
    "inspection": ("الكشف", "Inspection"),
    "ended": ("النتيجة", "Outcome"),
    "held": ("مدفوع قبل الفاتورة", "Paid before the invoice"),
    "track": ("تابع جهازك بالكود ورقم تليفونك على", "Follow your device with the code and your phone number at"),
    "track_short": ("تابع جهازك:", "Follow your device:"),
    "customer_copy": ("نسخة العميل", "Customer’s copy"),
    "shop_copy": ("نسخة المحل", "Shop’s copy"),
    "customer_sign": ("توقيع العميل", "Customer’s signature"),
    "collected_sign": ("توقيع العميل بالاستلام", "Customer’s signature on collection"),
    "shop_sign": ("توقيع المحل", "Shop’s signature"),
    "cut": ("قص هنا", "Cut here"),
    "cancelled": ("ملغاة", "CANCELLED"),
    "sample": ("نموذج، مش إيصال", "SAMPLE, not a receipt"),
    "yes": ("أيوه", "Yes"),
}
SHEETS = ("A5", "A4")
WIDE = 60  # letters of a fact that takes the whole width of an A4 copy

_SHEET = """.copies{background:#fff;margin:5mm auto}
.top{padding-bottom:4mm;border-width:.9mm}.brand img{max-height:11mm;margin-bottom:2mm}.wordmark{font-size:18pt}.doc h1{font-size:21pt}
.ticket{display:flex;justify-content:space-between;align-items:center;padding:4mm 0}.ticket span{font-size:9pt;color:#4d4d4d}
.ticket b{display:block;font-size:22pt;font-weight:700;line-height:1.35}.ticket p{font-size:9.5pt}.link{overflow-wrap:anywhere}.qr{display:block;flex:none;margin-START:8mm}
.facts{border-top:.45mm solid #111}.facts>div{display:flex;align-items:baseline;padding:1.5mm 0;border-bottom:.2mm solid #c9c9c9;break-inside:avoid}
.facts dt{flex:none;color:#4d4d4d;font-size:9.5pt;line-height:1.35}.facts dd{flex:1;min-width:0;font-weight:600;white-space:pre-line;overflow-wrap:anywhere}
.terms{font-size:9.5pt;white-space:pre-line;overflow-wrap:anywhere}
.cover{margin-top:3.5mm;padding:1.8mm 3mm;border:.4mm solid #111;text-align:center;break-inside:avoid}.cover b{display:block}.cover span{font-size:9pt;color:#4d4d4d}
.sign{border-top:.3mm solid #111;padding-top:1.5mm;text-align:center;font-size:9.5pt}
@media print{html{background:#fff}.copies{margin:0}}
"""
_A5 = """@page{size:A5;margin:10mm}
@media screen{.copies{width:148mm;padding:10mm}}
.brand{max-width:78mm}.facts>div{padding:1.1mm 0}.facts dt{width:38mm;padding-END:3mm}.terms{margin-top:4mm}
.signs{display:flex;justify-content:space-between;break-inside:avoid;padding-top:12mm}.sign{width:54mm}
"""
# Two copies on one page once the page's script saw that they fit it, if need be with the words set closer; a page
# for each, or more, when the shop's conditions are too long for that.
_A4 = """@page{size:A4;margin:13mm 15mm}
@page one{size:A4;margin:0}
@media screen{.copies{width:210mm;padding:13mm 15mm}}
.cut+.copy{break-before:page;margin-top:14mm}.cut{display:none}
.facts{display:grid;grid-template-columns:1fr 1fr;column-gap:10mm;grid-auto-flow:row dense}.facts .wide{grid-column:1/-1}.facts dt{width:27mm;padding-END:3mm}
.agree{display:flex;justify-content:space-between;align-items:flex-end;padding-top:4mm}.terms{flex:1;padding-END:12mm}.sign{width:50mm;margin-START:auto;margin-top:9mm;flex:none}
.one .copies{page:one;width:210mm;height:296mm;padding:0}
.one .copy{height:148mm;padding:9mm 15mm 7mm;display:flex;flex-direction:column}.one .cut+.copy{break-before:auto;margin:0}.one .copy>*{flex:none}.one .agree{margin-top:auto}
.one .cut{display:block;height:0;border-top:.3mm dashed #888;text-align:center}
.one .cut span{position:relative;top:-3mm;background:#fff;padding:0 3mm;font-size:8.5pt;color:#4d4d4d}
.tight .copy{padding-top:7mm}.tight .top{padding-bottom:2.5mm}.tight .ticket{padding:3mm 0}.tight .facts>div{padding:.8mm 0}.tight .terms{font-size:8pt;line-height:1.45}.tight .agree{padding-top:2.5mm}
"""
_FIT = """["one","one tight",""].some(function(how){document.documentElement.className=how;
return !how||[].every.call(document.querySelectorAll(".copy"),function(c){
return c.lastElementChild.getBoundingClientRect().bottom<=c.getBoundingClientRect().bottom-25})});"""
_LOOK = "html{background:#fff}.copies{margin:0}"  # a sample fills its frame, as the paper it stands for
_ROLL = """.track{border:solid #000;border-width:.5mm 0;text-align:center;margin:2mm 0;padding:1.5mm 0}
.track b{display:block;font-size:19pt;font-weight:700;line-height:1.35}
.facts>div{padding:1mm 0}.facts dt{font-size:9pt}.facts dd{font-weight:600;white-space:pre-line}
.cover{border:.4mm solid #000;margin-top:2.5mm;padding:1.5mm;text-align:center}.cover b{display:block}.cover span{font-size:9pt}
.terms{border-top:.3mm solid #000;margin-top:2mm;padding-top:2mm;font-size:9pt;white-space:pre-line}
.signs{display:flex;justify-content:space-between}.sign{width:47%;border-top:.3mm solid #000;padding-top:1.5mm;margin-top:13mm;text-align:center;font-size:9pt}
"""
_ROLL_58 = ".track b{font-size:15pt}.facts dt,.terms,.sign{font-size:8.5pt}"


def _sample_fit(terms: str) -> str:
    """What _FIT sees in the browser, for a sample, which runs no script: a line of an A4 copy's conditions
    holds some 85 letters, and the copies share a page up to 8 lines, or 14 set closer."""
    lines = sum(-(-len(line) // 85) or 1 for line in terms.split("\n"))
    return "one" if lines <= 8 else "one tight" if lines <= 14 else ""


async def settings_of(db: AsyncSession) -> ReceiptSettings:
    """The receipt's settings. A sheet of paper is the receipt's own choice; a roll is the one every
    receipt of the shop prints on, and its width is the till's (stored here as "roll", and before that
    as a width of its own, which no longer counts)."""
    stored = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == bound_tenant_id(), StoreSetting.key == SETTING_KEY))
    own = json.loads(stored) if stored else {}
    if own.get("paper") not in SHEETS:
        own["paper"] = await roll_width(db)
    return ReceiptSettings(**own)


async def save_settings(db: AsyncSession, data: ReceiptSettings) -> ReceiptSettings:
    clean = ReceiptSettings(terms=data.terms.strip(), terms_en=data.terms_en.strip(), paper=data.paper)
    if clean.paper not in SHEETS:
        await set_roll_width(db, clean.paper)
    await upsert_setting(db, SETTING_KEY, json.dumps(
        {**clean.model_dump(), "paper": clean.paper if clean.paper in SHEETS else "roll"}, ensure_ascii=False))
    await db.commit()
    return clean


def _named(option_or_field: dict, en: bool) -> str:
    return (en and option_or_field.get("label_en")) or option_or_field.get("label") or ""


def field_text(field: dict, value, en: bool) -> str:
    """A field's value as the receipt prints it; "" prints no line."""
    if value in (None, "", [], False):
        return ""
    if value is True:
        return WORDS["yes"][en]
    names = {o["value"]: _named(o, en) for o in field.get("options") or [] if isinstance(o, dict)}
    if isinstance(value, list):
        return (", " if en else "، ").join(names.get(v) or str(v) for v in value)
    if field["type"] == "date":
        try:
            return date.fromisoformat(str(value)).strftime("%d/%m/%Y")
        except ValueError:
            return str(value)
    return names.get(value) or str(value)


async def _handover(db: AsyncSession, ticket: RepairTicket, lang: str) -> tuple[datetime | None, list[tuple[str, str]], bool] | None:
    """When the device was handed over, what came of it, and whether it was repaired; None while the shop has it. The day is
    the move's own (a later note doesn't change it), and None for a ticket from before moves were recorded."""
    en, stages = lang == "en", await stages_of(db)
    stage = S.by_id(stages, ticket.stage)
    if stage is None or stage["kind"] != "done":
        return None
    at = await db.scalar(select(S.StageEvent.created_at).where(
        S.StageEvent.tenant_id == bound_tenant_id(), S.StageEvent.record == RECORD, S.StageEvent.record_id == ticket.id,
        S.StageEvent.to_stage == ticket.stage).order_by(S.StageEvent.created_at.desc()).limit(1))
    # The ladder ends at its first closed stage; any other says in its name how it went («تم التسليم دون إصلاح»).
    repaired = stage is next(s for s in stages if s["kind"] == "done")
    price = (await prices.current(db, bound_tenant_id(), [ticket.id])).get(ticket.id)
    for_inspection = price is not None and price.purpose == prices.INSPECTION
    invoice = await parts.invoice_of(db, ticket)
    cost = None  # what the customer was charged: nothing, on a free invoice
    if invoice is not None:
        cost = invoice.net_total - (invoice.returns_total or 0) or None
    elif price is not None and price.decision != "declined" and (repaired or for_inspection):  # a repair that never happened costs nothing
        cost = price.amount
    charged = [(WORDS["inspection" if for_inspection else "price"][en], money.format(cost, lang, price.currency))] if cost and price else []
    if not repaired:
        shown = S.for_customer(stages, ticket.stage) or stage
        return at, [(WORDS["ended"][en], (en and shown["name_en"]) or shown["name"]), *charged], False
    if price is None or price.decision == "declined":
        return at, charged, price is None
    return at, [(WORDS["done"][en], price.note or ""), *charged], True


async def _held(db: AsyncSession, ticket: RepairTicket, lang: str) -> list[tuple[str, str]]:
    """What the customer paid before the invoice and the shop still holds, for the paper they leave the device with."""
    total = (await parts.held_of(db, ticket)).total
    if not total:
        return []
    price = (await prices.current(db, bound_tenant_id(), [ticket.id])).get(ticket.id)
    currency = price.currency if price else money.default_currency(await countries.workspace_country(db))
    return [(WORDS["held"][lang == "en"], money.format(total, lang, currency))]


def _facts(ticket: RepairTicket, fields: list[dict], en: bool, outcome: list[tuple[str, str]] | None = None,
           held: list[tuple[str, str]] | None = None) -> Html:
    """The customer, the device, the fault, then the activity's own fields, less those the device's name already says. Once
    it is handed over, only the fields that tell it from another device (its serial), then what came of it."""
    if outcome is not None:
        fields = [f for f in fields if f.get("searchable")]
    device = ticket.device_label.strip()
    known = {w.casefold() for w in device.split()}
    own = [(_named(f, en), field_text(f, (ticket.extra or {}).get(f["key"]), en).strip()) for f in fields
           if not f["sensitive"] and f["type"] not in ("reference", "structured")]
    rows = [(WORDS["customer"][en], Html(" · ".join([f"<bdi>{h(ticket.customer_name.strip())}</bdi>"] + ([code(ticket.customer_phone)] if ticket.customer_phone else [])))),
            (WORDS["device"][en], device), (WORDS["fault"][en], ticket.fault.strip()),
            *((label, said) for label, said in own if not {w.casefold() for w in said.split()} <= known), *(outcome or held or [])]
    drawn = []
    for label, said in rows:
        if not said:
            continue
        wide = not isinstance(said, Html) and (len(said) > WIDE or "\n" in said)
        drawn.append(f'<div{" class=wide" if wide else ""}><dt>{h(label)}</dt><dd>{said if isinstance(said, Html) else f"<bdi>{h(said)}</bdi>"}</dd></div>')
    return Html(f'<dl class="facts">{"".join(drawn)}</dl>')


async def sample(db: AsyncSession, own: ReceiptSettings, lang: str) -> str:
    """The receipt with these settings, saved or not, for a made-up customer and device: to look at."""
    en = lang == "en"
    ticket = RepairTicket(tracking_code="MNT-7K3Q9X2M", customer_name="Hossam Adel" if en else "حسام عادل", customer_phone="01000000000",
                          device_label="HP ProBook 450", fault="The screen stays dark" if en else "الشاشة مش بتنوّر", created_at=datetime.now(UTC))
    return await receipt_html(db, ticket, lang, sample_of=own)


async def receipt_html(db: AsyncSession, ticket: RepairTicket, lang: str | None = None, *, sample_of: ReceiptSettings | None = None) -> str:
    """`sample_of`: only to look at, with those settings; it says so, and runs no script."""
    lang = lang or lang_of(ticket)
    en = lang == "en"

    def w(key: str) -> str:
        return h(WORDS[key][en])

    own = sample_of or await settings_of(db)
    rolled = own.paper not in SHEETS
    shop = await sheet.shop_on_paper(db, lang, black=rolled)
    zone = ZoneInfo(await countries.workspace_time_zone(db))
    over = None if sample_of else await _handover(db, ticket, lang)
    at, outcome, repaired = over or (ticket.created_at, None, True)
    title, number, customer_sign = WORDS["handed_over" if over else "title"][en], ticket.tracking_code, "collected_sign" if over else "customer_sign"
    void = WORDS["sample"][en] if sample_of else WORDS["cancelled"][en] if ticket.cancelled_at else ""
    facts = _facts(ticket, await fields_of(db), en, outcome, None if sample_of or over else await _held(db, ticket, lang))
    # The shop's conditions speak of a repair («ضمان التصليح…»): not on the paper of a device that had none.
    said = ((en and own.terms_en) or own.terms) if repaired else ""
    terms = f'<p class="terms" dir="auto">{h(said)}</p>' if said else ""
    until = ticket.warranty_until if over else None
    cover = f'<p class="cover"><b>{h(warranty.on_paper(until, lang))}</b><span>{h(warranty.length(ticket.warranty_days, lang))}</span></p>' if until else ""
    link = None if over else await tracking.page_url(db, lang)  # nothing left to follow
    page = f'<bdi class="link" dir="ltr">{h(link.removeprefix("https://"))}</bdi>' if link else ""
    label = f"<span>{w('code')}</span><b>{code(number)}</b>"
    signs = f'<div class="signs"><p class="sign">{w(customer_sign)}</p><p class="sign">{w("shop_sign")}</p></div>'

    if rolled:
        follow = f'<footer>{qr(link, 26)}<p>{w("track_short")} {page}</p></footer>' if link else ""
        others = Html(" · ".join(f"{h(who)} {code(phone)}".strip() for who, phone in shop.contacts if phone != shop.phone))
        return roll.page(shop, title, number, roll.heading(shop, others), roll.about(title, "", (roll.moment(at, lang, zone) if at else "",), void),
                         f'<div class="track">{label}</div>', facts, cover, terms, signs, follow,
                         width=own.paper, dialog=not sample_of, css=_ROLL + (_ROLL_58 if own.paper == "58mm" else ""))

    def top(whose: str = "") -> Html:
        return sheet.heading(shop, title, under=(sheet.moment(at, lang, zone) if at else "", whose), void=void)

    follow = f"<p>{w('track')} {page}</p>" if link else ""
    ticket_of_customer = f'<div class="ticket"><div>{label}{follow}</div>{qr(link, 22) if link else ""}</div>'
    if own.paper == "A5":
        body, css, fit = f"{top()}{ticket_of_customer}{facts}{cover}{terms}{signs}", _A5, ""
    else:
        def agree(sign: str) -> str:
            return f'<div class="agree">{terms}<p class="sign">{w(sign)}</p></div>'

        body = (f'<section class="copy">{top(WORDS["customer_copy"][en])}{ticket_of_customer}{facts}{cover}{agree("shop_sign")}</section>'
                f'<div class="cut"><span>{w("cut")}</span></div>'
                f'<section class="copy">{top(WORDS["shop_copy"][en])}<div class="ticket"><div>{label}</div></div>{facts}{cover}{agree(customer_sign)}</section>')
        css, fit = _A4, _FIT
    copies = f'<main class="copies">{body}</main>'
    return sheet.shell(shop, f"{title} {number}", sheet.style(shop, sheet.BASE + _SHEET + css + (_LOOK if sample_of else "")),
                       f'<div class="{_sample_fit(said)}">{copies}</div>' if sample_of else copies + sheet.when_ready(fit))
