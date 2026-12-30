"""Warehouses: adding, updating, deactivating and resetting the stock of one. Callers commit."""
import uuid

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.stock_balance import StockBalance
from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.catalog.plans import UNLIMITED_FROM
from app.core.exceptions import BusinessError, ConflictError, NotFoundError
from app.framework.settings import Refused
from app.platform.audit.service import changed, log as audit_log
from app.platform.auth.models.user import User
from app.platform.auth.services.branches import assign_only_branch, branches_of_users, opened_a_second
from app.platform.settings import business_profile
from app.platform.tenancy.context import bound_tenant_id
from app.platform.tenancy.models import Tenant

RESET_LIMIT = 1000
MAIN_BRANCH = "الفرع الرئيسي"


async def ensure_main_branch(db: AsyncSession) -> Warehouse | None:
    """A new workspace's one branch, so it can receive stock and sell from the first minute. The
    shop's own, not sample data. Nothing when the workspace already has a branch."""
    await db.flush()
    if await db.scalar(select(Warehouse.id).where(Warehouse.tenant_id == bound_tenant_id()).limit(1)):
        return None
    w = Warehouse(code="WH1", name=MAIN_BRANCH, warehouse_type="showroom")
    db.add(w)
    await db.flush()
    return w


async def create(db: AsyncSession, *, name: str, warehouse_type: str, user, code: str | None = None,
                 address: str = "", phone: str = "") -> Warehouse:
    """Add a warehouse (a branch): within the plan's branch limit, with a code no other warehouse
    of the workspace uses (the next free one when none is given). Recorded in the audit log. The caller
    checks `settings`."""
    if user.tenant_id:
        from app.platform.billing.services.plan_gating import check_branch_creation_limit

        await check_branch_creation_limit(db, user.tenant_id)
    if code:
        await ensure_code_free(db, code)
    code = code or await next_code(db)
    w = Warehouse(code=code, name=name, warehouse_type=warehouse_type, address=address.strip(), phone=_phone(phone))
    db.add(w)
    await db.flush()
    await assign_only_branch(db)  # a shop's first branch: whoever was added before it works there
    await opened_a_second(db, user)
    await audit_log(db, "warehouse", "create", user.id, user.full_name, w.id,
                    {"code": code, "name": name, "warehouse_type": warehouse_type}, f"إضافة المخزن {name}", branch_id=w.id)
    return w


async def next_code(db: AsyncSession) -> str:
    """WH2 after WH1: the first number no warehouse of the workspace has."""
    taken = set((await db.scalars(select(Warehouse.code))).all())
    return next(code for n in range(1, len(taken) + 2) if (code := f"WH{n}") not in taken)


def _phone(value: str) -> str:
    if not business_profile.is_phone(value := value.strip()) and value:
        raise Refused({"phone": business_profile.PROBLEMS["phone"]})
    return value


async def branches(db: AsyncSession) -> dict:
    """Every branch and store, stopped ones last, with who works in each and what it still holds; and how
    many the plan has."""
    rows = (await db.scalars(select(Warehouse).order_by(Warehouse.is_active.desc(), Warehouse.created_at, Warehouse.code))).all()
    held = dict((await db.execute(select(StockBalance.warehouse_id, func.count()).where(StockBalance.qty != 0)
                                  .group_by(StockBalance.warehouse_id))).tuples().all())
    open_in = set((await db.scalars(text("SELECT warehouse_id FROM shifts WHERE tenant_id = :t AND status = 'open'"),
                                    {"t": bound_tenant_id()})).all())
    work = await branches_of_users(db)
    people = [(name or login, work[uid]) for uid, name, login in (await db.execute(
        select(User.id, User.full_name, User.username).where(User.id.in_(work), User.is_active.is_(True)).order_by(User.is_manager.desc(), User.created_at))).all()]
    from app.platform.billing.services.plan_gating import get_plan_limits

    limit = get_plan_limits(await db.scalar(select(Tenant.plan).where(Tenant.id == bound_tenant_id())))["max_branches"]
    return {"limit": None if limit >= UNLIMITED_FROM["max_branches"] else limit, "branches": [
        {**{key: getattr(w, key) for key in ("id", "code", "name", "warehouse_type", "is_active", "address", "phone", "is_demo")},
         "people": [name for name, at in people if at["all_branches"] or str(w.id) in {b["id"] for b in at["branches"]}],
         "stock": held.get(w.id, 0), "open_shift": w.id in open_in} for w in rows]}


