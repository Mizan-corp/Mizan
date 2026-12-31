"""A stocktake while it is open: starting one, taking in what the devices counted, and who is done.

Devices keep each entry until the server names it, so an answer lists what is kept (`saved`) and what
never will be (`refused`, with why); nothing is dropped in silence. Functions don't commit.
"""
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import and_, case, exists, false, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import (
    Product, StockBalance, Stocktake, StocktakeDevice, StocktakeEntry, StocktakeLine, StocktakePerson, StocktakeProduct, Warehouse,
    WarehouseProductStatus,
)
from app.activities.general.modules.inventory.models.product import Category, ProductBarcode
from app.activities.general.modules.inventory.models.stocktake import CANCELLED, OPEN
from app.activities.general.modules.inventory.schemas.product import ProductCreate
from app.activities.general.modules.inventory.schemas.stocktake import A_LOT
from app.activities.general.modules.inventory.services import products as catalogue
from app.activities.general.modules.inventory.services import stock
from app.activities.general.modules.inventory.services.counting import APPROVE
from app.activities.general.modules.inventory.services.small_unit import units_of
from app.activities.general.modules.inventory.stocktake import clock, devices
from app.activities.general.modules.inventory.stocktake.tally import KEEP, Entry, Tally, tally
from app.core.exceptions import BusinessError, ConflictError, NotFoundError
from app.platform.audit.service import log
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.platform.tenancy.context import bound_tenant_id

GONE = "الصنف ده مش موجود"
COUNTED_AGAIN = "اتطلب يتعدّ من الأول قبل ما عدّك يوصل، فما اتحسبش. عِدّه تاني."


async def find(db: AsyncSession, stocktake_id: uuid.UUID, *, lock: str | None = None) -> Stocktake:
    """`lock`: "share" while adding to it, so an approval waits for entries on their way in and they
    for it; "update" to close it."""
    q = select(Stocktake).where(Stocktake.id == stocktake_id)
    if lock:
        q = q.with_for_update(read=lock == "share").execution_options(populate_existing=True)
    found = (await db.execute(q)).scalar_one_or_none()
    if found is None:
        raise NotFoundError("الجرد ده مش موجود")
    return found


def must_be_open(s: Stocktake) -> None:
    if s.status != OPEN:
        raise ConflictError("الجرد ده اتلغى" if s.status == CANCELLED else "الجرد ده اتعتمد خلاص")


async def start(db: AsyncSession, data, user) -> Stocktake:
    """One open stocktake a branch: starting beside one that is open answers 409."""
    warehouse = await db.get(Warehouse, data.warehouse_id)
    if warehouse is None or not warehouse.is_active:
        raise NotFoundError("الفرع غير موجود")
    if data.category_id and await db.get(Category, data.category_id) is None:
        raise NotFoundError("التصنيف غير موجود")
    # Two starts at once take turns: the second sees the first one's number and that it is open.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"stocktake:{bound_tenant_id()}"})
    if await db.scalar(select(Stocktake.id).where(Stocktake.warehouse_id == warehouse.id, Stocktake.status == OPEN)):
        raise ConflictError(f"فيه جرد مفتوح في «{warehouse.name}». كمّله أو اقفله الأول.")
    number = (await db.scalar(select(func.max(Stocktake.number))) or 0) + 1
    s = Stocktake(id=uuid.uuid4(), number=number, started_by=user.id, phones_known=True, **data.model_dump())
    db.add(s)
    await db.flush()
    await db.refresh(s)
    await log(db, "stocktake", "start", user.id, user.full_name, s.id,
              {"number": number, "scope": s.scope, "warehouse_id": str(warehouse.id)}, f"بدأ جرد رقم {number}", branch_id=warehouse.id)
    return s


