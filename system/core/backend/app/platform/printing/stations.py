"""The printing station: the device beside a printer, which keeps a page open and prints each paper of its places as it comes.

- One open page prints for a place. A second one waits, and takes over when the first is closed or silent for `SILENT`,
  or when somebody presses «اطبع من هنا». So no paper is given to two devices.
- A page asks for one paper at a time and says, with its next question, which ones it printed. Until it does, the paper
  stays its own: an answer lost on the way is given again, the same copy.
- A paper another page may have printed comes out headed «نسخة تانية», and so does one somebody asked for again.
- What waited longer than `OLD` isn't printed by itself when the device is back: somebody decides.
- A paper that is late is told to its sender, and to whoever manages the branch when nobody answers. Once somebody says they told the
  kitchen, it comes out headed «اتبلّغتوا بيها»: without that, the same dish is made twice.

"Printed" means that the browser gave it to the printer. Nothing here knows that the roll ran out."""
import uuid
from datetime import timedelta

from sqlalchemy import and_, case, delete, func, or_, select, text, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.framework.activation import get_active_modules
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.platform.permissions.branches import every_branch, readable
from app.platform.printing import papers, receipt, schemas
from app.platform.printing.engine import Html
from app.platform.printing.models import PrintPaper, PrintStation
from app.platform.printing.papers import Place, send_paper
from app.platform.printing.roll import roll_width
from app.platform.printing.sheet import Shop
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

LATE = timedelta(minutes=1)
UNSEEN = timedelta(seconds=90)  # the sender's screen would have asked by then: it is off
UNANSWERED = timedelta(minutes=3)
SILENT = timedelta(seconds=90)  # a browser wakes a page nobody looks at once a minute
OLD = timedelta(minutes=15)
COLD = timedelta(minutes=5)  # printed this long after the order, its time is in large type
KEPT = timedelta(days=7)
COPY = {"ar": "نسخة تانية", "en": "Second copy"}
TOLD = {"ar": "اتبلّغتوا بيها", "en": "Already told"}
ORDERED = {"ar": "وقت الطلب", "en": "Ordered at"}
# Chrome printing without its window keeps the driver's own length: told another, it centres the paper on it and adds the date and address.
_CSS = "@page{size:auto}.asked{text-align:center;margin-top:1.5mm;font-weight:600}.asked.cold bdi{display:block;font-size:21pt;font-weight:700;line-height:1.25}"
_WAITING = (PrintPaper.printed_at.is_(None), PrintPaper.dropped_at.is_(None))


# ── The places ──────────────────────────────────────────────────────────────────────────────────

async def _branches(db: AsyncSession, user: User) -> dict[uuid.UUID, str]:
    """The branches the user works in, by name."""
    own = "" if every_branch(user) else " AND id IN (SELECT warehouse_id FROM user_warehouses WHERE user_id = :u)"
    rows = await db.execute(text(f"SELECT id, name FROM warehouses WHERE tenant_id = :t AND is_active{own} ORDER BY name"),
                            {"t": bound_tenant_id()} | ({"u": user.id} if own else {}))
    return {r.id: r.name for r in rows}


async def _places(db: AsyncSession, user: User, branches: list[uuid.UUID]) -> list[Place]:
    """Where the user may print, in these branches."""
    active, found = await get_active_modules(db), []
    for module, says in papers.modules().items():
        if module in active and branches:
            found += [p for p in await says.places(db, branches) if can(user, p.permission)]
    return found


async def _chosen(db: AsyncSession, user: User, branch_id: uuid.UUID, ids: list[str]) -> list[Place]:
    places = {p.id: p for p in await _places(db, user, [branch_id] if branch_id in await _branches(db, user) else [])}
    if not ids or any(i not in places for i in ids):
        raise NotFoundError("المكان ده مش موجود، أو مش من شغلك. اختار من الأول.")
    return [places[i] for i in sorted(set(ids))]


def _on(station: PrintStation | None) -> bool:
    return bool(station and station.page and station.seen_at and station.seen_at > clock.now() - SILENT)