async def free_code(db: AsyncSession, base: str) -> str:
    """`base`, or `base-2`, `base-3`... : the first code no warehouse of the workspace uses yet."""
    taken = set((await db.execute(select(Warehouse.code).where(Warehouse.code.like(f"{base}%")))).scalars().all())
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


async def deactivate(db: AsyncSession, warehouse_id: uuid.UUID, user) -> None:
    """A warehouse with movements, sales or shifts can't be removed; otherwise it is deactivated."""
    w = (await db.execute(select(Warehouse).where(Warehouse.id == warehouse_id))).scalar_one_or_none()
    if not w:
        raise NotFoundError()
    counts = {}
    for table in ("stock_movements", "sales", "shifts"):
        counts[table] = await db.scalar(text(f"SELECT COUNT(*) FROM {table} WHERE tenant_id = :tid AND warehouse_id = :id"),
                                        {"tid": bound_tenant_id(), "id": warehouse_id}) or 0
    if sum(counts.values()):
        raise BusinessError(
            f"لا يمكن حذف هذا المخزن — يحتوي على {counts['stock_movements']} حركة مخزون، {counts['sales']} فاتورة بيع، "
            f"و{counts['shifts']} شيفت. يرجى حذف البيانات المرتبطة أولاً."
        )
    w.is_active = False
    await audit_log(db, "warehouse", "deactivate", user.id, user.full_name, warehouse_id, {"name": w.name}, f"تعطيل المخزن {w.name}",
                    branch_id=warehouse_id)


async def ensure_can_deactivate(db: AsyncSession, w: Warehouse) -> None:
    """A warehouse that still holds stock (or has an open shift) can't be stopped: move or adjust the
    stock first. A negative balance counts too."""
    held = await db.scalar(text(
        "SELECT COUNT(*) FROM stock_balances WHERE tenant_id = :tid AND warehouse_id = :id AND qty <> 0"),
        {"tid": bound_tenant_id(), "id": w.id}) or 0
    if held:
        raise ConflictError(f"لا يمكن إيقاف المخزن «{w.name}» وبه رصيد لـ {held} صنف — "
                            "حوّل البضاعة إلى مخزن آخر أو سوِّ الرصيد أولاً")
    if await db.scalar(text("SELECT 1 FROM stock_transfers WHERE tenant_id = :tid AND :id IN (from_warehouse_id, to_warehouse_id) "
                            "AND status IN ('sent', 'partly', 'short') LIMIT 1"), {"tid": bound_tenant_id(), "id": w.id}):
        raise ConflictError(f"فيه بضاعة في الطريق من «{w.name}» أو ليه. استلمها أو الغي تحويلها الأول.")
    shifts = await db.scalar(text(
        "SELECT COUNT(*) FROM shifts WHERE tenant_id = :tid AND warehouse_id = :id AND status = 'open'"),
        {"tid": bound_tenant_id(), "id": w.id}) or 0
    if shifts:
        raise ConflictError(f"لا يمكن إيقاف المخزن «{w.name}» وبه وردية مفتوحة — أغلق الوردية أولاً")


async def update(db: AsyncSession, warehouse_id: uuid.UUID, data, user) -> Warehouse:
    """Rename, recode or (de)activate a warehouse. Codes are unique in the workspace."""
    w = (await db.execute(select(Warehouse).where(Warehouse.id == warehouse_id))).scalar_one_or_none()
    if not w:
        raise NotFoundError("المخزن غير موجود")
    changes = data.model_dump(exclude_none=True)
    if "phone" in changes:
        changes["phone"] = _phone(changes["phone"])
    if "code" in changes and changes["code"] != w.code:
        await ensure_code_free(db, changes["code"], exclude=w.id)
    if changes.get("is_active") is False and w.is_active:
        await ensure_can_deactivate(db, w)
    if changes.get("is_active") is True and not w.is_active and w.tenant_id:
        # Bringing one back counts against the plan's branches like adding one.
        from app.platform.billing.services.plan_gating import check_branch_creation_limit

        await check_branch_creation_limit(db, w.tenant_id)
    what = changed({k: getattr(w, k) for k in changes}, changes)
    for k, v in changes.items():
        setattr(w, k, v)
    if what:
        await audit_log(db, "warehouse", "update", user.id, user.full_name, w.id, what, f"تعديل المخزن {w.name}", branch_id=w.id)
    return w