def _same_name(name: str) -> str:
    """A name as two people write it: «أرز» and «ارز», «جبنة» and «جبنه», with or without a second space."""
    for pattern, plain in ((r"[\u064B-\u0652\u0640]", ""), ("[أإآ]", "ا"), ("ى", "ي"), ("ة", "ه"), (r"\s+", " ")):
        name = re.sub(pattern, plain, name)
    return name.strip().casefold()


async def _named_here(db: AsyncSession, s: Stocktake, name: str, me: devices.Me, sent: set[uuid.UUID], *, bare: bool) -> uuid.UUID | None:
    """The product added in this stocktake under that name. `bare`: only one with no barcode yet, as two barcodes are
    two products. Of two with the name, which is meant isn't known: neither. One this same phone counted (`me`), or
    named among these (`sent`), isn't it either: a number typed for the second would replace the first's."""
    rows = (await db.execute(select(Product.id, Product.name, Product.barcode.is_not(None) | exists().where(
        ProductBarcode.product_id == Product.id)).where(Product.is_active, Product.id.in_(
            select(StocktakeProduct.product_id).where(StocktakeProduct.stocktake_id == s.id)),
        ~exists().where(StocktakeEntry.stocktake_id == s.id, StocktakeEntry.product_id == Product.id, StocktakeEntry.user_id == me[0],
                        StocktakeEntry.device_id == me[1])))).all()
    named = [r for r in rows if r[0] not in sent and _same_name(r[1]) == _same_name(name)]
    without = [r[0] for r in named if not r[2]]
    if bare or without:
        return without[0] if without else None
    return named[0][0] if len(named) == 1 else None


async def _made(db: AsyncSession, s: Stocktake, new, user, device_id: uuid.UUID | None) -> tuple[dict, dict]:
    """The products named while counting: {the device's id: the product}, and {the device's id: why not}.
    A barcode the shop knows is that product, and two phones with the same new barcode, or the same name
    (_same_name) with no barcode or on one of them only, get one product between them. Whoever counts may add a
    product here and nowhere else."""
    made = dict((await db.execute(select(StocktakeProduct.client_id, StocktakeProduct.product_id).where(
        StocktakeProduct.stocktake_id == s.id))).tuples().all())
    refused: dict[uuid.UUID, str] = {}
    if all(n.id in made for n in new):
        return made, refused
    # Phones take turns, so the second finds what the first one added.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"stocktake-products:{bound_tenant_id()}"})
    for n in new:
        found = await db.scalar(select(StocktakeProduct.product_id).where(
            StocktakeProduct.stocktake_id == s.id, StocktakeProduct.client_id == n.id))
        if found is None and n.barcode:
            try:
                found = (await catalogue.get_product_by_barcode(db, n.barcode)).id
            except NotFoundError:
                pass
        if found is None and n.same_as:
            if await db.get(Product, n.same_as) is None:
                refused[n.id] = GONE
                continue
            found = n.same_as
            if n.barcode:
                try:
                    await catalogue.ensure_barcode_free(db, n.barcode, found)
                except ConflictError as e:
                    refused[n.id] = str(e.detail)
                    continue
                db.add(ProductBarcode(product_id=found, barcode=n.barcode, is_primary=False))
                await log(db, "product", "barcode_add", user.id, user.full_name, found, {"barcode": n.barcode}, "إضافة رمز شريطي")
        if found is None:
            found = await _named_here(db, s, n.name, (user.id, device_id), {made[x.id] for x in new if x.id in made}, bare=bool(n.barcode))
            if found and n.barcode:
                db.add(ProductBarcode(product_id=found, barcode=n.barcode, is_primary=False))
                await log(db, "product", "barcode_add", user.id, user.full_name, found, {"barcode": n.barcode}, "إضافة رمز شريطي")
        if found is None:
            found = (await catalogue.add_product(db, ProductCreate(
                name=n.name, barcode=n.barcode, category_id=s.category_id, shelf_number=s.shelf), user)).id
        await db.execute(insert(StocktakeProduct).values(
            stocktake_id=s.id, client_id=n.id, product_id=found, user_id=user.id).on_conflict_do_nothing())
        made[n.id] = found
    return made, refused


