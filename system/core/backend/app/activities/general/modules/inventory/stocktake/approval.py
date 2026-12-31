"""The review of a stocktake and its approval.

The review works out each counted product now: a first count is what he has, with nothing to compare;
any other has the balance at the moment it was counted and a difference, and how much of it puts right the opening
stock the shop only said it had (`to_opening`): that is no loss and no gain. The approval works it out
again with the products locked, so a sale during the approval is counted once, and posts it with
counting.count in one transaction. Functions don't commit.
"""
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import md5

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import Product, Stocktake, StocktakeLine
from app.activities.general.modules.inventory.models.stocktake import APPROVED
from app.activities.general.modules.inventory.schemas.stock import CountIn
from app.activities.general.modules.inventory.services import counting, stock
from app.activities.general.modules.inventory.stocktake import devices, late, service
from app.activities.general.modules.inventory.stocktake.tally import (
    GONE_FOR_SURE, KEEP, NONE_LEFT, SKIP, ZERO, Tally, line, looks_like_a_slip, middle_count,
)
from app.activities.general.modules.inventory.transfers.overview import coming
from app.core.exceptions import BusinessError, ConflictError
from app.platform.audit.service import log
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bound_tenant_id

# What becomes of a line when the count is approved: the first four are posted.
FIRST, DIFFERENCE, SAME, GONE, LOOK, SKIPPED = "first", "difference", "same", "none_left", "look", "skipped"
POSTED = (FIRST, DIFFERENCE, SAME, GONE)
NONE = (NONE_LEFT, GONE_FOR_SURE)
SOON_AFTER = timedelta(minutes=15)
A_CALL = 5000  # counting.count's limit
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Facts:
    """A product as the review needs it: its row, what the branch's record says, and whether it was ever
    counted there."""
    id: uuid.UUID
    name: str
    name_en: str | None
    code: str | None
    unit: str
    shelf_number: str | None
    kind: str
    priced: bool
    cost: Decimal
    balance: Decimal
    known: bool


async def _facts(db: AsyncSession, s: Stocktake, ids: list[uuid.UUID]) -> dict[uuid.UUID, Facts]:
    """Three plain reads, not one join: after the approval's own inserts the planner still takes the
    branch for empty, and a join reads the balances again for each product (30 seconds for 5,000)."""
    here = {"t": bound_tenant_id(), "w": s.warehouse_id}
    balance = dict((await db.execute(text(
        "SELECT product_id, qty FROM stock_balances WHERE tenant_id = :t AND warehouse_id = :w"), here)).tuples().all())
    known = set((await db.execute(text(
        "SELECT product_id FROM warehouse_product_status WHERE tenant_id = :t AND warehouse_id = :w AND status = 'tracked'"), here)).scalars())
    rows = (await db.execute(text(
        "SELECT id, name, name_en, code, unit, shelf_number, kind, retail_price > 0 AS priced, COALESCE(NULLIF(avg_cost, 0), cost_price, 0) AS cost "
        "FROM products WHERE tenant_id = :t AND id = ANY(:ids)"), {"t": here["t"], "ids": ids})).all()
    return {r.id: Facts(**r._mapping, balance=balance.get(r.id, ZERO), known=r.id in known) for r in rows}


async def _moved_around(db: AsyncSession, s: Stocktake, tallies: dict[uuid.UUID, Tally]) -> dict:
    """Per product, whether anything moved between two counts of it (nobody can say which came first),
    and whether it sold within minutes of its last count (it may have been in a customer's hands)."""
    rows = (await db.execute(text("""
        SELECT v.product_id, bool_or(m.created_at <= v.last_at) AS meanwhile,
               bool_or(m.created_at > v.last_at AND m.created_at <= v.last_at + :soon AND m.movement_type::text = 'sale') AS soon
          FROM unnest(CAST(:ids AS uuid[]), CAST(:first AS timestamptz[]), CAST(:last AS timestamptz[])) AS v(product_id, first_at, last_at)
          JOIN stock_movements m ON m.tenant_id = :t AND m.warehouse_id = :w AND m.product_id = v.product_id
                AND m.created_at > v.first_at AND m.note IS DISTINCT FROM :taken_in
         GROUP BY v.product_id"""), {
        "t": bound_tenant_id(), "w": s.warehouse_id, "ids": list(tallies), "first": [t.first_at for t in tallies.values()],
        "last": [t.last_at for t in tallies.values()], "soon": SOON_AFTER, "taken_in": stock.UNCOUNTED_NOTE})).all()
    return {r.product_id: r for r in rows}


