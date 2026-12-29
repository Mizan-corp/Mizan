"""The products' codes by Excel (ADR-019's engine): the template is the shop's own products with the codes they
have, those that lack one first, to fill in and upload again."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.eta_einvoice import codes
from app.integrations.eta_einvoice.messages import PROBLEMS
from app.platform.imports.engine import Row, summary_of
from app.platform.imports.reader import MAX_ROWS
from app.platform.imports.spec import Column, Msg, Option
from app.platform.imports.values import normalize_header

_YES_NO = {normalize_header(w): v for v, words in (("yes", ("نعم", "ايوه", "yes", "y", "1")), ("no", ("لا", "no", "n", "0"))) for w in words}


@dataclass
class _Ctx:
    user: object
    have: dict[uuid.UUID, tuple[str | None, bool]] = field(default_factory=dict)  # product -> its code, approved
    by_barcode: dict[str, uuid.UUID] = field(default_factory=dict)
    seen: set[uuid.UUID] = field(default_factory=set)


class EtaCodesImporter:
    entity = "eta_codes"
    label = "أكواد الأصناف"
    label_en = "Item codes"
    file_name = ""
    notes = (
        ("الأصناف اللي من غير كود مكتوبة الأول. اكتب الكود في عمود «الكود» وارفع الملف تاني.",
         "Products without a code come first. Write each code in the «Code» column and upload the file again."),
        ("الكود: باركود المصنع (13 رقم)، أو كودك المسجل اللي أوله EG-\u200e، أو كود المجموعة (8 أرقام أولها 1000).",
         "A code is the factory barcode (13 digits), your registered code starting with EG-, or a group code (8 digits starting with 1000)."),
    )

    async def columns(self, db: AsyncSession, user) -> list[Column]:
        return [
            Column("name", "الصنف", "Product", help="للقراية بس. تغييره هنا مش بيغيّر اسم الصنف.", help_en="To read only. Changing it here doesn't rename the product."),
            Column("barcode", "الباركود", "Barcode", max_length=64, help="بنعرف بيه الصنف لو عمود المعرّف فاضي.", help_en="Finds the product when its ID column is empty."),
            Column("code", "الكود", "Code", max_length=120, example=None, help="كود الصنف في مصلحة الضرائب. الخانة الفاضية بتسيب الكود القديم.",
                   help_en="The product's code at the tax authority. An empty cell keeps the old code."),
            Column("approved", "المصلحة وافقت عليه؟", "Approved?", kind="choice", choices=_YES_NO, choices_help="نعم / لا، yes / no",
                   help="للأكواد اللي أولها EG-\u200e بس. لحد الموافقة بنستخدم كود التصنيف.", help_en="Only for codes starting with EG-. Until then the category's code is used."),
            Column("uses", "المستخدم دلوقتي", "Used now", help="للقراية بس.", help_en="To read only."),
            Column("id", "معرّف الصنف", "Product ID", help="متغيّرهوش: بنعرف بيه الصنف.", help_en="Don't change it: it finds the product."),
        ]

    async def rows(self, db: AsyncSession, user) -> list[dict]:
        listed = await codes.products(db, user.tenant_id, "all", "", 1, MAX_ROWS, lacking_first=True)
        return [{"name": p["name"], "barcode": p["barcode"], "code": p["code"], "uses": p["uses"], "id": p["id"],
                 "approved": ("نعم" if p["approved"] else "لا") if (p["code"] or "").startswith("EG-") else None} for p in listed["items"]]

    def options(self) -> list[Option]:
        return []

    async def prepare(self, db: AsyncSession, user, options: dict, rows: list[Row]) -> _Ctx:
        ctx = _Ctx(user)
        for r in (await db.execute(text("""
            SELECT p.id, p.barcode, o.code, o.approved FROM products p
              LEFT JOIN eta_item_codes o ON o.product_id = p.id AND o.tenant_id = p.tenant_id
             WHERE p.tenant_id = :t AND p.is_active"""), {"t": user.tenant_id})).all():
            ctx.have[r.id] = (r.code, bool(r.approved))
            if r.barcode:
                ctx.by_barcode[r.barcode] = r.id
        return ctx

    async def check(self, db: AsyncSession, ctx: _Ctx, row: Row) -> None:
        v = row.values
        try:
            product = uuid.UUID(v["id"]) if v.get("id") else ctx.by_barcode.get(v.get("barcode") or "")
        except ValueError:
            product = None
        if product not in ctx.have:
            row.errors.append(Msg(*PROBLEMS["product"]))
            return
        row.target = product
        code, approved = ctx.have[product]
        given = codes.read(v["code"]) if v.get("code") else None
        if v.get("code") and given is None:
            row.errors.append(Msg(*PROBLEMS["item_code"]))
            return
        if product in ctx.seen:
            row.errors.append(Msg("الصنف ده مكتوب مرتين في الملف", "This product is in the file twice"))
            return
        ctx.seen.add(product)
        if given is None:
            row.action = "skip"
            return
        kind, new = given
        ready = kind == "GS1" or (v["approved"] == "yes" if v.get("approved") else approved and new == code)
        row.data = {"kind": kind, "code": new, "approved": ready}
        row.action = "skip" if (new, ready) == (code, approved) else "update"

    async def problems(self, db: AsyncSession, ctx: _Ctx, rows: list[Row]) -> list[Msg]:
        return []

    async def before_apply(self, db: AsyncSession, ctx: _Ctx, rows: list[Row]) -> None:
        pass

    async def apply(self, db: AsyncSession, ctx: _Ctx, row: Row) -> None:
        await codes.write(db, ctx.user.tenant_id, "product", row.target, row.data["kind"], row.data["code"], row.data["approved"])

    async def finish(self, db: AsyncSession, ctx: _Ctx, rows: list[Row], file_name: str) -> None:
        from app.platform.audit.service import log as audit

        await audit(db, "import", self.entity, ctx.user.id, ctx.user.full_name, None, {**summary_of(rows), "file": file_name[:200]},
                    f"استيراد {self.label} من ملف")

    def after_commit(self, ctx: _Ctx) -> None:
        pass