async def add_entries(db: AsyncSession, stocktake_id: uuid.UUID, data, user) -> dict:
    """Keeps a device's entries, and makes the products it named. One sent twice is kept once. After the
    stocktake is closed they are kept as late and change nothing (stocktake/late.py). One of a round that is
    over is kept too, but answered as refused: whoever counted it hears that it doesn't count."""
    s = await find(db, stocktake_id, lock="share")
    now = datetime.now(UTC)
    at = dict(zip((e.id for e in data.entries), clock.place(data.entries, data.sent_at, s.started_at, now), strict=True))
    late = s.status != OPEN
    made, why = await _made(db, s, data.products, user, data.device_id)
    ids = {e.id: made.get(e.product_id, e.product_id) for e in data.entries}
    known = {r.id: r for r in (await db.execute(select(Product.id, Product.kind, Product.never_count).where(
        Product.id.in_(set(ids.values()))))).all()}
    units = await units_of(db, known)
    rows, refused = [], []
    now_in = await rounds(db, s.id)
    for e in data.entries:
        product = known.get(ids[e.id])
        if product is None or product.kind == stock.SERVICE or product.never_count:
            refused.append({"id": e.id, "reason": why.get(e.product_id, GONE) if product is None else
                            "دي خدمة، مالهاش كمية" if product.kind == stock.SERVICE else "الصنف ده متعلّم عليه إنه ما بيتعدّش"})
            continue
        try:
            qty = units[product.id].stock(e.qty)
        except BusinessError as err:
            refused.append({"id": e.id, "reason": str(err)})
            continue
        rows.append({"stocktake_id": s.id, "id": e.id, "product_id": product.id, "user_id": user.id, "op": e.op,
                     "qty": qty, "round": e.round, "late": late, "device_id": data.device_id,
                     "elsewhere": e.elsewhere if e.op == "set" else None,  # as the server told it: in the unit its stock is kept in
                     "counted_at": at[e.id][0], "counted_from": at[e.id][1]})
    if rows:
        new = set((await db.execute(insert(StocktakeEntry).values(rows).on_conflict_do_nothing(
            index_elements=[StocktakeEntry.stocktake_id, StocktakeEntry.id]).returning(StocktakeEntry.product_id))).scalars())
        if not late and new:  # «the count is right» was said of the number before these
            await db.execute(update(StocktakeLine).where(StocktakeLine.stocktake_id == s.id, StocktakeLine.product_id.in_(new),
                                                         StocktakeLine.decision == KEEP).values(decision=None))
        person = insert(StocktakePerson).values(stocktake_id=s.id, user_id=user.id, last_entry_at=now)
        await db.execute(person.on_conflict_do_update(
            index_elements=[StocktakePerson.stocktake_id, StocktakePerson.user_id], set_={"last_entry_at": now}))
        if not late:
            await devices.seen(db, s.id, (user.id, data.device_id or devices.UNNAMED), kind=data.device_kind, waiting=data.waiting, counted=True)
    over = {r["id"] for r in rows if r["round"] != now_in.get(r["product_id"], 0)}
    return {"saved": [r["id"] for r in rows if r["id"] not in over], "late": late, "now": now,
            "refused": refused + [{"id": i, "reason": COUNTED_AGAIN} for i in over],
            "products": [{"id": n.id, "product_id": made[n.id]} for n in data.products if n.id in made]}


async def rounds(db: AsyncSession, stocktake_id: uuid.UUID) -> dict[uuid.UUID, int]:
    return dict((await db.execute(select(StocktakeLine.product_id, StocktakeLine.round).where(
        StocktakeLine.stocktake_id == stocktake_id))).tuples().all())


