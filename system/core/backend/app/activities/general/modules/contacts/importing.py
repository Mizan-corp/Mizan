"""Importing customers from Excel or CSV (ADR-019), on the shared engine (app/platform/imports).

A row is one customer: name, phone, email, address, tax ID, credit limit, the workspace's own
customer fields, and an opening balance. The balance goes through «تسوية الرصيد»
(service.adjust_balance): an «opening» adjustment for a customer with no history, posted to the
ledger against opening balance equity; it needs `finance` or a manager, like the screen.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.contacts import service as contacts_service, settlements
from app.activities.general.modules.contacts.models.party import Customer
from app.platform.imports.engine import Row
from app.platform.imports.parties import PartyCtx, PartyImporter, balance_column, opening_note
from app.platform.imports.spec import Column, Msg
from app.platform.permissions.access import can
from app.platform.permissions.branches import runs_company

FIELDS = ("name", "phone", "email", "address", "tax_id", "credit_limit")


class CustomerImporter(PartyImporter):
    entity = "customers"
    label = "العملاء"
    label_en = "Customers"
    table = "customers"
    record = "customer"
    noun = "العميل"
    noun_en = "Customer"
    history_sql = """
        SELECT customer_id FROM sales WHERE tenant_id = :tid AND customer_id = ANY(:ids)
        UNION SELECT customer_id FROM customer_payments WHERE tenant_id = :tid AND customer_id = ANY(:ids)
        UNION SELECT customer_id FROM customer_adjustments WHERE tenant_id = :tid AND customer_id = ANY(:ids)
    """
    balance_table = "customer_adjustments"
    balance_fk = "customer_id"
    ledger_entry = ("customer_adjustment", "confirm")
    money_fields = ("credit_limit",)
    other_history_sql = """
        SELECT c.name FROM customers c WHERE c.id = ANY(:ids) AND (
            EXISTS (SELECT 1 FROM sales s WHERE s.customer_id = c.id AND s.created_at >= :since)
            OR EXISTS (SELECT 1 FROM customer_payments p WHERE p.customer_id = c.id AND p.created_at >= :since)
            OR EXISTS (SELECT 1 FROM customer_adjustments a WHERE a.customer_id = c.id AND a.id <> ALL(:mine) AND a.created_at >= :since))
        ORDER BY c.name
    """
    notes = (
        ("الرصيد الافتتاحي: موجب = العميل عليه فلوس لينا، سالب = ليه رصيد عندنا. بيتسجل «رصيد افتتاحي» في كشف حسابه ومحتاج صلاحية المالية أو مدير.",
         "Opening balance: positive = the customer owes us, negative = we owe the customer. It is recorded as «Opening balance» on their statement and needs finance or a manager."),
    )

    def own_columns(self) -> list[Column]:
        return [
            Column("credit_limit", "الحد الائتماني", "Credit limit", kind="money", example=5000,
                   aliases=("حد الائتمان", "سقف المديونية", "credit", "limit"),
                   help="أقصى مديونية مسموحة للبيع الآجل. فاضي للعميل الجديد: الحد الافتراضي للمنشأة.",
                   help_en="The most the customer may owe on credit. Empty for a new customer: the workspace's default."),
            balance_column("موجب: العميل عليه فلوس لينا. سالب: ليه رصيد عندنا (دفع مقدم).",
                           "Positive: the customer owes us. Negative: we owe the customer (paid in advance)."),
        ]

    async def can_balance(self, db: AsyncSession, user) -> bool:
        return (can(user, "finance") or bool(getattr(user, "is_manager", False))) and await runs_company(db, user)

    def balance_problem(self) -> Msg:
        return Msg("الملف فيه أرصدة افتتاحية للعملاء، وتسجيلها محتاج صلاحية المالية أو مدير — امسح عمود الرصيد أو اطلبها من المدير",
                   "The file has customers' opening balances, which need finance or a manager: remove the balance column or ask your manager")

    async def prepare(self, db: AsyncSession, user, options: dict, rows: list[Row]) -> PartyCtx:
        ctx = await super().prepare(db, user, options, rows)
        ctx.options["default_credit_limit"] = await contacts_service.default_credit_limit(db)
        return ctx

    async def create(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> uuid.UUID:
        from app.platform.community.events import publish

        v = row.values
        limit = v["credit_limit"] if "credit_limit" in v else ctx.options.get("default_credit_limit")
        c = Customer(name=v["name"], phone=v.get("phone"), email=v.get("email"), address=v.get("address"),
                     tax_id=v.get("tax_id"), credit_limit=limit, extra=await self.clean_extra(db, row, None))
        db.add(c)
        await db.flush()
        ctx.hooks += await publish(db, "customer.created", {"id": str(c.id), "name": c.name, "phone": c.phone})
        return c.id

    async def update(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> dict:
        from app.platform.imports.parties import _json

        c = (await db.execute(select(Customer).where(Customer.id == row.target))).scalar_one()
        changes = {}
        for key in FIELDS:
            if key in row.values and row.values[key] != getattr(c, key):
                changes[key] = [_json(getattr(c, key)), _json(row.values[key])]
                setattr(c, key, row.values[key])
        if row.data.get("extra"):
            old = dict(c.extra or {})
            c.extra = await self.clean_extra(db, row, old)
            if c.extra != old:
                changes["extra"] = [old, c.extra]
        await db.flush()
        return changes

    async def set_balance(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> dict:
        out = await contacts_service.adjust_balance(db, row.target, row.data["balance"], opening_note(ctx.file_name), ctx.user)
        return {"id": out["adjustment_id"], "amount": str(out["amount"])} if out["adjustment_id"] else None

    async def before_balance_goes(self, db: AsyncSession, party_id: uuid.UUID, balance_id: uuid.UUID) -> None:
        await settlements.settle(db, party_id, adjustment_id=balance_id)

    async def after_balance_went(self, db: AsyncSession, party_id: uuid.UUID) -> None:
        await settlements.settle(db, party_id)