async def _stations(db: AsyncSession, branches: list[uuid.UUID]) -> dict[tuple[uuid.UUID, str], PrintStation]:
    rows = await db.scalars(select(PrintStation).where(PrintStation.branch_id.in_(branches)))
    return {(s.branch_id, s.place): s for s in rows}


async def places(db: AsyncSession, user: User) -> schemas.PlacesOut:
    """What the device may print, and whether one prints it now."""
    names = await _branches(db, user)
    found, stations = await _places(db, user, list(names)), await _stations(db, list(names))
    out = []
    for p in found:
        s = stations.get((p.branch_id, p.id))
        out.append(schemas.PlaceOut(branch_id=p.branch_id, branch=names[p.branch_id], id=p.id, name=p.name, on=_on(s),
                                    device=s.device if _on(s) else None, works=bool(s and s.works_at)))
    return schemas.PlacesOut(places=out, width=await roll_width(db))


# ── The device's turn ───────────────────────────────────────────────────────────────────────────

async def turn(db: AsyncSession, user: User, data: schemas.TurnIn) -> schemas.TurnOut:
    """The page says it is there and what it printed, and gets the next paper of the places it has."""
    chosen = await _chosen(db, user, data.branch_id, data.places)
    moment, tenant = clock.now(), bound_tenant_id()
    await db.execute(insert(PrintStation).values([{"tenant_id": tenant, "branch_id": p.branch_id, "place": p.id} for p in chosen])
                     .on_conflict_do_nothing())
    # Two pages at the same moment: the second waits here, then sees that the first has the place.
    stations = list(await db.scalars(select(PrintStation).where(
        PrintStation.branch_id == data.branch_id, PrintStation.place.in_([p.id for p in chosen])).order_by(PrintStation.place).with_for_update()))
    mine = []
    for s in stations:
        same = s.page == data.page
        # The same device opened its page again: the page before it is gone.
        if same or not _on(s) or data.take or (data.start and s.device == data.device):
            mine.append(s.place)
            if not same or s.seen_at < moment - SILENT / 6:  # not a write for every question
                s.device, s.page, s.seen_at = data.device, data.page, moment
    here = (PrintPaper.tenant_id == tenant, PrintPaper.branch_id == data.branch_id)
    for x in data.printed:  # by copy: an old answer never stands for a copy asked for since
        await db.execute(update(PrintPaper).where(*here, PrintPaper.id == x.id, PrintPaper.times == x.times, PrintPaper.page == data.page,
                                                  *_WAITING).values(printed_at=moment))
    if data.start:
        await db.execute(delete(PrintPaper).where(*here, PrintPaper.place.in_(mine), PrintPaper.asked_at < moment - KEPT))
    ours = (*here, PrintPaper.place.in_(mine), *_WAITING)
    paper = await db.scalar(select(PrintPaper).where(*ours, PrintPaper.asked_at > moment - OLD)
                            .order_by(PrintPaper.asked_at, PrintPaper.sent_at, PrintPaper.id).limit(1).with_for_update(skip_locked=True))
    if paper is not None and paper.page != data.page:
        paper.page, paper.times = data.page, paper.times + 1
    await db.flush()
    fresh = case((PrintPaper.asked_at > moment - OLD, 1))
    waiting, everything, first = (await db.execute(select(func.count(fresh), func.count(), func.min(PrintPaper.asked_at)).where(*ours))).one()
    out = schemas.TurnOut(
        paper=await _printable(db, paper, data.width) if paper is not None else None, waiting=waiting, old=everything - waiting,
        old_since=first if everything > waiting else None,
        elsewhere=[p.id for p in chosen if p.id not in mine])
    await db.commit()
    return out


def _ordered(paper: PrintPaper) -> str:
    cold = " cold" if clock.now() - paper.sent_at > COLD else ""
    return f'<p class="asked{cold}">{ORDERED[paper.lang]} <bdi>{receipt.moment(paper.sent_at, paper.lang, short=True)}</bdi></p>'


