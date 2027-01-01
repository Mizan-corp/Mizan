"""What the server decides about a sale, whatever the client sent (production readiness, Phase A).

- SAL-1: prices are the product's (retail or wholesale) unless the POS setting
  `allow_price_override` is on and the user holds `sales:override_price`; discounts follow
  `sales:discount` and the role's maximum (discounts.py); selling more than the stock follows the inventory
  setting `prevent_negative_stock` and `sales:negative_stock`. No flag from the client changes
  any of this.
- A product with no price isn't sold: a line is charged more than 0, whatever its document.
- SAL-3: the shift a sale goes into is the user's own open shift in the sale's branch; cash
  needs one, and the POS setting `require_active_shift` asks for one for every sale.
- SAL-9: ids from the request are found in the workspace (404 in Arabic) before anything is
  written.
"""
import uuid
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.finance.services import accounts
from app.activities.general.modules.inventory.services.small_unit import PRICED, prices
from app.core.exceptions import BusinessError, NotFoundError


def _truthy(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


async def module_setting(db: AsyncSession, module_id: str, key: str, default):
    """A module's setting in this workspace (its manifest default when never saved)."""
    from app.framework.loader import registry

    try:
        values = (await registry.get_settings(db, module_id))["values"]
    except KeyError:
        return default
    return values.get(key, default)


async def setting_on(db: AsyncSession, module_id: str, key: str, default: bool) -> bool:
    return _truthy(await module_setting(db, module_id, key, default))


async def load_actor(db: AsyncSession, user_id: uuid.UUID, actor=None):
    """The user acting, with the permissions of the role they act as."""
    from app.platform.auth.models.user import User
    from app.platform.permissions.access import load_acting

    user = actor if actor is not None and actor.id == user_id else await db.get(User, user_id)
    if user is None:
        raise NotFoundError("المستخدم غير موجود")
    if getattr(user, "effective_permissions", None) is None:
        await load_acting(db, user)
    return user


def can(user, *perms: str) -> bool:
    from app.platform.permissions.access import can as _can

    return _can(user, *perms)


async def check_references(db: AsyncSession, *, warehouse_id=None, customer_id=None, wallet_ids=(), chosen_by=None) -> None:
    """The branch, customer and wallets named by a sale exist in this workspace, and `chosen_by` may use the wallets."""
    if warehouse_id is not None:
        found = (await db.execute(text("SELECT is_active FROM warehouses WHERE id = :id"), {"id": warehouse_id})).first()
        if found is None:
            raise NotFoundError("الفرع غير موجود")
        if found.is_active is False:
            raise BusinessError("هذا الفرع موقوف")
    if customer_id is not None:
        if (await db.execute(text("SELECT 1 FROM customers WHERE id = :id"), {"id": customer_id})).first() is None:
            raise NotFoundError("العميل غير موجود")
    for wallet_id in {w for w in wallet_ids if w}:
        found = (await db.execute(text("SELECT is_active FROM payment_wallets WHERE id = :id"), {"id": wallet_id})).first()
        if found is None:
            raise NotFoundError("المحفظة غير موجودة")
        if found.is_active is False:
            raise BusinessError("هذه المحفظة موقوفة")
    if chosen_by is not None:
        await accounts.must_reach(db, chosen_by, *wallet_ids)


def _listed_price(product, sale_mode, small: bool = False) -> Decimal:
    retail, wholesale = prices(product, small)
    if str(getattr(sale_mode, "value", sale_mode)) == "wholesale" and wholesale > 0:
        return wholesale
    return retail


def _refuse_unpriced(names, actor) -> None:
    """0 is how a price that was never set is stored, so a line charged 0 is refused; a gift keeps its
    price and takes a discount."""
    if not names:
        return
    who = "حط له سعر من المنتجات الأول." if can(actor, "inventory") else "اطلب من المدير يحط له سعر من المنتجات."
    raise BusinessError(f"«{'» و«'.join(names)}» لسه من غير سعر، فما ينفعش يتباع. {who}")


def _refuse_zero(names) -> None:
    if names:
        raise BusinessError(f"«{'» و«'.join(names)}» ما يتباعش بصفر. لو هدية، سيب سعره واعمل عليه خصم.")


def _charged_nothing(price) -> bool:
    return Decimal(str(price or 0)).quantize(Decimal("0.01"), ROUND_HALF_UP) <= 0


async def check_document_priced(db: AsyncSession, items, sale_mode, actor) -> None:
    """The lines of a quotation or a draft saved before its products had to have a price, when it
    becomes an invoice."""
    ids = list({i.product_id for i in items if _charged_nothing(i.unit_price)})
    if not ids:
        return
    rows = (await db.execute(text("SELECT name, retail_price, wholesale_price FROM products WHERE id = ANY(:ids) "
                                  "ORDER BY name"), {"ids": ids})).all()
    _refuse_unpriced([r.name for r in rows if _listed_price(r, sale_mode) <= 0], actor)
    raise BusinessError(f"«{'» و«'.join(r.name for r in rows)}» مكتوب هنا بصفر. عدّل المستند وحط سعره الأول.")


async def fill_listed_prices(db: AsyncSession, items, sale_mode) -> None:
    """Lines sent without a price (an edited draft or quotation) take the product's price now."""
    missing = [i for i in items if i.unit_price is None]
    if not missing:
        return
    rows = {r.id: r for r in (await db.execute(text(
        f"SELECT id, name, {PRICED} FROM products WHERE id = ANY(:ids)"
    ), {"ids": list({i.product_id for i in missing})})).all()}
    for item in missing:
        product = rows.get(item.product_id)
        if product is None:
            raise NotFoundError("الصنف غير موجود")
        item.unit_price = _listed_price(product, sale_mode, getattr(item, "small", False))


class PriceChanged(BusinessError):
    """A saved sale at a price the shop had given the till and has changed since, sent too late to be taken at it.
    The cashier did nothing wrong: they are told what changed and what to do, `en` on an English till. `sold`: what was
    charged for a service that started from `was`; `starts`: it starts from `now` today."""

    def __init__(self, name: str, was: Decimal, now: Decimal, *, sold: Decimal | None = None, starts: bool = False):
        before = f"{was:.2f}" if sold is None else f"بيبدأ من {was:.2f} واتباع بـ {sold:.2f}"
        before_en = f"it was {was:.2f}" if sold is None else f"it started from {was:.2f}, was sold at {sold:.2f}"
        super().__init__(f"سعر «{name}» اتغيّر بعد البيعة: كان {before} وبقى {'بيبدأ من ' if starts else ''}{now:.2f}. "
                         "عشان الفاتورة تتبعت بسعرها، اطلب من المدير يفعّل "
                         "«البيع بسعر غير سعر الصنف» في إعدادات الكاشير ويديك صلاحيته، وبعدها دوس «إعادة الإرسال».")
        self.en = (f"The price of “{name}” changed after this sale: {before_en} and {'now starts from' if starts else 'is now'} {now:.2f}. "
                   "To send the sale at its own price, ask the manager to turn on “Sell at a price other than the item's” in the Till settings and to give you that "
                   "permission, then press “Send again”.")


async def check_prices(db: AsyncSession, items, sale_mode, invoice_discount, actor) -> list[dict]:
    """Every line is a product of this workspace sold at its price, and discounts are allowed
    (SAL-1). `items` have product_id, unit_price and discount. A till that lost its connection sold at
    the price of its last sync, which its signed offer proves. The lines sold at another price, as the
    audit trail keeps them: a service that starts from its price isn't one when it costs more this time, which
    `start_prices` keeps on its line."""
    from app.activities.general.modules.pos.offline import given_price, given_start, offered_price

    ids = list({i.product_id for i in items})
    rows = {r.id: r for r in (await db.execute(text(
        f"SELECT id, name, {PRICED}, price_from FROM products WHERE id = ANY(:ids)"
    ), {"ids": ids})).all()}
    override = None
    unpriced, zero = [], []
    other: list[dict] = []
    for item in items:
        product = rows.get(item.product_id)
        if product is None:
            raise NotFoundError("الصنف غير موجود")
        listed = _listed_price(product, sale_mode, getattr(item, "small", False))
        price = Decimal(str(item.unit_price))
        wholesale = str(getattr(sale_mode, "value", sale_mode)) == "wholesale"
        offered, started = offered_price(item, wholesale), given_start(item, wholesale)
        if any(start and price > start for start in (product.price_from and listed, started and offered)):
            continue
        if price != listed and price != offered:
            if override is None:
                override = (await setting_on(db, "pos", "allow_price_override", False)
                            and can(actor, "sales:override_price"))
            if not override and listed <= 0:
                unpriced.append(product.name)
                continue
            if not override and started is not None and price >= started:
                raise PriceChanged(product.name, started, listed, sold=price, starts=product.price_from)
            if not override and price == given_price(item, wholesale):
                raise PriceChanged(product.name, price, listed, starts=product.price_from)
            if not override:
                raise BusinessError(
                    f"«{product.name}» بتبدأ من {listed:.2f}. البيع بأقل منه ({price:.2f}) يحتاج تفعيل «البيع بسعر غير سعر الصنف» في "
                    "إعدادات الكاشير، وصلاحيته" if product.price_from else
                    f"سعر «{product.name}» هو {listed:.2f} — البيع بسعر آخر ({price:.2f}) يحتاج تفعيل "
                    "«البيع بسعر غير سعر الصنف» في إعدادات الكاشير، وصلاحيته")
            if _charged_nothing(price):
                (unpriced if listed <= 0 else zero).append(product.name)
            other.append({"product": product.name, "from": f"{listed.normalize():f}", "to": f"{price.normalize():f}"})
        elif _charged_nothing(price) and listed <= 0:
            unpriced.append(product.name)
    _refuse_unpriced(list(dict.fromkeys(unpriced)), actor)
    _refuse_zero(list(dict.fromkeys(zero)))
    from app.activities.general.modules.sales.services import discounts

    await discounts.check(db, [(rows[i.product_id].name, Decimal(str(i.qty)) * Decimal(str(i.unit_price)), Decimal(str(i.discount or 0)))
                               for i in items], Decimal(str(invoice_discount or 0)), actor)
    return other


async def start_prices(db: AsyncSession, items, sale_mode) -> list[Decimal | None]:
    """Of each line: where its service started from, for the line to keep beside what was charged; None when it is the
    same, or its price isn't one that starts from somewhere. A till that lost its connection sold from the start it was given."""
    from app.activities.general.modules.pos.offline import given_price, given_start

    wholesale = str(getattr(sale_mode, "value", sale_mode)) == "wholesale"
    rows = {r.id: _listed_price(r, sale_mode) for r in (await db.execute(text(
        "SELECT id, retail_price, wholesale_price FROM products WHERE id = ANY(:ids) AND price_from"),
        {"ids": list({i.product_id for i in items})})).all()}
    starts = [given_start(i, wholesale) or (rows.get(i.product_id) if i.unit_price != given_price(i, wholesale) else None) for i in items]
    return [start if start != i.unit_price else None for i, start in zip(items, starts, strict=True)]


def totals(items, invoice_discount) -> tuple[Decimal, Decimal, Decimal]:
    """(gross, net, line discounts) of a sale; the net can't be below zero."""
    gross = sum((Decimal(str(i.qty)) * Decimal(str(i.unit_price)) for i in items), Decimal("0"))
    line_discounts = sum((Decimal(str(i.discount or 0)) for i in items), Decimal("0"))
    net = gross - line_discounts - Decimal(str(invoice_discount or 0))
    if net.quantize(Decimal("0.01"), ROUND_HALF_UP) < 0:  # a whole line off is rounded as its price is
        raise BusinessError("الخصم أكبر من إجمالي الفاتورة")
    return gross, net, line_discounts


async def negative_stock_allowed(db: AsyncSession, actor) -> bool:
    """Selling more than the branch holds: only when the workspace doesn't prevent it, or for a
    user holding `sales:negative_stock`."""
    if not await setting_on(db, "inventory", "prevent_negative_stock", True):
        return True
    return can(actor, "sales:negative_stock")


def cash_involved(*, payments=None, is_credit=False, paid_amount=None, wallet_id=None, payment_method="cash") -> bool:
    """Whether part of a sale is paid in cash (the money then goes into a drawer)."""
    if payments:
        return any(p.method == "cash" for p in payments)
    if is_credit:
        return bool(paid_amount and Decimal(str(paid_amount)) > 0)
    if wallet_id:
        return False
    return (payment_method or "cash") == "cash"


async def sale_shift(db: AsyncSession, user_id: uuid.UUID, warehouse_id: uuid.UUID, shift_id: uuid.UUID | None,
                     *, cash: bool, require_setting: bool = True, sold_at=None) -> uuid.UUID | None:
    """The shift a sale goes into: the one named, if it is the user's, open and in the sale's
    branch; otherwise the user's open shift in that branch. Cash can't be taken without one; with
    `require_active_shift` on (the default), no sale can. The shift row is share-locked so it
    can't be closed while the sale is written.
    `sold_at` is the till's time for a sale sent later. Its shift may have closed since: made before that, its
    cash was in the drawer when it was counted, and it goes on that shift (pos/recount.py corrects the
    difference); made after, it goes into the open one."""
    from app.activities.general.modules.pos.models import Shift, ShiftStatus
    from app.activities.general.modules.pos.offline import SLACK

    if shift_id is not None:
        # A closed shift stays closed, and is written to: locked for that from the start, as two sales sharing
        # the lock would each wait for the other.
        closed = await db.scalar(select(Shift.status).where(Shift.id == shift_id)) == ShiftStatus.closed
        shift = (await db.execute(select(Shift).where(Shift.id == shift_id).with_for_update(read=not closed)
                                  .execution_options(populate_existing=True))).scalar_one_or_none()
        if shift is None:
            raise NotFoundError("الوردية غير موجودة")
        if shift.cashier_id != user_id:
            raise BusinessError("هذه الوردية لا تخصك")
        if shift.status != ShiftStatus.open and sold_at is None:
            raise BusinessError("هذه الوردية مغلقة — افتح وردية جديدة")
        if shift.warehouse_id != warehouse_id:
            raise BusinessError("هذه الوردية مفتوحة في فرع غير فرع الفاتورة")
        if shift.status == ShiftStatus.open:
            return shift.id
        # The shift's own times bound it, however long the till was away: the 7 days are for the sale's date (sold_at.py).
        if shift.closed_at and shift.started_at - SLACK <= sold_at <= shift.closed_at:
            return shift.id
    found = (await db.execute(
        select(Shift.id).where(Shift.cashier_id == user_id, Shift.warehouse_id == warehouse_id,
                               Shift.status == ShiftStatus.open)
        .order_by(Shift.started_at.desc()).limit(1).with_for_update(read=True)
    )).scalar_one_or_none()
    if found is not None:
        return found
    if cash:
        raise BusinessError("لا توجد وردية مفتوحة لك في هذا الفرع — افتح وردية لتسجيل النقدية")
    if require_setting and await setting_on(db, "pos", "require_active_shift", True):
        raise BusinessError("إعدادات نقطة البيع تشترط وردية مفتوحة للبيع — افتح وردية أولاً")
    return None