async def _entries(db: AsyncSession, stocktake_id: uuid.UUID, late: bool = False) -> list[Entry]:
    rows = (await db.execute(select(
        StocktakeEntry.id, StocktakeEntry.product_id, StocktakeEntry.user_id, StocktakeEntry.op, StocktakeEntry.qty,
        StocktakeEntry.round, StocktakeEntry.counted_at, StocktakeEntry.device_id, StocktakeEntry.elsewhere,
        StocktakeEntry.counted_from, StocktakeEntry.received_at).where(
        StocktakeEntry.stocktake_id == stocktake_id, or_(late, StocktakeEntry.late.is_(False))))).all()
    return [Entry(*r) for r in rows]


async def counts(db: AsyncSession, stocktake_id: uuid.UUID, *, late: bool = False) -> dict[uuid.UUID, Tally]:
    """`late`: with what arrived after the approval."""
    return tally(await _entries(db, stocktake_id, late), await rounds(db, stocktake_id))


def _last_of(entries: list[Entry], device_id: uuid.UUID | None) -> list[uuid.UUID]:
    """The last entries that came from a phone, per person on it: it may not know they arrived (the page was closed, or
    the answer lost). It sends one lot at a time, and again until it is answered, so no older one can be in doubt."""
    by: dict[uuid.UUID, list[Entry]] = {}
    for e in entries:
        if device_id and e.device_id == device_id:
            by.setdefault(e.user_id, []).append(e)
    return [e.id for theirs in by.values() for e in sorted(theirs, key=lambda e: e.received_at, reverse=True)[:A_LOT]]


def _known_in(warehouse_id: uuid.UUID):
    """The products a branch has counted."""
    return select(WarehouseProductStatus.product_id).where(
        WarehouseProductStatus.warehouse_id == warehouse_id, WarehouseProductStatus.status == "tracked")


# Services have no stock, and what the owner marked as never counted is left alone.
COUNTABLE = and_(Product.is_active.is_(True), Product.kind != stock.SERVICE, Product.never_count.is_(False))


def in_scope(s: Stocktake):
    """The products a stocktake sets out to count; one outside it that is scanned joins in. True or false, never
    NULL: a product with no category or shelf isn't in one."""
    where = [COUNTABLE]
    if s.scope == "category":
        where.append(Product.category_id == s.category_id)
    elif s.scope == "shelf":
        where.append(Product.shelf_number == s.shelf)
    elif s.scope == "uncounted":
        where.append(Product.id.not_in(_known_in(s.warehouse_id)))
    return func.coalesce(and_(*where), false())


async def products(db: AsyncSession, stocktake_id: uuid.UUID, user, device_id: uuid.UUID | None = None) -> dict:
    """What the counting screen shows and keeps on the device: every product it may meet (`planned`: those
    this stocktake set out to count), what each person counted and the round each is in. Never a cost or a value; the recorded number only for who approves, or
    when the owner lets the counters see it (`shows_recorded`), and None if it was never counted here.
    `elsewhere`: how much of this person's own number is from phones other than this one.
    `has`: the phone's last entries that are in these numbers, so it doesn't add one it still holds."""
    s = await find(db, stocktake_id)
    entries, now_in = await _entries(db, s.id), await rounds(db, s.id)
    done = tally(entries, now_in)
    rows = (await db.execute(select(
        Product.id, Product.name, Product.name_en, Product.code, Product.barcode, Product.unit, Product.shelf_number,
        Product.category_id, in_scope(s).label("planned")).where(or_(COUNTABLE, Product.id.in_(done))).order_by(Product.name, Product.id))).all()
    shows, recorded = s.show_recorded or can(user, APPROVE), {}
    if shows:
        recorded = dict((await db.execute(select(StockBalance.product_id, StockBalance.qty).where(
            StockBalance.warehouse_id == s.warehouse_id, StockBalance.product_id.in_(_known_in(s.warehouse_id))))).tuples().all())
    more: dict[uuid.UUID, list[str]] = {}
    for product_id, barcode in (await db.execute(select(ProductBarcode.product_id, ProductBarcode.barcode))).all():
        more.setdefault(product_id, []).append(barcode)
    return {"now": datetime.now(UTC), "shows_recorded": shows, "has": _last_of(entries, device_id), "products": [
        {**r._mapping, "barcodes": more.get(r.id, []), "round": now_in.get(r.id, 0), "recorded": recorded.get(r.id),
         "counted": done[r.id].by_person if r.id in done else {}, "last_at": done[r.id].last_at if r.id in done else None,
         "elsewhere": {user.id: q} if r.id in done and (q := done[r.id].elsewhere(user.id, device_id)) else {}} for r in rows]}


