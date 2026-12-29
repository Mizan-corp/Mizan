"""How much a user may take off a sale. The permission `sales:discount` lets a role give discounts, and
each role has a maximum, a percentage of the goods: of each line for a line's discount, and of the whole
sale for everything taken off it. The server checks both, whatever the till showed.

Maximums are per workspace (`store_settings`, key `discount_limits`: role code -> percent). A role never
given one has none to give, except those who may sell at another price anyway (`sales:override_price`:
managers): theirs is 100%, as it was.
"""
import json
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.services import checks
from app.core.exceptions import BusinessError
from app.framework.settings import Refused
from app.platform.permissions.access import made_from
from app.platform.tenancy.context import bound_tenant_id

PERMISSION = "sales:discount"
SETTING = "discount_limits"
FULL = Decimal(100)
_CENT = Decimal("0.01")


def cents(value: Decimal) -> Decimal:
    return value.quantize(_CENT, ROUND_HALF_UP)


async def saved_limits(db: AsyncSession) -> dict[str, Decimal]:
    raw = await db.scalar(text("SELECT value FROM store_settings WHERE tenant_id = :t AND key = :k"),
                          {"t": bound_tenant_id(), "k": SETTING})
    try:
        return {str(k): Decimal(str(v)) for k, v in json.loads(raw or "{}").items()}
    except (ValueError, AttributeError, InvalidOperation):
        return {}


def limit_for(role: dict, saved: dict[str, Decimal]) -> Decimal:
    """A role's maximum, whether or not it holds the permission. Someone's own role follows the one it was
    made from until it gets its own."""
    code, grants = role["code"], role["grants"] or []
    for key in (code, made_from(code)):
        if key in saved:
            return saved[key]
    return FULL if "sales:override_price" in grants else Decimal(0)


async def limit_of(db: AsyncSession, actor) -> Decimal:
    """What `actor` may take off, in percent: 0 without the permission, or while the sales setting
    `allow_manual_discount` is off (but for who may sell at another price)."""
    role = getattr(actor, "acting_role", None)
    if not role or not checks.can(actor, PERMISSION):
        return Decimal(0)
    if not checks.can(actor, "sales:override_price") and not await checks.setting_on(db, "sales", "allow_manual_discount", True):
        return Decimal(0)
    return limit_for(role, await saved_limits(db))


async def check(db: AsyncSession, lines: list[tuple[str, Decimal, Decimal]], invoice_discount: Decimal, actor) -> None:
    """`lines`: (name, quantity × price, discount). Each maximum is rounded to the piastre, as the
    discount itself is, so «10%» is never refused for a fraction of a piastre."""
    total = sum((d for _, _, d in lines), Decimal(0)) + invoice_discount
    if total <= 0:
        return
    limit = await limit_of(db, actor)
    if limit <= 0:
        raise BusinessError("دورك لا يسمح بالخصم. صاحب المحل يحدد لكل دور أقصى خصم من «الموظفين والصلاحيات»، في «الأدوار»")
    if limit >= FULL:
        return
    shown = f"{limit.normalize():f}"
    allowed = Decimal(0)
    for name, amount, discount in lines:
        most = cents(amount * limit / FULL)
        allowed += most
        if discount > most:
            raise BusinessError(f"خصم «{name}» أكبر من أقصى خصم لدورك ({shown}%): {most:.2f} على هذا الصنف")
    allowed = max(allowed, cents(sum((a for _, a, _ in lines), Decimal(0)) * limit / FULL))
    if total > allowed:
        raise BusinessError(f"الخصم على الفاتورة أكبر من أقصى خصم لدورك ({shown}%): {allowed:.2f} على هذه الفاتورة")


async def limits(db: AsyncSession) -> dict[str, Decimal]:
    """{role code: its maximum}, for the roles that may give discounts."""
    from app.platform.permissions.access import available_roles

    saved = await saved_limits(db)
    return {r["code"]: limit_for(r, saved) for r in await available_roles(db) if PERMISSION in (r["grants"] or [])}


async def set_limits(db: AsyncSession, wanted: dict[str, Decimal], user) -> None:
    """Set these roles' maximums; the others keep theirs. Nobody gives more than their own role may (Refused, by
    the setting's name for that role). The caller commits."""
    mine = await limit_of(db, user)
    most = f"{mine.normalize():f}"
    wrong = {f"{SETTING}@{code}": (f"أقصى خصم لدورك إنت {most}%، وماينفعش تسمح بأكتر منه.", f"Your own limit is {most}%, and you can't allow more.")
             if percent > mine else ("رقمين بعد العلامة بالكتير.", "Two decimals at most.")
             for code, percent in wanted.items() if percent > mine or percent != cents(percent)}
    if wrong:
        raise Refused(wrong)
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"{SETTING}:{bound_tenant_id()}"})
    values = {**await saved_limits(db), **wanted}
    await db.execute(text(
        "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (gen_random_uuid(), :t, :k, :v) "
        "ON CONFLICT (tenant_id, key) DO UPDATE SET value = EXCLUDED.value"
    ), {"t": bound_tenant_id(), "k": SETTING, "v": json.dumps({k: f"{v.normalize():f}" for k, v in values.items()})})