async def _decisions(db: AsyncSession, stocktake_id: uuid.UUID) -> dict[uuid.UUID, str]:
    return dict((await db.execute(select(StocktakeLine.product_id, StocktakeLine.decision).where(
        StocktakeLine.stocktake_id == stocktake_id, StocktakeLine.decision.is_not(None)))).tuples().all())


async def version(db: AsyncSession, stocktake_id: uuid.UUID, phones: list[dict]) -> str:
    """Changes with every entry, recount and decision, and with which phones haven't finished (`phones`): what
    the owner approves is what he looked at."""
    entries = await db.scalar(text("SELECT count(*) FROM stocktake_entries WHERE tenant_id = :t AND stocktake_id = :s AND NOT late"),
                              {"t": bound_tenant_id(), "s": stocktake_id})
    lines = (await db.execute(select(StocktakeLine.product_id, StocktakeLine.round, StocktakeLine.decision).where(
        StocktakeLine.stocktake_id == stocktake_id).order_by(StocktakeLine.product_id))).all()
    out = sorted(f"{p['user_id']}{p['device_id']}" for p in phones)
    return md5(f"{entries}|{[tuple(map(str, x)) for x in lines]}|{out}".encode(), usedforsecurity=False).hexdigest()


async def _lines(db: AsyncSession, s: Stocktake, tallies: dict[uuid.UUID, Tally], decided: dict[uuid.UUID, str], *,
                 phones_out: bool) -> list[dict]:
    """`phones_out`: a phone hasn't finished, so «none left» may be what it counted: said again of that product, or left alone."""
    gone = [p for p, d in decided.items() if d in NONE and p not in tallies]
    facts = await _facts(db, s, [*tallies, *gone])
    # Turned into a service since it was counted: it has no stock to set.
    facts = {k: f for k, f in facts.items() if f.kind != stock.SERVICE}
    moved = await counting.moved_since(db, s.warehouse_id, {p: t.last_at for p, t in tallies.items()}) if tallies else {}
    around = await _moved_around(db, s, tallies) if tallies else {}
    kinds = await devices.kinds(db, s.id)
    transfers = await coming(db, s.warehouse_id, list(tallies)) if tallies else {}
    openings = await stock.never_counted_openings(db, s.warehouse_id, list(facts))
    middle, out = middle_count(tallies.values()), []
    for product_id, f in facts.items():
        t, choice = tallies.get(product_id), decided.get(product_id)
        base = {"product_id": product_id, "name": f.name, "name_en": f.name_en, "code": f.code, "unit": f.unit,
                "shelf_number": f.shelf_number, "first": not f.known, "unit_cost": f.cost, "needs_price": not f.priced,
                "needs_cost": f.cost <= 0, "ask": None, "sold_soon_after": False, "by_person": {}, "parts": [], "last_at": None, "coming": []}
        opening = openings.get(product_id)
        if t is None:
            expected = f.balance if f.known else None
            unsure = phones_out and choice != GONE_FOR_SURE
            out.append({**base, "status": LOOK if unsure else GONE, "ask": "none_left_phones_out" if unsure else None,
                        "counted": ZERO, "expected": expected, "on_hand": ZERO,
                        "difference": None if expected is None else -expected, "to_opening": _to_opening(opening, -(expected or ZERO))})
            continue
        near = around.get(product_id)
        x = line(t, first=not f.known, balance=f.balance, moved_since=moved.get(product_id, ZERO),
                 moved_while_counting=bool(near and near.meanwhile))
        ask = None
        if x.on_hand < 0:
            status, ask = LOOK, "sold_more_than_counted"
        elif choice == SKIP:
            status = SKIPPED
        elif x.sold_while_counting and choice != KEEP:
            status, ask = LOOK, "sold_while_counting"
        else:
            status = FIRST if x.first else DIFFERENCE if x.difference else SAME
            if status != SAME and choice != KEEP:
                if looks_like_a_slip(t.counted, middle, f.unit.strip() in stock.PIECES, x.expected):
                    ask = "slip"
                elif len(t.parts) > 1:
                    ask = "two_people"
        out.append({**base, "status": status, "ask": ask, "counted": t.counted, "expected": x.expected,
                    "difference": x.difference, "to_opening": _to_opening(opening, x.difference or ZERO), "on_hand": x.on_hand, "sold_soon_after": bool(near and near.soon),
                    "by_person": t.by_person, "last_at": t.last_at,
                    "parts": [{"user_id": u, "kind": kinds.get((u, d)), "qty": q} for u, d, q in t.parts],
                    # More than is recorded, or nothing to compare with: goods of a transfer that were there to be counted.
                    "coming": [c for c in transfers.get(product_id, []) if (c["at"] > t.last_at if c["received"] else c["at"] < t.last_at)]
                    if x.first or x.difference > 0 else []})
    return [_valued(x) for x in out]


