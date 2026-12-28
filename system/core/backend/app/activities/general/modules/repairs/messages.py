"""Repairs: the messages the team sends a customer about a ticket, in Arabic and in English.

A person sends them: the screen opens WhatsApp with the text written. (Sending by itself, on the
stages marked `notify`, is PLAN M3-10; it uses these same texts.)
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import prices as P
from app.activities.general.modules.repairs.models import RepairTicket
from app.activities.general.modules.repairs.service import closed, stages_of
from app.core.language import customer_lang
from app.framework import stages as S
from app.framework import tracking
from app.platform.messaging import consent
from app.platform.settings import countries
from app.platform.settings.countries import money
from app.platform.settings.countries.phone import wa_digits
from app.platform.settings.shop_name import shop_of


def lang_of(ticket: RepairTicket) -> str:
    return customer_lang(ticket.customer_name) or "ar"


def _sentence(text: str) -> str:
    return text if text[-1] in ".!?؟" else f"{text}."


def suggested(stages: list[dict], stage: str) -> tuple[str, dict | None]:
    """The message that fits a ticket at `stage`, and that stage as the customer reads it. A stage the
    customer doesn't see counts as the one they last saw, so a message never names it."""
    shown = S.for_customer(stages, stage)
    if shown is None or (S.by_id(stages, shown["id"]) or {}).get("kind") == "cancelled":
        return "general", None
    if shown["id"] == stages[0]["id"]:
        return "received", shown
    return (shown["id"] if shown["id"] in ("ready", "delivered") else "update"), shown


def ask(ticket: RepairTicket, shop: str, price, link: str | None, lang: str) -> str:
    """The price the customer is asked to approve: the exact amount, and what it covers."""
    name, device, code = ticket.customer_name.strip(), ticket.device_label.strip(), ticket.tracking_code
    amount, note = money.format(price.amount, lang, price.currency), (price.note or "").strip()
    if lang == "ar":
        return (f"أهلاً {name}{f'، معاك {shop}' if shop else ''}. تكلفة إصلاح جهازك {device} (كود {code}): {_sentence(amount)}"
                f"{' ' + _sentence(note) if note else ''} موافق نبدأ؟ رد علينا هنا"
                + (f"، أو وافق من الموقع بالكود ورقم تليفونك: {link}" if link else "."))
    return (f"Hello {name}{f', this is {shop}' if shop else ''}. The repair of your device {device} (code {code}) costs "
            f"{_sentence(amount)}{' ' + _sentence(note) if note else ''} Shall we start? Reply here"
            + (f", or approve it on our site with the code and your phone number: {link}" if link else "."))


def write(kind: str, ticket: RepairTicket, shop: str, stage: dict | None, link: str | None, lang: str) -> str:
    name, device, code = ticket.customer_name.strip(), ticket.device_label.strip(), ticket.tracking_code
    note = (ticket.public_note or "").strip()
    if lang == "ar":
        hi = f"أهلاً {name}{f'، معاك {shop}' if shop else ''}."
        follow = f" تابعه من هنا بالكود ورقم تليفونك: {link}" if link else ""
        return {
            "received": f"{hi} استلمنا جهازك {device}، وكود التذكرة {code}.{follow}",
            "update": f"{hi} جهازك {device} (كود {code}) دلوقتي: {_sentence((stage or {}).get('name') or '-')}"
                      f"{' ' + _sentence(note) if note else ''}{follow}",
            "ready": f"{hi} جهازك {device} (كود {code}) جاهز، تقدر تيجي تستلمه.",
            "delivered": f"{hi} جهازك {device} (كود {code}) اتسلّم. شكراً إنك اخترتنا، ولو احتجت أي حاجة كلمنا هنا.",
            "general": f"{hi} بخصوص جهازك {device} (كود {code}).",
        }[kind]
    hi = f"Hello {name}{f', this is {shop}' if shop else ''}."
    follow = f" Follow it here with the code and your phone number: {link}" if link else ""
    named = (stage or {}).get("name_en") or (stage or {}).get("name") or "-"
    return {
        "received": f"{hi} We received your device {device}. Your ticket code is {code}.{follow}",
        "update": f"{hi} Your device {device} (code {code}) is now: {_sentence(named)}"
                  f"{' ' + _sentence(note) if note else ''}{follow}",
        "ready": f"{hi} Your device {device} (code {code}) is ready. You can come and pick it up.",
        "delivered": f"{hi} Your device {device} (code {code}) has been handed over. Thank you for choosing us. "
                     "If you need anything, message us here.",
        "general": f"{hi} About your device {device} (code {code}).",
    }[kind]


async def ticket_messages(db: AsyncSession, ticket: RepairTicket) -> dict:
    stages = await stages_of(db)
    kind, stage = suggested(stages, ticket.stage)
    price = (await P.current(db, ticket.tenant_id, [ticket.id])).get(ticket.id)
    asked = price is not None and P.state(price) == P.ASKED and not closed(ticket, stages)
    shop = {lang: (await shop_of(db, lang))["name"] for lang in ("ar", "en")}
    links = {lang: await tracking.page_url(db, lang) for lang in ("ar", "en")}
    # A message about a stage the ticket hasn't reached is never offered.
    kinds = dict.fromkeys((kind, *([] if kind == "general" else ["received"]), "general"))
    items = [{"id": k, "text": write(k, ticket, shop["ar"], stage, links["ar"], "ar"),
              "text_en": write(k, ticket, shop["en"], stage, links["en"], "en")} for k in kinds]
    if asked:
        kind = "price"
        items.insert(0, {"id": kind, "text": ask(ticket, shop["ar"], price, links["ar"], "ar"),
                         "text_en": ask(ticket, shop["en"], price, links["en"], "en")})
    number = wa_digits(ticket.customer_phone, await countries.workspace_country(db))
    return {
        "whatsapp": number if number and 8 <= len(number) <= 15 else None, "lang": lang_of(ticket), "suggested": kind,
        "items": items, "consent": (await consent.of(db, [ticket.customer_phone])).get(ticket.customer_phone),
    }
