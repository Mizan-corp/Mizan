"""Importing suppliers from Excel or CSV (ADR-019), on the shared engine (app/platform/imports).

A row is one supplier: name, phone, email, address, tax ID, kind, notes, the workspace's own
supplier fields, and what we owed them when we started on Mizan. That balance goes through
«مبلغ مستحق للمورد» (service.record_supplier_transaction, a debit marked as an opening balance,
so the ledger takes it against opening balance equity); it needs `finance`, like the screen.
"""
from __future__ import annotations

import json
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.purchases.service import record_supplier_transaction
from app.platform.imports.engine import Row
from app.platform.imports.parties import PartyCtx, PartyImporter, balance_column, opening_note
from app.platform.imports.spec import Column, Msg
from app.platform.imports.values import normalize_header
from app.platform.permissions.access import can

OPENING_REF = "رصيد افتتاحي"
TYPES = {
    **dict.fromkeys(("supplier", "vendor", "مورد", "مورّد", "تاجر"), "supplier"),
    **dict.fromkeys(("manufacturer", "factory", "مصنع", "الشركة المصنعة", "مصنّع"), "manufacturer"),
    **dict.fromkeys(("distributor", "موزع", "موزّع", "وكيل"), "distributor"),
    **dict.fromkeys(("service", "services", "خدمات", "خدمة", "مقدم خدمة"), "service"),
}
FIELDS = ("name", "phone", "email", "address", "tax_id", "type", "notes")


class SupplierImporter(PartyImporter):
    entity = "suppliers"
    label = "الموردين"
    label_en = "Suppliers"
    table = "suppliers"
    record = "supplier"
    noun = "المورد"
    noun_en = "Supplier"
    history_sql = """
        SELECT supplier_id FROM purchase_orders WHERE supplier_id = ANY(:ids)
        UNION SELECT supplier_id FROM supplier_transactions WHERE supplier_id = ANY(:ids)
    """
    notes = (
        ("الرصيد الافتتاحي: المبلغ اللي علينا للمورد يوم البداية (موجب). بيتسجل «مبلغ مستحق» في حسابه ومحتاج صلاحية المالية.",
         "Opening balance: what we owed the supplier on the first day (positive). It is recorded as an amount due on their account and needs the finance permission."),
    )

    def own_columns(self) -> list[Column]:
        return [
            Column("type", "النوع", "Kind", kind="choice", example="مورد",
                   aliases=("نوع المورد", "type", "supplier type"),
                   choices={normalize_header(k): v for k, v in TYPES.items()}, choices_help="مورد، مصنع، موزع، خدمات",
                   help="مورد، مصنع، موزع، أو خدمات. فاضي: مورد.", help_en="supplier, manufacturer, distributor or service. Empty: supplier."),
            Column("notes", "ملاحظات", "Notes", max_length=2000, aliases=("ملاحظه", "notes", "remarks"),
                   help="اختياري.", help_en="Optional."),
            balance_column("المبلغ اللي علينا للمورد يوم البداية. فاضي أو صفر: مفيش.",
                           "What we owed the supplier on the first day. Empty or zero: nothing.", signed=True),
        ]

    def can_balance(self, user) -> bool:
        return can(user, "finance")

    def balance_problem(self) -> Msg:
        return Msg("الملف فيه أرصدة افتتاحية للموردين، وتسجيلها محتاج صلاحية المالية — امسح عمود الرصيد أو اطلبها من المدير",
                   "The file has suppliers' opening balances, which need the finance permission: remove the balance column or ask your manager")

    def check_balance(self, row: Row) -> None:
        if row.values["opening_balance"] < 0:
            row.errors.append(Msg("الرصيد الافتتاحي للمورد لازم يكون المبلغ اللي علينا ليه (رقم موجب) — فلوس عند المورد لينا تتسجل من حسابه",
                                  "A supplier's opening balance is what we owe them (a positive number): money the supplier owes us is recorded from their account"))

    async def create(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> uuid.UUID:
        v = row.values
        extra = await self.clean_extra(db, row, None)
        return (await db.execute(text(
            "INSERT INTO suppliers (id, name, phone, email, tax_id, address, type, notes, balance, extra) "
            "VALUES (gen_random_uuid(), :name, :phone, :email, :tax_id, :address, :type, :notes, 0, CAST(:extra AS jsonb)) RETURNING id"
        ), {"name": v["name"], "phone": v.get("phone"), "email": v.get("email"), "tax_id": v.get("tax_id"),
            "address": v.get("address"), "type": v.get("type") or "supplier", "notes": v.get("notes"),
            "extra": json.dumps(extra)})).scalar_one()

    async def update(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> None:
        changes = {k: row.values[k] for k in FIELDS if k in row.values}
        if row.data.get("extra"):
            changes["extra"] = json.dumps(await self.clean_extra(db, row, ctx.records[row.target].get("extra") or {}))
        if not changes:
            return
        sets = ", ".join(f"{k} = CAST(:{k} AS jsonb)" if k == "extra" else f"{k} = :{k}" for k in changes)
        await db.execute(text(f"UPDATE suppliers SET {sets} WHERE id = :id"), {**changes, "id": row.target})

    async def set_balance(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> None:
        await record_supplier_transaction(db, row.target, row.data["balance"], "debit", ctx.user,
                                          reference_doc=OPENING_REF, notes=opening_note(ctx.file_name), opening=True)
