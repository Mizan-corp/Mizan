"""The kitchen's paper: what one station has to make, printed beside it (platform/printing/papers.py). It is written with the order, in one
transaction. A dish cancelled while it is being made gets a paper of its own."""
import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.restaurant.modules.restaurant.models import (
    RestaurantHallTable, RestaurantOrder, RestaurantOrderLine, RestaurantStation, RestaurantTicket, RestaurantTicketLine,
)
from app.activities.restaurant.modules.restaurant.services.words import Named, joined, named, title
from app.framework.loader import registry
from app.platform.auth.models.user import User
from app.platform.printing import receipt
from app.platform.printing.papers import Place, drop_waiting, send_paper, withdraw
from app.platform.printing.sheet import Html, h, quantity

ON_PAPER = ("paper", "both")
ADDED = {"ar": "زيادة على الطلب", "en": "Added to the order"}
CANCELLED = {"ar": "إلغاء", "en": "Cancelled"}
# One paper for both rolls: sizes follow the paper's width, and stop where a cook could no longer read them from the stove. The station's line
# with the time shows only when the paper is late, since this one has its own.
_CSS = """.asked:not(.cold){display:none}.slip{container-type:inline-size;line-height:1.35}.slip h1{font-size:max(20pt,13.7cqi);text-align:center;font-weight:700}.slip h1 bdi{font-variant-numeric:proportional-nums lining-nums}
.kind{border:.7mm solid #000;margin-bottom:1.5mm;text-align:center;font-size:max(15pt,10.2cqi);font-weight:700}
.off{background:#000;color:#fff;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.slip .name{text-align:center;font-size:max(13pt,8cqi);font-weight:700}
.slip .meta{display:flex;justify-content:space-between;align-items:baseline;gap:2mm;border-bottom:.7mm solid #000;padding:1mm 0;font-size:max(9.5pt,5.6cqi)}
.slip .meta span:last-child{white-space:nowrap}
.slip ul{list-style:none}.slip li{display:flex;gap:3.5mm;padding:2mm 0;border-bottom:.4mm dashed #000;break-inside:avoid}
.slip li>b{min-width:2ch;text-align:center;font-size:max(18pt,12.2cqi);line-height:1.1}.slip li div{min-width:0;flex:1}
.slip strong,.slip em{display:block}.slip strong{font-size:max(14pt,9.2cqi)}.slip em{font-style:normal;font-weight:600;font-size:max(12pt,7.1cqi)}"""
# A cook reads «إلغاء» before anything else, so its band goes above what the station says: a late time, «نسخة تانية». That time is the
# cancellation's own and not the order's, so the station's word for it gives way to this one.
CANCELLED_AT = {"ar": "وقت الإلغاء", "en": "Cancelled at"}

Dish = tuple[RestaurantOrderLine, Sequence[Named]]


def _off(lang: str) -> str:
    return "body{display:flex;flex-direction:column;container-type:inline-size}.off{order:-1}.asked.cold{font-size:0}.asked.cold::before{content:'%s';font-size:10pt}" % CANCELLED_AT[lang]


def _place(station: RestaurantStation) -> Place:
    return Place(station.branch_id, f"restaurant.{station.id}", station.name, "restaurant:kitchen")


async def places(db: AsyncSession, branch_ids: list[uuid.UUID]) -> list[Place]:
    rows = await db.scalars(select(RestaurantStation).where(RestaurantStation.branch_id.in_(branch_ids), RestaurantStation.how.in_(ON_PAPER), RestaurantStation.archived.is_(False))
                            .order_by(RestaurantStation.main.desc(), RestaurantStation.position))
    return [_place(s) for s in rows]


async def _lang(db: AsyncSession) -> str:
    """The cooks', not that of whoever's screen the order came from."""
    return (await registry.get_settings(db, "restaurant"))["values"]["paper_lang"]


def _dish(line: RestaurantOrderLine, options: Sequence[Named], lang: str) -> str:
    under = (joined((named(o, lang) for o in options), lang), line.note)
    return (f'<li><b>{quantity(line.qty)}</b><div><strong dir="auto">{h(named(line, lang))}</strong>'
            + "".join(f'<em dir="auto">{h(x)}</em>' for x in under if x) + "</div></li>")