async def _printable(db: AsyncSession, paper: PrintPaper, width: str | None) -> schemas.PaperOut:
    said = [words[paper.lang] for words, so in ((COPY, paper.times > 1), (TOLD, paper.known_at)) if so]
    top = "".join(f'<p class="void">{w}</p>' for w in said) + ("" if paper.test else _ordered(paper))
    page = receipt.page(Shop(lang=paper.lang, name=""), paper.title, "", top, paper.body, width=width or await roll_width(db), dialog=False, css=_CSS)
    return schemas.PaperOut(id=paper.id, times=paper.times, title=paper.title, place=paper.place_name, test=paper.test, html=page)


async def leave(db: AsyncSession, user: User, data: schemas.LeaveIn) -> None:
    """The page is closed: another device needn't wait to take its places. What it didn't print stays."""
    await db.execute(update(PrintStation).where(PrintStation.tenant_id == bound_tenant_id(), PrintStation.page == data.page)
                     .values(page=None, seen_at=None))
    await db.commit()


# ── Trying it ───────────────────────────────────────────────────────────────────────────────────

_TRY = {"ar": ("ورقة تجربة", "لو الكلام كله واضح، الطابعة جاهزة.", "لو شايف السهمين، العرض مظبوط."),
        "en": ("Test paper", "If all of this is clear, the printer is ready.", "If you can see both arrows, the width is right.")}
_ARROWS = Html('<p style="display:flex;justify-content:space-between;direction:ltr"><span>◄</span><span>►</span></p>')


async def try_it(db: AsyncSession, user: User, data: schemas.TryIn) -> None:
    """A test paper, on the same way as a real one. The one before it that never came out is dropped."""
    chosen = await _chosen(db, user, data.branch_id, data.places)
    moment = clock.now()
    title, clear, width = _TRY[data.lang]
    await db.execute(update(PrintPaper).where(
        PrintPaper.tenant_id == bound_tenant_id(), PrintPaper.branch_id == data.branch_id, PrintPaper.place.in_([p.id for p in chosen]),
        PrintPaper.test, *_WAITING).values(dropped_at=moment))
    for p in chosen:
        body = receipt.about(title, under=(p.name, receipt.moment(moment, data.lang), clear, width)) + _ARROWS
        await send_paper(db, p, key=f"test.{uuid.uuid4()}", title=title, body=body, sent_by=user.id, lang=data.lang, test=True)
    await db.commit()


async def works(db: AsyncSession, user: User, data: schemas.WorksIn) -> None:
    """The answer to «طلعت؟»."""
    chosen = await _chosen(db, user, data.branch_id, data.places)
    await db.execute(update(PrintStation).where(
        PrintStation.tenant_id == bound_tenant_id(), PrintStation.branch_id == data.branch_id, PrintStation.place.in_([p.id for p in chosen]),
    ).values(works_at=clock.now() if data.works else None))
    await db.commit()


# ── What waited, and printing again ─────────────────────────────────────────────────────────────

async def settle_old(db: AsyncSession, user: User, data: schemas.OldIn) -> None:
    """The papers that waited while the device was off: print them now, or nobody needs them any more."""
    chosen = await _chosen(db, user, data.branch_id, data.places)
    moment = clock.now()
    await db.execute(update(PrintPaper).where(
        PrintPaper.tenant_id == bound_tenant_id(), PrintPaper.branch_id == data.branch_id, PrintPaper.place.in_([p.id for p in chosen]),
        PrintPaper.asked_at <= moment - OLD, *_WAITING).values({"asked_at" if data.print else "dropped_at": moment}))
    await db.commit()


async def last(db: AsyncSession, user: User, branch_id: uuid.UUID, ids: list[str]) -> list[schemas.LastPaper]:
    """The last papers that came out of these places, newest first, to print one again."""
    chosen = await _chosen(db, user, branch_id, ids)
    rows = await db.scalars(select(PrintPaper).where(
        PrintPaper.branch_id == branch_id, PrintPaper.place.in_([p.id for p in chosen]), PrintPaper.printed_at.is_not(None), ~PrintPaper.test,
    ).order_by(PrintPaper.printed_at.desc()).limit(20))
    return [schemas.LastPaper(id=p.id, title=p.title, place=p.place_name, printed_at=p.printed_at, times=p.times) for p in rows]


