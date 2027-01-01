"""Repairs: the messages the shop sends a customer about a ticket, in Arabic and in English
(framework/messages.py). The ticket's screens and the queue both take them from here."""
from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import branch as B
from app.activities.general.modules.repairs import parts
from app.activities.general.modules.repairs import prices as P
from app.activities.general.modules.repairs.models import RepairTicket
from app.activities.general.modules.repairs.service import RECORD, closed, stages_of
from app.core.language import customer_lang
from app.framework import stages as S
from app.framework import tracking
from app.framework.messages import LANGS, Message, Messages, Ready
from app.platform.settings.countries import money
from app.platform.settings.shop_name import shop_of
from app.platform.tenancy.context import bound_tenant_id

_AR, _EN = "أهلاً {customer}[، معاك {shop}].", "Hello {customer}[, this is {shop}]."
_HIS, _ITS = "جهازك {device} (كود {code})", "Your device {device} (code {code})"
_FOLLOW = "[ تابعه من هنا بالكود ورقم تليفونك: {link}]"
_FOLLOW_EN = "[ Follow it here with the code and your phone number: {link}]"
WORDS = (
    Message("repair.received", "استلمنا الجهاز", "We received it",
            f"{_AR} استلمنا جهازك {{device}}، وكود التتبع {{code}}.{_FOLLOW}",
            f"{_EN} We received your device {{device}}. Your tracking code is {{code}}.{_FOLLOW_EN}", on=False, version=2),
    Message("repair.price", "موافقته على السعر", "Approve the price",
            f"{_AR} تكلفة إصلاح {_HIS}: {{amount}}[ {{inspection}}][ {{covers}}] موافق نبدأ؟ رد علينا هنا."
            "[ أو وافق من الموقع بالكود ورقم تليفونك: {link}]",
            f"{_EN} The repair of your device {{device}} (code {{code}}) costs {{amount}}[ {{inspection}}][ {{covers}}] Shall we start? Reply here."
            "[ Or approve it on our site with the code and your phone number: {link}]", on=True, lasts=timedelta(days=7), version=2),
    Message("repair.inspection", "موافقته على سعر الكشف", "Approve the inspection price",
            f"{_AR} تكلفة الكشف على {_HIS}: {{amount}}[ {{covers}}] موافق؟ رد علينا هنا."
            "[ أو وافق من الموقع بالكود ورقم تليفونك: {link}]",
            f"{_EN} The inspection of your device {{device}} (code {{code}}) costs {{amount}}[ {{covers}}] Do you agree? Reply here."
            "[ Or approve it on our site with the code and your phone number: {link}]", on=True, lasts=timedelta(days=7)),
    Message("repair.inspection_agreed", "وافق على سعر الكشف", "Agreed to the inspection price",
            f"{_AR} بخصوص {_HIS}، وافقت على تكلفة الكشف: {{amount}}{_FOLLOW}",
            f"{_EN} About your device {{device}} (code {{code}}), you agreed to the inspection cost: {{amount}}{_FOLLOW_EN}"),
    Message("repair.declined", "رفض السعر", "Declined the price",
            f"{_AR} بخصوص {_HIS}، سجّلنا إنك مش موافق على السعر: {{amount}}[ {{note}}] مش هنصلّحه إلا لو وافقت. عايز تستلمه أو غيّرت رأيك؟ رد علينا هنا.",
            f"{_EN} About your device {{device}} (code {{code}}), we noted that you declined the price: {{amount}}[ {{note}}] We won’t repair it unless you agree. "
            "To collect it, or if you change your mind, reply here."),
    Message("repair.update", "وصل لفين", "Where it is now",
            f"{_AR} {_HIS} دلوقتي: {{stage}}[ {{note}}]{_FOLLOW}", f"{_EN} {_ITS} is now: {{stage}}[ {{note}}]{_FOLLOW_EN}"),
    Message("repair.ready", "الجهاز جاهز", "Device is ready",
            f"{_AR} {_HIS} جاهز، تقدر تيجي تستلمه[ من {{branch}}].[ العنوان: {{address}}.][ تليفون الفرع: {{branch_phone}}.][ {{account}}]",
            f"{_EN} {_ITS} is ready. You can come and pick it up[ from {{branch}}].[ Address: {{address}}.][ The branch’s phone: {{branch_phone}}.][ {{account}}]",
            on=True, lasts=timedelta(days=7), version=3),
    Message("repair.delivered", "شكراً بعد التسليم", "Thanks, after handover",
            f"{_AR} {_HIS} اتسلّم. شكراً إنك اخترتنا، ولو احتجت أي حاجة كلمنا هنا.",
            f"{_EN} {_ITS} has been handed over. Thank you for choosing us. If you need anything, message us here."),
    Message("repair.general", "رسالة عامة", "General message", f"{_AR} بخصوص {_HIS}.",
            f"{_EN} About your device {{device}} (code {{code}})."),
)


def lang_of(ticket: RepairTicket) -> str:
    return customer_lang(ticket.customer_name) or "ar"


def _sentence(text: str) -> str:
    return text if text[-1] in ".!?؟" else f"{text}."


def _with_inspection(price, lang: str) -> str | None:
    """What a repair's price says of the inspection its customer had agreed to: how much of it that is, or that it is no more
    to pay."""
    if price is None or price.inspection_amount is None:
        return None
    if not price.inspection_amount:
        return "The inspection isn’t charged on top." if lang == "en" else "ومش هتدفع الكشف فوقه."
    part = money.format(price.inspection_amount, lang, price.currency)
    return f"That includes {part} for the inspection." if lang == "en" else f"منهم {part} للكشف."