async def ensure_code_free(db: AsyncSession, code: str, exclude: uuid.UUID | None = None) -> None:
    taken = await db.scalar(select(Warehouse.id).where(Warehouse.code == code, Warehouse.id != exclude)
                            if exclude else select(Warehouse.id).where(Warehouse.code == code))
    if taken:
        raise ConflictError(f"كود المخزن «{code}» مستخدم لمخزن آخر")


# Movements a reset may remove: stock entered by hand while the warehouse is being set up. Anything
# from a document (sales, purchases, returns) or a transfer (its other half is in another warehouse)
# is part of the books (ADR-014 D4).
RESETTABLE_TYPES = ("opening_stock", "adjustment_in", "adjustment_out", "damage")


async def reset_stock(db: AsyncSession, warehouse_id: uuid.UUID, user) -> int:
    """Delete a warehouse's stock movements and balances (a fresh start while it is being set up).
    Allowed only while every movement there was entered by hand (opening stock, adjustments, damage)
    and none is in the ledger: modules that follow stock (accounting) refuse through the
    `stock.resetting` event when one is posted or the books have started. The workspace average cost
    of the products concerned is rebuilt from their remaining movements. Recorded in the audit log."""
    from app.activities.general.modules.inventory.services.stock import recompute_avg_cost
    from app.framework.events import notify

    w = (await db.execute(select(Warehouse).where(Warehouse.id == warehouse_id))).scalar_one_or_none()
    if not w:
        raise NotFoundError("المخزن غير موجود")
    used = (await db.execute(text(
        "SELECT COUNT(*) FROM stock_movements WHERE tenant_id = :tid AND warehouse_id = :wid "
        "AND (sale_id IS NOT NULL OR purchase_id IS NOT NULL OR movement_type::text <> ALL(:kinds))"
    ), {"tid": bound_tenant_id(), "wid": warehouse_id, "kinds": list(RESETTABLE_TYPES)})).scalar() or 0
    if used:
        raise ConflictError("لا يمكن تصفير مخزون هذا المخزن بعد تسجيل مبيعات أو مشتريات أو مرتجعات أو تحويلات عليه — "
                            "استخدم تسوية المخزون لتصحيح الكميات")
    count = (await db.execute(text("SELECT COUNT(*) FROM stock_movements WHERE tenant_id = :tid AND warehouse_id = :wid"),
                              {"tid": bound_tenant_id(), "wid": warehouse_id})).scalar() or 0
    if count > RESET_LIMIT:
        raise BusinessError(f"لا يمكن إعادة تعيين {count} حركة — تجاوز الحد الأقصى ({RESET_LIMIT})")
    rows = (await db.execute(text(
        "SELECT id, product_id FROM stock_movements WHERE tenant_id = :tid AND warehouse_id = :wid"),
        {"tid": bound_tenant_id(), "wid": warehouse_id})).all()
    await notify("stock.resetting", db, warehouse_id=warehouse_id, movement_ids=[r.id for r in rows], user_id=user.id)
    products = sorted({r.product_id for r in rows}, key=str)
    for table in ("stock_movements", "stock_balances", "warehouse_product_status"):
        await db.execute(text(f"DELETE FROM {table} WHERE tenant_id = :tid AND warehouse_id = :wid"),
                         {"tid": bound_tenant_id(), "wid": warehouse_id})
    for pid in products:
        await recompute_avg_cost(db, pid)
    if products:
        await db.execute(text("""
            UPDATE products SET stock_status = 'untracked'
            WHERE id = ANY(:ids)
              AND NOT EXISTS (SELECT 1 FROM warehouse_product_status s WHERE s.product_id = products.id AND s.status = 'tracked')
        """), {"ids": products})
    await audit_log(db, "warehouse", "reset_stock", user.id, user.full_name, warehouse_id,
                    {"movements_deleted": count}, f"تصفير مخزون المخزن ({count} حركة)", branch_id=warehouse_id)
    return count