def _to_opening(opening: stock.Opening | None, difference: Decimal) -> Decimal:
    return sum((qty for _, qty, right in opening.shares(difference) if right), ZERO) if opening else ZERO


def _valued(x: dict) -> dict:
    """A first count is worth all he has; any other, its difference."""
    amount = x["on_hand"] if x["first"] else x["difference"]
    x["value"] = ((amount or ZERO) * x["unit_cost"]).quantize(CENT)
    return x


def _totals(lines: list[dict]) -> dict:
    def group(found: list[dict]) -> dict:
        return {"products": len(found), "value": sum((x["value"] for x in found), ZERO)}

    posted = [x for x in lines if x["status"] in POSTED]
    known = [x for x in posted if not x["first"]]
    return {"first": group([x for x in posted if x["first"]]),
            "short": group([x for x in known if x["difference"] < 0]),
            "over": group([x for x in known if x["difference"] > 0]),
            "same": sum(1 for x in known if not x["difference"]),
            "left_out": len(lines) - len(posted)}


def _biggest_first(lines: list[dict]) -> list[dict]:
    return sorted(lines, key=lambda x: (-abs(x["value"]), x["name"], str(x["product_id"])))


async def review(db: AsyncSession, stocktake_id: uuid.UUID, me: devices.Me | None = None) -> dict:
    """An open stocktake as it would be approved now; an approved one as it was. `me`: the phone it is looked at from."""
    s = await service.find(db, stocktake_id)
    if s.status == APPROVED:
        lines, left, phones = await _record(db, s), [], await devices.left_out(db, s.id)
    else:
        tallies, decided = await service.counts(db, s.id), await _decisions(db, s.id)
        phones = await devices.awaited(db, s.id, me)
        lines = await _lines(db, s, tallies, decided, phones_out=bool(phones) or not s.phones_known)
        left = [{**r, "none_left": decided.get(r["product_id"]) in NONE} for r in await _left(db, s, list(tallies))]
    after = await late.lines(db, s)
    return {
        "id": s.id, "number": s.number, "status": s.status, "version": await version(db, s.id, phones),
        # Nothing here was ever counted: the whole review is «ده اللي عندك», with no word of differences.
        "first_time": all(x["first"] for x in lines) and all(x["recorded"] is None for x in left),
        "lines": _biggest_first(lines), "left": left, "totals": _totals(lines), "people": await service.people(db, s.id),
        "not_counted": s.not_counted if s.status == APPROVED else sum(1 for x in left if not x["none_left"]),
        "closed_by_name": await db.scalar(select(User.full_name).where(User.id == s.closed_by)) if s.closed_by else None,
        "closed_at": s.closed_at,
        "phones_known": s.phones_known, "phones": phones, "late": sum(1 for x in after if not x["decision"]), "late_lines": after,
    }


async def _left(db: AsyncSession, s: Stocktake, counted: list[uuid.UUID]) -> list[dict]:
    """What the stocktake set out to count and nobody has; `recorded` is None when it was never counted here."""
    rows = (await db.execute(select(Product.id, Product.name, Product.name_en, Product.shelf_number, Product.unit)
                             .where(service.in_scope(s), Product.id.not_in(counted)).order_by(Product.name, Product.id))).all()
    facts = await _facts(db, s, [r.id for r in rows])
    return [{"product_id": r.id, "name": r.name, "name_en": r.name_en, "shelf_number": r.shelf_number, "unit": r.unit,
             "recorded": facts[r.id].balance if facts[r.id].known else None} for r in rows]


