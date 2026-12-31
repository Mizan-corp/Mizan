"""Counts that reached the server after their stocktake was approved. They change no stock by themselves and
are never dropped: the record names each product with what it was approved at and what it comes to with them,
whoever approves is told, and says of each product whether it is added to the stock or left. Functions don't
commit.
"""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import Product, Stocktake, StocktakeLateDecision, StocktakeLine
from app.activities.general.modules.inventory.models.stocktake import APPROVED
from app.activities.general.modules.inventory.schemas.stock import CountIn
from app.activities.general.modules.inventory.services import counting, stock
from app.activities.general.modules.inventory.services.counting import APPROVE
from app.activities.general.modules.inventory.stocktake import service
from app.core.exceptions import BusinessError, ConflictError
from app.framework.settings import counted
from app.platform.audit.service import log
from app.platform.auth.models.user import User
from app.platform.notifications.write import count, isolated, notify_people
from app.platform.tenancy.context import bound_tenant_id

TYPE = "stocktake_late"
NAMED = 3  # products named in the notification; the record has them all
ADDED, LEFT = "added", "left"
# Why a product can't be added: a newer count of it already has everything, or more left the branch than was counted.
COUNTED_SINCE, SOLD_MORE = "counted_since", "sold_more"
ZERO = Decimal(0)


async def _decided(db: AsyncSession, stocktake_id: uuid.UUID) -> dict[uuid.UUID, list]:
    """What was decided on each product, oldest first."""
    d, out = StocktakeLateDecision, {}
    for row, name in (await db.execute(select(d, User.full_name).outerjoin(User, User.id == d.decided_by).where(
            d.stocktake_id == stocktake_id).order_by(d.decided_at, d.id))).all():
        out.setdefault(row.product_id, []).append((row, name))
    return out


async def lines(db: AsyncSession, s: Stocktake) -> list[dict]:
    """The products late counts are about, those still to decide first. One counted again since (an older
    round) isn't: its phone was told. `would_be`: the balance if they are added."""
    now_in = await service.rounds(db, s.id)
    rows = (await db.execute(text("SELECT product_id, round, count(*) AS n FROM stocktake_entries "
                                  "WHERE tenant_id = :t AND stocktake_id = :s AND late GROUP BY product_id, round"),
                             {"t": bound_tenant_id(), "s": s.id})).all()
    entries = {r.product_id: r.n for r in rows if r.round == now_in.get(r.product_id, 0)}
    if not entries:
        return []
    before, after, decided = await service.counts(db, s.id), await service.counts(db, s.id, late=True), await _decided(db, s.id)
    here = {"t": bound_tenant_id(), "w": s.warehouse_id, "ids": list(entries)}
    balance = {r.product_id: r for r in (await db.execute(text(
        "SELECT w.product_id, COALESCE(b.qty, 0) AS qty, w.counted_at FROM warehouse_product_status w "
        "LEFT JOIN stock_balances b ON b.tenant_id = w.tenant_id AND b.warehouse_id = w.warehouse_id AND b.product_id = w.product_id "
        "WHERE w.tenant_id = :t AND w.warehouse_id = :w AND w.product_id = ANY(:ids) AND w.status = 'tracked'"), here)).all()}
    posted = dict((await db.execute(select(StocktakeLine.product_id, StocktakeLine.counted).where(
        StocktakeLine.stocktake_id == s.id, StocktakeLine.on_hand.is_not(None)))).tuples().all())
    moved = await counting.moved_since(db, s.warehouse_id, {p: after[p].last_at for p in entries})
    found = (await db.execute(select(Product.id, Product.name, Product.name_en, Product.unit, Product.shelf_number).where(
        Product.id.in_(entries)).order_by(Product.name, Product.id))).all()
    out = []
    for r in found:
        now, was, ago, known = after[r.id], before.get(r.id), decided.get(r.id, []), balance.get(r.id)
        added = next((d for d, _ in reversed(ago) if d.decision == ADDED), None)
        # What the stock already has of this stocktake's count, and who counted it.
        base = added.counted if added else posted.get(r.id)
        had = {uuid.UUID(u): Decimal(q) for u, q in added.by_person.items()} if added else was.by_person if was else {}
        people = {u: now.by_person.get(u, ZERO) - had.get(u, ZERO) for u in now.by_person | had}
        # On top of the balance when the stock has this count's number, else the count itself and what moved since.
        would_be = known.qty + now.counted - base if known and base is not None else now.counted + moved.get(r.id, ZERO)
        since = max(s.closed_at, added.decided_at) if added else s.closed_at if base is not None else now.last_at
        last, by = ago[-1] if ago else (None, None)
        settled = last is not None and last.entries >= entries[r.id]
        out.append({
            "product_id": r.id, "name": r.name, "name_en": r.name_en, "unit": r.unit, "shelf_number": r.shelf_number,
            "approved": added.counted if added else was.counted if was else base, "counted": now.counted, "last_at": now.last_at,
            "by_person": {u: q for u, q in people.items() if q}, "entries": entries[r.id],
            "balance": known.qty if known else None, "would_be": would_be,
            "blocked": COUNTED_SINCE if known and known.counted_at and known.counted_at > since else SOLD_MORE if would_be < 0 else None,
            "posted": base is not None, "decision": last.decision if settled else None, "decided_by": by if settled else None,
            "decided_at": last.decided_at if settled else None, "difference": last.difference if settled else None})
    return sorted(out, key=lambda x: x["decision"] is not None)