async def again(db: AsyncSession, user: User, paper_id: uuid.UUID) -> None:
    """Print it once more, headed «نسخة تانية»."""
    paper = await db.scalar(select(PrintPaper).where(PrintPaper.id == paper_id).with_for_update())
    if paper is None:
        raise NotFoundError("الورقة دي مش موجودة.")
    await _chosen(db, user, paper.branch_id, [paper.place])
    if paper.dropped_at:
        raise ConflictError("الورقة دي اتلغت.")
    if paper.printed_at:  # otherwise it is on its way already
        paper.printed_at, paper.page, paper.asked_at, paper.known_at, paper.told_at = None, None, clock.now(), None, None
    await db.commit()


# ── Telling the shop ────────────────────────────────────────────────────────────────────────────

async def _managed(db: AsyncSession, user: User):
    """The papers this user answers for whoever sent them: a manager's, in the branches they reach. None for anybody else."""
    if not (user.is_manager or can(user, "supervise")):
        return None
    reach = await readable(db, user)
    return true() if reach.everything else PrintPaper.branch_id.in_(reach.warehouses)


def _late(user: User, managed):
    """The late papers this user is told of: their own after a minute. Whoever manages the branch gets one nobody answered, and at once
    one with nobody to tell: from the website, or whose sender's screen is off."""
    moment, told = clock.now(), PrintPaper.sent_by == user.id
    if managed is not None:
        told = or_(told, and_(managed, or_(PrintPaper.sent_by.is_(None), PrintPaper.asked_at < moment - UNANSWERED,
                                           and_(PrintPaper.told_at.is_(None), PrintPaper.asked_at < moment - UNSEEN))))
    return (PrintPaper.tenant_id == bound_tenant_id(), told, PrintPaper.asked_at < moment - LATE, PrintPaper.known_at.is_(None),
            ~PrintPaper.test, *_WAITING)


async def late(db: AsyncSession, user: User) -> schemas.LateOut:
    """The papers that didn't come out in time, and whether any is still on its way."""
    managed = await _managed(db, user)
    rows = list(await db.scalars(select(PrintPaper).where(*_late(user, managed)).order_by(PrintPaper.asked_at).limit(50)))
    stations = await _stations(db, list({p.branch_id for p in rows}))
    waits = PrintPaper.sent_by == user.id if managed is None else or_(PrintPaper.sent_by == user.id, managed)
    coming = await db.scalar(select(func.count()).select_from(PrintPaper).where(
        PrintPaper.tenant_id == bound_tenant_id(), waits, PrintPaper.known_at.is_(None), ~PrintPaper.test, *_WAITING))
    watch = managed is not None and await db.scalar(select(PrintPaper.id).where(PrintPaper.tenant_id == bound_tenant_id(), managed, ~PrintPaper.test).limit(1))
    out = schemas.LateOut(coming=coming > len(rows), watch=bool(watch), papers=[schemas.LatePaper(
        id=p.id, title=p.title, place=p.place_name, sent_at=p.sent_at, station=_state(stations.get((p.branch_id, p.place)))) for p in rows])
    if fresh := [p.id for p in rows if p.sent_by == user.id and p.told_at is None]:
        await db.execute(update(PrintPaper).where(PrintPaper.id.in_(fresh)).values(told_at=clock.now()))
        await db.commit()
    return out


def _state(station: PrintStation | None) -> str:
    return "on" if _on(station) else "off" if station and station.device else "none"


async def known(db: AsyncSession, user: User, data: schemas.KnownIn) -> None:
    """They told the kitchen themselves: nobody else is asked, and the paper says so when it prints."""
    await db.execute(update(PrintPaper).where(*_late(user, await _managed(db, user)), PrintPaper.id.in_(data.papers)).values(known_at=clock.now()))
    await db.commit()