async def _record(db: AsyncSession, s: Stocktake) -> list[dict]:
    """The lines as they were approved, whatever moved or was priced since."""
    tallies = await service.counts(db, s.id)
    saved = (await db.execute(select(StocktakeLine).where(
        StocktakeLine.stocktake_id == s.id, StocktakeLine.counted.is_not(None)))).scalars().all()
    facts, out = await _facts(db, s, [x.product_id for x in saved]), []
    to_opening = dict((await db.execute(text(
        "SELECT product_id, SUM(qty) FROM stock_movements WHERE tenant_id = :t AND ref_id = :s AND ref_type = 'stocktake' "
        "AND (first_count OR movement_type::text = 'opening_stock') GROUP BY product_id"), {"t": bound_tenant_id(), "s": s.id})).tuples().all())
    for x in saved:
        f, t = facts[x.product_id], tallies.get(x.product_id)
        status = (SKIPPED if x.on_hand is None else GONE if t is None else FIRST if x.first
                  else DIFFERENCE if x.difference else SAME)
        out.append(_valued({
            "product_id": x.product_id, "name": f.name, "name_en": f.name_en, "code": f.code, "unit": f.unit,
            "shelf_number": f.shelf_number, "first": x.first, "unit_cost": x.unit_cost, "status": status, "ask": None,
            "counted": x.counted, "expected": x.expected, "difference": x.difference, "to_opening": ZERO if x.first else to_opening.get(x.product_id, ZERO), "on_hand": x.on_hand or ZERO,
            "needs_price": not f.priced, "needs_cost": f.cost <= 0, "sold_soon_after": False,
            "by_person": t.by_person if t else {}, "parts": [], "last_at": t.last_at if t else None, "coming": []}))
    return out


async def decide(db: AsyncSession, stocktake_id: uuid.UUID, items, user) -> None:
    """The owner's word on some products: the count is right, leave it as it is, or none left of it. It is about the
    number he saw (`counted`): one that changed meanwhile is asked about again, as is one counted more later
    (service.add_entries takes «the count is right» back)."""
    s = await service.find(db, stocktake_id, lock="update")  # with entries on their way in waited for
    service.must_be_open(s)
    if any(i.counted is not None for i in items):
        now = await service.counts(db, s.id)
        if any(i.counted is not None and (i.product_id not in now or now[i.product_id].counted != i.counted) for i in items):
            raise ConflictError("العدد اتغيّر بعد ما فتحت المراجعة. بصّ عليه تاني.")
    wanted = {i.product_id: i.decision for i in items}
    known = set((await db.execute(select(Product.id).where(Product.id.in_(wanted)))).scalars())
    if known != set(wanted):
        raise BusinessError("فيه صنف مش موجود. حدّث الصفحة.")
    q = insert(StocktakeLine)
    await db.execute(q.on_conflict_do_update(
        index_elements=[StocktakeLine.stocktake_id, StocktakeLine.product_id], set_={"decision": q.excluded.decision}),
        [{"stocktake_id": s.id, "product_id": p, "decision": d} for p, d in sorted(wanted.items(), key=lambda x: str(x[0]))])