def suggested(stages: list[dict], stage: str) -> tuple[str, dict | None]:
    """The message that fits a ticket at `stage`, and that stage as the customer reads it. A stage the
    customer doesn't see counts as the one they last saw, so a message never names it."""
    shown = S.for_customer(stages, stage)
    if shown is None or (S.by_id(stages, shown["id"]) or {}).get("kind") == "cancelled":
        return "repair.general", None
    if shown["id"] == stages[0]["id"]:
        return "repair.received", shown
    return f"repair.{shown['id'] if shown['id'] in ('ready', 'delivered') else 'update'}", shown


def _account(price, paid: Decimal | None, lang: str) -> str | None:
    """What is left of the price the customer agreed to, for one who paid some of it before the invoice."""
    if not paid or price is None or P.state(price) != "approved":
        return None
    def said(amount: Decimal) -> str:
        return money.format(amount, lang, price.currency)
    left = price.amount - paid
    if left > 0:
        return f"You’ve paid {said(paid)}. {said(left)} is left to pay." if lang == "en" else f"دفعت {said(paid)}، والباقي عليك {said(left)}."
    if left < 0:
        return f"We owe you {said(-left)}." if lang == "en" else f"ليك عندنا {said(-left)}."
    return "You’ve paid in full, so there is nothing left to pay." if lang == "en" else "دفعت المبلغ كله، ومفيش حاجة باقية عليك."


def values(ticket: RepairTicket, shop: str, stage: dict | None, price, link: str | None, lang: str,
           collect: dict[str, str], paid: Decimal | None = None) -> dict[str, str | None]:
    named = (lang == "en" and (stage or {}).get("name_en")) or (stage or {}).get("name") or "-"
    note, covers = (ticket.public_note or "").strip(), (price.note or "").strip() if price else ""
    return {
        "customer": ticket.customer_name.strip(), "shop": shop, "device": ticket.device_label.strip(),
        "code": ticket.tracking_code, "stage": _sentence(named), "note": note and _sentence(note), "link": link,
        # The exact amount the customer is asked to approve, and what it covers.
        "amount": _sentence(money.format(price.amount, lang, price.currency)) if price else None,
        "covers": covers and _sentence(covers), "inspection": _with_inspection(price, lang),
        # The branch to come to, in a shop of several (branch.py). A full stop follows each in the words.
        "branch": collect.get("name"), "address": collect.get("address", "").rstrip(". "), "branch_phone": collect.get("phone"),
        "account": _account(price, paid, lang)}


async def ready_of(db: AsyncSession, tickets: list[RepairTicket]) -> dict[uuid.UUID, Ready]:
    stages = await stages_of(db)
    prices = await P.current(db, bound_tenant_id(), [t.id for t in tickets])
    shop = {lang: (await shop_of(db, lang))["name"] for lang in LANGS}
    links = {lang: await tracking.page_url(db, lang) for lang in LANGS}
    named = await P.stage_ids(db) if any(p.purpose == P.INSPECTION for p in prices.values()) else {}
    collect = await B.to_collect(db)
    # A device sent to another branch after it was ready: the message is offered again, once for each time it was moved.
    moved = await B.moved_since_ready(db, RECORD, [t.id for t in tickets if suggested(stages, t.stage)[0] == "repair.ready"] if collect else [])

    paid = await parts.paid_so_far(db, [t.id for t in tickets if suggested(stages, t.stage)[0] == "repair.ready"])

    def one(ticket: RepairTicket) -> Ready:
        fits, stage = suggested(stages, ticket.stage)
        price = prices.get(ticket.id)
        if P.agreed_after_refusal(price, ticket.stage, named):
            fits = "repair.inspection_agreed"
        elif price is not None and P.state(price) == "declined" and fits != "repair.ready" and not closed(ticket, stages):
            fits = "repair.declined"  # wherever it stands: «we received your device» is no answer to a refusal
        asked = price is not None and P.state(price) == P.ASKED and not closed(ticket, stages)
        # A message about a stage the ticket hasn't reached is never offered.
        says = (*([f"repair.{'inspection' if price.purpose == P.INSPECTION else 'price'}"] if asked else []), fits, *([] if fits == "repair.general" else ["repair.received"]), "repair.general")
        return Ready(
            customer=ticket.customer_name, phone=ticket.customer_phone, lang=lang_of(ticket), ref=ticket.tracking_code,
            link=f"/repairs/tickets/{ticket.id}", says=tuple(dict.fromkeys(says)), about=str(price.id) if asked else moved.get(ticket.id, ""),
            values={lang: values(ticket, shop[lang], stage, price, links[lang], lang, collect.get(ticket.warehouse_id, {}), paid.get(ticket.id)) for lang in LANGS})

    return {t.id: one(t) for t in tickets}


async def _ready(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, Ready]:
    return await ready_of(db, list((await db.execute(select(RepairTicket).where(
        RepairTicket.tenant_id == bound_tenant_id(), RepairTicket.id.in_(ids)))).scalars()))


async def _open_to(db: AsyncSession, user, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    seen = await B.seen_by(db, user)
    return set(ids) if seen is None else set((await db.execute(select(RepairTicket.id).where(
        RepairTicket.tenant_id == bound_tenant_id(), RepairTicket.id.in_(ids), B.among(RepairTicket.warehouse_id, seen)))).scalars())


MESSAGES = Messages(
    record=RECORD, permission="repairs:view", messages=WORDS, ready=_ready, title="رسايل الصيانة", title_en="Repair messages",
    sample={"ar": {"customer": "أحمد فتحي", "device": "Samsung A54", "code": "R-1042", "amount": "850 ج.م.", "covers": "شامل قطع الغيار."},
            "en": {"customer": "Ahmed Fathy", "device": "Samsung A54", "code": "R-1042", "amount": "850 EGP.", "covers": "Parts included."}},
    open_to=_open_to)
