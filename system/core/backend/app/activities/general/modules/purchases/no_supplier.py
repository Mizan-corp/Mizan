"""An order without a supplier: goods bought for cash. What it brings is paid in full when it's received, since the
rest would be owed to nobody. A supplier can be put on it with a receipt, or after it: what earlier receipts left
unpaid (before that was refused) goes on their account then, dated that day. Those receipts keep no supplier: the
cash flow report counts what was paid with them as a purchase without one.
"""
import uuid
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessError
from app.framework.events import notify
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User

# What an order's receipts left owed to nobody. `po`: the order's id, in the query around it.
LEFT_SQL = """COALESCE((SELECT SUM(r.total - r.amount_paid) FROM purchase_receipts r
                        WHERE r.tenant_id = {po}.tenant_id AND r.po_id = {po}.id AND r.supplier_id IS NULL), 0)"""


def someone_is_owed(supplier_id: uuid.UUID | None, total: Decimal, paid: Decimal) -> None:
    if supplier_id is None and paid < total:
        raise BusinessError(f"الأمر ده من غير مورد، والباقي {total - paid} ج.م مش هيتسجل على حد. "
                            f"ادفع القيمة كلها ({total} ج.م)، أو اختار المورد.")


async def choose(db: AsyncSession, po, supplier_id: uuid.UUID) -> Decimal:
    """Puts the supplier on a locked order that has none, and gives what its earlier receipts left unpaid, for `owe`."""
    if po.supplier_id is not None:
        raise HTTPException(409, "الأمر ده عليه مورد فعلًا")
    left = Decimal(str(await db.scalar(text(f"SELECT {LEFT_SQL.format(po='o')} FROM purchase_orders o WHERE o.id = :id"), {"id": po.id})))
    po.supplier_id = supplier_id
    return left


async def owe(db: AsyncSession, po, left: Decimal, user: User) -> str:
    """The supplier was just chosen: what was left unpaid goes on their account and in the ledger. Audited. Their name."""
    name = await db.scalar(text("SELECT name FROM suppliers WHERE id = :sid FOR UPDATE"), {"sid": po.supplier_id})
    if left > 0:
        await db.execute(text("""
            INSERT INTO supplier_transactions (id, supplier_id, amount, type, reference_doc, notes, purchase_id, created_by)
            VALUES (gen_random_uuid(), :sid, :amt, 'debit', :ref, 'الباقي من بضاعة اتستلمت قبل اختيار المورد', :po, :uid)
        """), {"sid": po.supplier_id, "amt": left, "ref": po.po_number, "po": po.id, "uid": user.id})
        await db.execute(text("UPDATE suppliers SET balance = balance + :amt WHERE id = :sid"), {"amt": left, "sid": po.supplier_id})
        await notify("purchase.supplier_chosen", db, user_id=user.id, purchase={
            "id": po.id, "tenant_id": po.tenant_id, "po_number": po.po_number, "supplier_id": po.supplier_id,
            "warehouse_id": po.warehouse_id, "left": left})
    await audit_log(db, "purchase", "supplier", user.id, user.full_name, po.id,
                    {"po_number": po.po_number, "supplier": name, "amount": str(left)},
                    f"مورد أمر الشراء {po.po_number}", branch_id=po.warehouse_id)
    return name