async def approve(db: AsyncSession, stocktake_id: uuid.UUID, seen: str, user, *, device_id: uuid.UUID | None = None,
                  without_phones: bool = False) -> Stocktake:
    """Posts the count: the stock of each product becomes what was counted plus what moved since. Once:
    pressed twice, or by two people, the second gets the first's record. While phones haven't finished he
    says so (`without_phones`), and the record keeps which."""
    s = await service.find(db, stocktake_id, lock="update")
    if s.status == APPROVED:
        return s
    service.must_be_open(s)
    phones = await devices.awaited(db, s.id, (user.id, device_id) if device_id else None)
    if not s.phones_known and not without_phones:
        raise ConflictError("الجرد ده بدأ قبل ما السيستم يعرف الأجهزة اللي بتعدّ. حدّث الصفحة وبصّ عليه، وبعدها اعتمد.")
    if phones and not without_phones:
        raise ConflictError("فيه جهاز لسه ما خلّصش عد. حدّث الصفحة وشوف مين، وبعدها اعتمد.")
    if await version(db, s.id, phones) != seen:
        raise ConflictError("وصل جديد بعد ما فتحت المراجعة. بصّ عليه واعتمد تاني.")
    tallies, decided = await service.counts(db, s.id), await _decisions(db, s.id)
    # From here nothing moves in these products until this commits.
    products = [*tallies, *(p for p, d in decided.items() if d in NONE)]
    await stock.lock_many(db, s.warehouse_id, products, values=False)
    lines = await _lines(db, s, tallies, decided, phones_out=bool(phones) or not s.phones_known)
    posted = [x for x in lines if x["status"] in POSTED]
    if not posted:
        raise BusinessError("لسه مفيش عدّ يتعتمد.")
    later = await stock.lines_first(db, products)
    for i in range(0, len(posted), A_CALL):
        part = posted[i:i + A_CALL]
        said = await counting.count(
            db, CountIn(warehouse_id=s.warehouse_id, note=f"جرد رقم {s.number}",
                        items=[{"product_id": x["product_id"], "qty": x["on_hand"]} for x in part]),
            user, ref_type="stocktake", ref_id=s.id, counted_at={x["product_id"]: x["last_at"] for x in part if x["last_at"]}, kept=True, later=later)
        if any(a["status"] != counting.SAVED for a in said):
            raise BusinessError("اعتماد الجرد محتاج صلاحية اعتماد الجرد.")
    q = insert(StocktakeLine)
    keep = ("first", "counted", "expected", "difference", "on_hand", "unit_cost")
    await db.execute(q.on_conflict_do_update(
        index_elements=[StocktakeLine.stocktake_id, StocktakeLine.product_id], set_={k: q.excluded[k] for k in keep}),
        [{"stocktake_id": s.id, "product_id": x["product_id"], **{k: x[k] for k in keep},
          "on_hand": x["on_hand"] if x["status"] in POSTED else None} for x in lines])
    gone = {x["product_id"] for x in lines if x["status"] == GONE}
    s.not_counted = sum(1 for x in await _left(db, s, list(tallies)) if x["product_id"] not in gone)
    s.status, s.closed_by, s.closed_at = APPROVED, user.id, datetime.now(UTC)
    await devices.leave_out(db, s.id, phones)
    totals = _totals(lines)
    await log(db, "stocktake", "approve", user.id, user.full_name, s.id, {
        "number": s.number, "warehouse_id": str(s.warehouse_id), "first": totals["first"]["products"], "same": totals["same"],
        "short": str(totals["short"]["value"]), "over": str(totals["over"]["value"]),
        **({} if s.phones_known else {"phones_known": False}),
        **({"without_phones": [{"user_id": str(p["user_id"]), "device_id": str(p["device_id"]), "kind": p["kind"], "waiting": p["waiting"],
                                "last_seen_at": p["last_seen_at"].isoformat()} for p in phones]} if phones else {})},
        f"اعتماد جرد رقم {s.number}" + (f" من غير اللي على أجهزة: {'، '.join(p['full_name'] for p in phones)}" if phones else ""),
        branch_id=s.warehouse_id)
    await db.flush()
    await stock.settle(db, later, user.id)
    return s


async def history(db: AsyncSession, stocktake_id: uuid.UUID, product_id: uuid.UUID) -> list[dict]:
    """Why a number is what it is: who counted what and when, and what moved since the first of it."""
    s = await service.find(db, stocktake_id)
    t = (await service.counts(db, s.id)).get(product_id)
    if t is None:
        return []
    now_in = (await service.rounds(db, s.id)).get(product_id, 0)
    rows = (await db.execute(text("""
        SELECT e.counted_at AS at, CASE e.op WHEN 'set' THEN 'typed' ELSE 'scanned' END AS what, e.qty, u.full_name AS who, NULL AS ref
          FROM stocktake_entries e JOIN users u ON u.id = e.user_id
         WHERE e.tenant_id = :t AND e.stocktake_id = :s AND e.product_id = :p AND e.round = :r AND NOT e.late
        UNION ALL
        SELECT m.created_at, m.movement_type::text, m.qty, NULL, x.invoice_number
          FROM stock_movements m LEFT JOIN sales x ON x.id = m.sale_id
         WHERE m.tenant_id = :t AND m.warehouse_id = :w AND m.product_id = :p AND m.created_at > :since
           AND m.note IS DISTINCT FROM :taken_in AND m.ref_id IS DISTINCT FROM :s
         ORDER BY at"""), {"t": bound_tenant_id(), "s": s.id, "p": product_id, "r": now_in, "w": s.warehouse_id,
                           "since": t.first_at, "taken_in": stock.UNCOUNTED_NOTE})).mappings().all()
    return [dict(r) for r in rows]
