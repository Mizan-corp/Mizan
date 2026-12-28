"""Repairs: the intake receipt, the paper a customer leaves with when their device stays.

It says what was taken in: the ticket's code, the customer, the device with the activity's fields
(its condition, what came with it) and the fault, then the shop's own conditions and where to follow
the ticket, if the shop has a page for it. A sensitive field (the device's password) is never printed,
whoever prints. Black on white: it is read off a receipt roll.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs.messages import lang_of
from app.activities.general.modules.repairs.models import RepairTicket
from app.activities.general.modules.repairs.schemas import ReceiptSettings
from app.activities.general.modules.repairs.service import fields_of
from app.framework import tracking
from app.platform.printing.roll import PRINTED, roll_page, roll_width, set_roll_width, sheet_page
from app.platform.printing.routes import h
from app.platform.settings import countries
from app.platform.settings.branding import upsert_setting
from app.platform.settings.models import StoreSetting
from app.platform.settings.shop_name import shop_of
from app.platform.tenancy.context import bound_tenant_id

SETTING_KEY = "repairs.receipt"
WORDS = {
    "title": ("إيصال استلام جهاز", "Device intake receipt"),
    "code": ("كود التذكرة", "Ticket code"),
    "date": ("تاريخ الاستلام", "Received on"),
    "customer": ("العميل", "Customer"),
    "phone": ("رقم التليفون", "Phone number"),
    "device": ("الجهاز", "Device"),
    "fault": ("العطل", "Fault"),
    "terms": ("شروط الاستلام", "Conditions"),
    "track": ("تابع جهازك بالكود ورقم تليفونك", "Follow your device with the code and your phone number"),
    "customer_sign": ("توقيع العميل", "Customer’s signature"),
    "shop_sign": ("توقيع المحل", "Shop’s signature"),
    "cancelled": ("التذكرة دي اتلغت", "This ticket was cancelled"),
    "yes": ("أيوه", "Yes"),
}
# The printed width and text size on each paper; a roll's page and its length are printing/roll.py's.
PAPERS = {
    "80mm": f"body{{width:{PRINTED['80mm']}mm}}",
    "58mm": f"body{{width:{PRINTED['58mm']}mm;font-size:11px}}.code{{font-size:17px}}",
    "A5": "body{max-width:128mm}",
    "A4": "body{max-width:180mm;font-size:14px}",
}
SHEETS = {"A5": 10, "A4": 15}  # their margins, in millimetres
CSS = """*{box-sizing:border-box;margin:0;padding:0}
body{margin:0 auto;padding:2mm 0 5mm;background:#fff;color:#000;font:13px/1.6 'Cairo','Segoe UI',Tahoma,sans-serif}
header{text-align:center;border-bottom:2px solid #000;padding-bottom:8px}
header img{max-width:44px;max-height:44px}
.shop{font-size:1.25em;font-weight:800}
h1{font-size:1.1em;margin-top:6px}
.code{text-align:center;font-size:22px;font-weight:800;letter-spacing:1px;border:2px solid #000;margin:8px 0;padding:4px}
.code small{display:block;font-size:11px;font-weight:400;letter-spacing:0}
dl>div{display:flex;gap:8px;border-bottom:1px dotted #777;padding:3px 0;break-inside:avoid}
dt{flex:0 0 38%}dd{flex:1;font-weight:700;overflow-wrap:anywhere;white-space:pre-line}
section{margin-top:10px;break-inside:avoid}
h2{font-size:1em}
.text{white-space:pre-line;overflow-wrap:anywhere}
.link{overflow-wrap:anywhere;font-weight:700}
.signs{display:flex;gap:16px;margin-top:34px}
.signs div{flex:1;border-top:1px solid #000;text-align:center;padding-top:4px}
.void{border:2px solid #000;text-align:center;font-weight:800;margin-top:8px;padding:4px}
"""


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


def _rows(pairs) -> str:
    return "".join(f'<div><dt>{h(label)}</dt><dd><bdi>{h(value)}</bdi></dd></div>' for label, value in pairs if value)


async def receipt_html(db: AsyncSession, ticket: RepairTicket, lang: str | None = None) -> str:
    lang = lang or lang_of(ticket)
    en = lang == "en"

    def w(key: str) -> str:
        return h(WORDS[key][en])

    store = await shop_of(db, lang)
    own = await settings_of(db)
    zone = ZoneInfo(await countries.workspace_time_zone(db))
    taken: datetime = ticket.created_at.astimezone(zone)
    described = [(_named(f, en), field_text(f, (ticket.extra or {}).get(f["key"]), en)) for f in await fields_of(db)
                 if not f["sensitive"] and f["type"] not in ("reference", "structured")]
    terms = (en and own.terms_en) or own.terms
    link = await tracking.page_url(db, lang)
    logo = f'<img src="{h(store["logo_url"])}" alt="">' if store["logo_url"] else ""
    phones = [store["phone"], *(c.get("phone") if isinstance(c, dict) else c for c in store["contacts"])]
    contact = " · ".join(dict.fromkeys(str(x) for x in (store["address"], *phones) if x))
    return f"""<!DOCTYPE html><html lang="{lang}" dir="{'ltr' if en else 'rtl'}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{w('title')} {h(ticket.tracking_code)}</title>
{sheet_page(own.paper, SHEETS[own.paper]) if own.paper in SHEETS else roll_page(own.paper)}
<style>{CSS}{PAPERS[own.paper]}</style></head><body>
<header>{logo}<div class="shop" dir="auto">{h(store['name'])}</div>{f'<div dir="auto">{h(contact)}</div>' if contact else ''}<h1>{w('title')}</h1></header>
{f'<p class="void">{w("cancelled")}</p>' if ticket.cancelled_at else ''}
<p class="code"><small>{w('code')}</small><bdi dir="ltr">{h(ticket.tracking_code)}</bdi></p>
<dl>{_rows([(WORDS['date'][en], taken.strftime('%d/%m/%Y %H:%M')), (WORDS['customer'][en], ticket.customer_name),
            (WORDS['phone'][en], ticket.customer_phone), (WORDS['device'][en], ticket.device_label), *described,
            (WORDS['fault'][en], ticket.fault.strip())])}</dl>
{f'<section><h2>{w("terms")}</h2><p class="text" dir="auto">{h(terms)}</p></section>' if terms else ''}
{f'<section><h2>{w("track")}</h2><p class="link"><bdi dir="ltr">{h(link.removeprefix("https://"))}</bdi></p></section>' if link else ''}
<div class="signs"><div>{w('customer_sign')}</div><div>{w('shop_sign')}</div></div>
</body></html>"""