def slip(station: str, called: str, dishes: Sequence[Dish], *, who: str, at: datetime, lang: str, call_out: str | None = None, added: bool = False, cancelled: bool = False) -> Html:
    off = f'<p class="kind off">{CANCELLED[lang]}</p>' if cancelled else ""
    more = f'<p class="kind">{ADDED[lang]}</p>' if added and not cancelled else ""
    name = f'<p class="name"><bdi>{h(call_out)}</bdi></p>' if call_out else ""
    return Html(f'<style>{_CSS}{_off(lang) if cancelled else ""}</style>{off}<section class="slip">{more}<h1><bdi>{h(called)}</bdi></h1>{name}'
                f'<p class="meta"><span><bdi>{h(station)}</bdi> · <bdi>{h(who)}</bdi></span><span>{receipt.moment(at, lang, short=True)}</span></p>'
                f'<ul>{"".join(_dish(line, options, lang) for line, options in dishes)}</ul></section>')


def _of_ticket(ticket: uuid.UUID) -> str:
    return f"restaurant.ticket.{ticket}"


def _of_cancelled(line: uuid.UUID) -> str:
    return f"restaurant.cancelled.{line}"


async def sent(db: AsyncSession, user: User, order: RestaurantOrder, station: RestaurantStation, ticket: RestaurantTicket, dishes: Sequence[Dish]) -> None:
    """A station that works from paper gets one for what it has to make. The caller commits."""
    if station.how not in ON_PAPER:
        return
    lang, table = await _lang(db), await db.get(RestaurantHallTable, order.table_id) if order.table_id else None
    called = title(order, table, lang)
    await send_paper(db, _place(station), key=_of_ticket(ticket.id), title=called, sent_by=user.id, lang=lang, ordered_at=ticket.sent_at,
                     body=slip(station.name, called, dishes, who=user.full_name, at=ticket.sent_at, lang=lang, call_out=order.call_out, added=ticket.added))


async def cancelled(db: AsyncSession, user: User, order: RestaurantOrder, line: RestaurantOrderLine, options: Sequence[Named]) -> None:
    """The kitchen was making it. When nothing is left on a paper that no device has had, it never prints. The caller commits."""
    await db.flush()
    for ticket, station in (await db.execute(
            select(RestaurantTicket, RestaurantStation).join(RestaurantTicketLine, RestaurantTicketLine.ticket_id == RestaurantTicket.id)
            .join(RestaurantStation, RestaurantStation.id == RestaurantTicket.station_id)
            .where(RestaurantTicketLine.line_id == line.id, RestaurantStation.how.in_(ON_PAPER)))).all():
        lines = dict((await db.execute(select(RestaurantOrderLine.id, RestaurantOrderLine.state).join(RestaurantTicketLine, RestaurantTicketLine.line_id == RestaurantOrderLine.id)
                                       .where(RestaurantTicketLine.ticket_id == ticket.id))).all())
        if set(lines.values()) == {"cancelled"} and await withdraw(db, _of_ticket(ticket.id)):
            for x in lines:  # the papers of what was cancelled before tell of nothing now
                await withdraw(db, _of_cancelled(x))
            continue
        lang, table = await _lang(db), await db.get(RestaurantHallTable, order.table_id) if order.table_id else None
        called = title(order, table, lang)
        await send_paper(db, _place(station), key=_of_cancelled(line.id), title=f"{CANCELLED[lang]} · {called}", sent_by=user.id, lang=lang, ordered_at=line.cancelled_at,
                         body=slip(station.name, called, [(line, options)], who=user.full_name, at=line.cancelled_at, lang=lang, call_out=order.call_out, cancelled=True))


async def no_longer(db: AsyncSession, station: RestaurantStation) -> None:
    """The station went from paper to its screen, which shows all that waits: the papers that haven't come out aren't needed."""
    await drop_waiting(db, _place(station))
