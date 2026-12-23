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

from app.activities.general.modules.contacts import service as contacts_service
from app.activities.general.modules.contacts.models.party import Customer
from app.platform.imports.engine import Row
from app.platform.imports.parties import PartyCtx, PartyImporter, balance_column, opening_note
from app.platform.imports.spec import Column, Msg
from app.platform.permissions.access import can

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
        SELECT customer_id FROM sales WHERE customer_id = ANY(:ids)
        UNION SELECT customer_id FROM customer_payments WHERE customer_id = ANY(:ids)
        UNION SELECT customer_id FROM customer_adjustments WHERE customer_id = ANY(:ids)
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

    def can_balance(self, user) -> bool:
        return can(user, "finance") or bool(getattr(user, "is_manager", False))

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

    async def update(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> None:
        c = (await db.execute(select(Customer).where(Customer.id == row.target))).scalar_one()
        for key in FIELDS:
            if key in row.values and row.values[key] != getattr(c, key):
                setattr(c, key, row.values[key])
        if row.data.get("extra"):
            c.extra = await self.clean_extra(db, row, c.extra or {})
        await db.flush()

    async def set_balance(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> None:
        await contacts_service.adjust_balance(db, row.target, row.data["balance"], opening_note(ctx.file_name), ctx.user)