async def people(db: AsyncSession, stocktake_id: uuid.UUID) -> list[dict]:
    """Who counted. One is done when all their phones are."""
    phones = select(StocktakeDevice.user_id, case((func.bool_and(StocktakeDevice.done_at.is_not(None)), func.max(StocktakeDevice.done_at))).label("done_at")).where(
        StocktakeDevice.stocktake_id == stocktake_id).group_by(StocktakeDevice.user_id).subquery()
    return [dict(r._mapping) for r in (await db.execute(select(
        StocktakePerson.user_id, User.full_name, StocktakePerson.last_entry_at, phones.c.done_at)
        .outerjoin(phones, phones.c.user_id == StocktakePerson.user_id).join(User, User.id == StocktakePerson.user_id).where(StocktakePerson.stocktake_id == stocktake_id)
        .order_by(StocktakePerson.joined_at))).all()]


async def here(db: AsyncSession, stocktake_id: uuid.UUID, data, user) -> None:
    """A phone with the count open says so; nothing to note once it is closed."""
    s = await find(db, stocktake_id, lock="share")
    if s.status == OPEN:
        await devices.seen(db, s.id, (user.id, data.device_id), kind=data.device_kind, waiting=data.waiting, opened=data.opened)
        await devices.holds(db, s.id, data.device_id, {o.user_id: o.waiting for o in data.others if o.user_id != user.id})


async def done(db: AsyncSession, stocktake_id: uuid.UUID, user_id: uuid.UUID, device_id: uuid.UUID | None = None) -> None:
    s = await find(db, stocktake_id, lock="share")
    must_be_open(s)
    await devices.done(db, s.id, (user_id, device_id or devices.UNNAMED))


async def recount(db: AsyncSession, stocktake_id: uuid.UUID, product_id: uuid.UUID, user) -> int:
    """A new round for a product: what was counted stays in the record and stops counting, also what a
    device still holds from the old round."""
    s = await find(db, stocktake_id, lock="share")
    must_be_open(s)
    if await db.get(Product, product_id) is None:
        raise NotFoundError("الصنف غير موجود")
    line = insert(StocktakeLine).values(stocktake_id=s.id, product_id=product_id, round=1)
    number = await db.scalar(line.on_conflict_do_update(
        index_elements=[StocktakeLine.stocktake_id, StocktakeLine.product_id],
        set_={"round": StocktakeLine.round + 1, "decision": None}).returning(StocktakeLine.round))
    await log(db, "stocktake", "recount", user.id, user.full_name, s.id, {"product_id": str(product_id), "round": number},
              f"إعادة عد صنف في جرد رقم {s.number}", branch_id=s.warehouse_id)
    return number


async def cancel(db: AsyncSession, stocktake_id: uuid.UUID, user) -> Stocktake:
    """Changes no stock. Products added while counting stay."""
    s = await find(db, stocktake_id, lock="update")
    must_be_open(s)
    s.status, s.closed_by, s.closed_at = CANCELLED, user.id, datetime.now(UTC)
    await log(db, "stocktake", "cancel", user.id, user.full_name, s.id, {"number": s.number}, f"إلغاء جرد رقم {s.number}",
              branch_id=s.warehouse_id)
    await db.flush()
    return s
