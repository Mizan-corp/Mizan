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

from app.activities.general.modules.purchases.owed import PERSON
from app.activities.general.modules.purchases.service import record_supplier_transaction
from app.platform.imports.engine import Row
from app.platform.imports.parties import PartyCtx, PartyImporter, balance_column, opening_note
from app.platform.imports.spec import Column, Msg
from app.platform.imports.values import normalize_header
from app.platform.permissions.access import can
from app.platform.permissions.branches import runs_company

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
    only = f" AND type <> '{PERSON}'"  # someone a module owes (owed.py) isn't in a file of suppliers
    record = "supplier"
    noun = "المورد"
    noun_en = "Supplier"
    history_sql = """
        SELECT supplier_id FROM purchase_orders WHERE tenant_id = :tid AND supplier_id = ANY(:ids)
        UNION SELECT supplier_id FROM supplier_transactions WHERE tenant_id = :tid AND supplier_id = ANY(:ids)
    """
    balance_table = "supplier_transactions"
    balance_fk = "supplier_id"
    ledger_entry = ("supplier_tx", "charge")
    other_history_sql = """
        SELECT s.name FROM suppliers s WHERE s.id = ANY(:ids) AND (
            EXISTS (SELECT 1 FROM purchase_orders o WHERE o.supplier_id = s.id AND o.created_at >= :since)
            OR EXISTS (SELECT 1 FROM supplier_transactions t WHERE t.supplier_id = s.id AND t.id <> ALL(:mine) AND t.created_at >= :since))
        ORDER BY s.name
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

    async def can_balance(self, db: AsyncSession, user) -> bool:
        return can(user, "finance") and await runs_company(db, user)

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

    async def update(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> dict:
        from app.platform.imports.parties import _json

        current = (await db.execute(text("SELECT * FROM suppliers WHERE id = :id FOR UPDATE"), {"id": row.target})).mappings().one()
        values = {k: row.values[k] for k in FIELDS if k in row.values and row.values[k] != current[k]}
        changes = {k: [_json(current[k]), _json(v)] for k, v in values.items()}
        if row.data.get("extra"):
            old = dict(current["extra"] or {})
            extra = await self.clean_extra(db, row, old)
            if extra != old:
                values["extra"] = json.dumps(extra)
                changes["extra"] = [old, extra]
        if values:
            sets = ", ".join(f"{k} = CAST(:{k} AS jsonb)" if k == "extra" else f"{k} = :{k}" for k in values)
            await db.execute(text(f"UPDATE suppliers SET {sets} WHERE id = :id"), {**values, "id": row.target})  # noqa: S608
        return changes

    async def set_balance(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> dict:
        tx = await record_supplier_transaction(db, row.target, row.data["balance"], "debit", ctx.user,
                                               reference_doc=OPENING_REF, notes=opening_note(ctx.file_name), opening=True)
        return {"id": str(tx["id"]), "amount": str(tx["amount"])}