async def settle(db: AsyncSession, stocktake_id: uuid.UUID, product_id: uuid.UUID, decision: str, entries: int, user) -> None:
    """His word on one product, about the `entries` late counts he saw. Added, its balance goes up or down by what
    they changed; left, it stays. Said again, or by two people at once, the first one's stands."""
    s = await service.find(db, stocktake_id, lock="update")
    if s.status != APPROVED:
        raise ConflictError("الجرد ده لسه ما اتعتمدش")
    await stock.lock_many(db, s.warehouse_id, [product_id], values=False)
    x = next((x for x in await lines(db, s) if x["product_id"] == product_id), None)
    if x is None or x["entries"] != entries:
        raise ConflictError("وصل عدّ تاني من الصنف ده. بصّ عليه وقرر.")
    if x["decision"]:
        return
    row = StocktakeLateDecision(id=uuid.uuid4(), stocktake_id=s.id, product_id=product_id, decision=decision, entries=entries, counted=x["counted"],
                                by_person={}, difference=ZERO, decided_by=user.id, decided_at=datetime.now(UTC))
    if decision == ADDED:
        if x["blocked"]:
            raise BusinessError("الصنف ده اتجرد تاني بعد الجرد ده، فرصيده مظبوط." if x["blocked"] == COUNTED_SINCE
                                else "اتباع منه أكتر من اللي اتعدّ. اجرده تاني.")
        openings = None
        if x["posted"]:
            # More of a count the stock has: what was the opening stock's there is here too, and nothing of a first count is a loss.
            openings = await stock.never_counted_openings(db, s.warehouse_id, [product_id], same_count=True)
            if openings and await db.scalar(select(StocktakeLine.first).where(StocktakeLine.stocktake_id == s.id, StocktakeLine.product_id == product_id)):
                openings = {product_id: stock.Opening(Decimal("Infinity"))}
        said = await counting.count(
            db, CountIn(warehouse_id=s.warehouse_id, note=f"عدّ وصل بعد اعتماد جرد رقم {s.number}", items=[{"product_id": product_id, "qty": x["would_be"]}]),
            user, ref_type=TYPE, ref_id=row.id, counted_at={product_id: x["last_at"]}, openings=openings, kept=True)
        if said[0]["status"] != counting.SAVED:
            raise BusinessError("ده محتاج صلاحية اعتماد الجرد.")
        row.difference = x["would_be"] - (x["balance"] or ZERO)
        people = (await service.counts(db, s.id, late=True))[product_id].by_person
        row.by_person = {str(u): str(q) for u, q in people.items()}
    db.add(row)
    await db.flush()
    await log(db, "stocktake", "late_added" if decision == ADDED else "late_left", user.id, user.full_name, s.id, {
        "number": s.number, "product": x["name"], "product_id": str(product_id), "counted": str(x["counted"]), "difference": str(row.difference)},
        f"{'إضافة' if decision == ADDED else 'ترك'} عدّ وصل بعد اعتماد جرد رقم {s.number}: «{x['name']}»")


async def tell(db: AsyncSession, stocktake_id: uuid.UUID, user) -> None:
    """Tells who approves that a phone's counts came too late, with the products and their numbers. One notice a
    phone: while it is unread, what comes next is only added to the record it opens."""
    s = await service.find(db, stocktake_id)
    if s.status != APPROVED:  # cancelled: nothing counted in it is used, and its phones are told so
        return
    link = f"/inventory/stocktakes/{s.id}"
    if await db.scalar(text("SELECT 1 FROM notifications WHERE tenant_id = :t AND type = :k AND link = :l AND NOT is_read "
                            "AND data_json->>'from' = :u LIMIT 1"),
                       {"t": s.tenant_id, "k": TYPE, "l": link, "u": str(user.id)}):
        return
    found = [x for x in await lines(db, s) if not x["decision"] and user.id in x["by_person"]]
    if not found:
        return

    def said(lang: str) -> str:
        return ("، " if lang == "ar" else ", ").join(
            f"{isolated((lang == 'en' and x['name_en']) or x['name'])} {x['by_person'][user.id].normalize():f}" for x in found[:NAMED])

    more, who = len(found) - NAMED, isolated(user.full_name)
    await notify_people(
        db, APPROVE, tenant_id=s.tenant_id, branch=s.warehouse_id, type=TYPE, severity="warning", link=link, data={"from": str(user.id)},
        title=(f"عدّ وصل بعد اعتماد جرد رقم {s.number}", f"Counts arrived after stocktake no. {s.number} was approved"),
        body=(f"من {who}: {said('ar')}{f'، و{counted(more, 'صنف واحد', 'صنفين', 'أصناف', 'صنف')} كمان' if more > 0 else ''}. الرصيد ما اتغيّرش: افتح الجرد وقرر تضيفهم ولا لأ.",
              f"From {who}: {said('en')}{f' and {count(more, 'more product')}' if more > 0 else ''}. Stock didn't change: open the stocktake to add them or not."))
