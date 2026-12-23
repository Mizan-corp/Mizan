"""What customer and supplier imports share (ADR-019): the contact columns, finding an existing
record by phone or by name, the same record twice in a file, and the opening balance rule.

An opening balance is applied to a new record, or to an existing one that has no history yet (no
documents, payments or adjustments); a record with history keeps its balance and the row says to
use «تسوية الرصيد» (customers) or the account's movements (suppliers). So importing the same file
twice never doubles a balance. The module's own importer says how a record is made, changed and
given its balance, through the module's own services.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.imports.engine import Row, summary_of
from app.platform.imports.spec import Column, Msg, Option
from app.platform.imports.values import normalize_name

BALANCE_KEY = "opening_balance"
OPENING_NOTE = "استيراد من ملف"


def opening_note(file_name: str) -> str:
    """The note on an imported opening balance: the line's label already says «رصيد افتتاحي»."""
    return f"{OPENING_NOTE} «{file_name}»"[:500] if file_name else OPENING_NOTE


def phone_key(phone: str | None) -> str:
    """A phone compared by its digits, an Egyptian number with or without +20 the same."""
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("0020"):
        digits = "0" + digits[4:]
    elif digits.startswith("20") and len(digits) == 12:
        digits = "0" + digits[2:]
    return digits


def contact_columns(noun: str, noun_en: str) -> list[Column]:
    return [
        Column("name", "الاسم", "Name", required=True, max_length=128, example="شركة النور للتوريدات",
               aliases=(f"اسم {noun}", noun, f"{noun_en} name", noun_en.lower(), "الاسم بالكامل", "full name", "company"),
               help=f"اسم {noun} أو الشركة.", help_en=f"The {noun_en.lower()}'s or the company's name."),
        Column("phone", "الهاتف", "Phone", kind="phone", max_length=32, example="01012345678",
               aliases=("رقم الهاتف", "الموبايل", "موبايل", "تليفون", "التليفون", "رقم التليفون", "تلفون", "رقم التلفون",
                        "الجوال", "رقم الجوال", "واتساب", "رقم الموبايل", "mobile", "mobile number", "phone number", "tel",
                        "telephone", "whatsapp", "cell"),
               help="اختياري. لو فيه سجل بنفس الرقم بيتحدّث بدل ما يتكرر.", help_en="Optional. A record with the same number is updated instead of duplicated."),
        Column("email", "البريد الإلكتروني", "Email", kind="email", max_length=254, example="info@alnour.com",
               aliases=("الايميل", "ايميل", "البريد", "e mail", "email address", "mail"),
               help="اختياري.", help_en="Optional."),
        Column("address", "العنوان", "Address", max_length=500, example="15 شارع التحرير، الدقي، الجيزة",
               aliases=("عنوان", "address line", "city"), help="اختياري.", help_en="Optional."),
        Column("tax_id", "الرقم الضريبي", "Tax ID", max_length=64, example="123-456-789",
               aliases=("رقم التسجيل الضريبي", "البطاقة الضريبية", "رقم ضريبي", "tax number", "vat number", "tax registration number", "trn"),
               help="اختياري: رقم التسجيل الضريبي.", help_en="Optional: the tax registration number."),
    ]


def balance_column(help_ar: str, help_en: str, signed: bool = True) -> Column:
    return Column(BALANCE_KEY, "الرصيد الافتتاحي", "Opening balance", kind="signed_money" if signed else "money",
                  maximum=Decimal("999999999999"), example=1500,
                  aliases=("رصيد افتتاحي", "الرصيد", "المديونية", "المستحق", "balance", "opening", "amount due"),
                  help=help_ar, help_en=help_en)


async def field_columns(db: AsyncSession, record: str) -> tuple[list[Column], dict[str, dict]]:
    """The workspace's own fields of the record, as columns («field:<key>»)."""
    from app.framework.fields import fields_for
    from app.framework.hooks import workspace_activity

    cols, defs = [], {}
    for f in await fields_for(db, record, await workspace_activity(db)):
        if f.get("readonly"):
            continue
        key = f"field:{f['key']}"
        defs[key] = f
        label = f.get("label") or f["key"]
        cols.append(Column(key, label, f.get("label_en") or label, kind="field", definition=f, aliases=(f["key"],),
                           help="حقل من حقول المنشأة", help_en="A field of this workspace"))
    return cols, defs


def match_options(noun: str, noun_en: str) -> list[Option]:
    return [
        Option("match_by", f"نتعرف على {noun} الموجود بـ", f"Find existing {noun_en.lower()}s by", "phone",
               [{"value": "phone", "label": "رقم الهاتف", "label_en": "Phone"},
                {"value": "name", "label": "الاسم", "label_en": "Name"}]),
        Option("existing", f"لو {noun} موجود", f"When the {noun_en.lower()} exists", "update",
               [{"value": "update", "label": "حدّث بياناته", "label_en": "Update it"},
                {"value": "skip", "label": "سيبه زي ما هو", "label_en": "Leave it as it is"}]),
    ]


@dataclass
class PartyCtx:
    user: object
    options: dict
    fields: dict[str, dict]
    records: dict[uuid.UUID, dict]  # id → {name, phone, balance, has_history}
    by_phone: dict[str, list[uuid.UUID]]
    by_name: dict[str, list[uuid.UUID]]
    can_balance: bool
    seen: dict[str, int] = field(default_factory=dict)
    hooks: list = field(default_factory=list)
    balances: int = 0
    file_name: str = ""


class PartyImporter:
    """The shared half; a module's importer sets the table, the nouns and the three record steps."""
    entity = ""
    table = ""
    record = ""  # the custom fields' record ("customer", "supplier")
    noun = ""
    noun_en = ""
    history_sql = ""  # the ids (as :ids) that already have documents or account movements

    def __init__(self) -> None:
        self._fields: dict[str, dict] = {}

    def own_columns(self) -> list[Column]:
        return []

    def can_balance(self, user) -> bool:
        raise NotImplementedError

    def balance_problem(self) -> Msg:
        raise NotImplementedError

    def check_balance(self, row: Row) -> None:
        """A module's own rule on the opening balance's sign."""

    async def columns(self, db: AsyncSession, user) -> list[Column]:
        cols, self._fields = await field_columns(db, self.record)
        return [*contact_columns(self.noun, self.noun_en), *self.own_columns(), *cols]

    def options(self) -> list[Option]:
        return match_options(self.noun, self.noun_en)

    async def prepare(self, db: AsyncSession, user, options: dict, rows: list[Row]) -> PartyCtx:
        found = (await db.execute(text(
            f"SELECT id, name, phone, balance, extra FROM {self.table} WHERE is_active"))).mappings().all()
        records = {r["id"]: {**dict(r), "has_history": False} for r in found}
        if records:
            ids = list(records)
            for (rid,) in (await db.execute(text(self.history_sql), {"ids": ids})).all():
                if rid in records:
                    records[rid]["has_history"] = True
        by_phone: dict[str, list] = {}
        by_name: dict[str, list] = {}
        for rid, r in records.items():
            if phone_key(r["phone"]):
                by_phone.setdefault(phone_key(r["phone"]), []).append(rid)
            by_name.setdefault(normalize_name(r["name"]), []).append(rid)
        return PartyCtx(user=user, options=options, fields=self._fields, records=records, by_phone=by_phone,
                        by_name=by_name, can_balance=self.can_balance(user), file_name=getattr(self, "file_name", ""))

    async def check(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> None:
        v = row.values
        if v.get("name") is None:
            return
        by_phone = ctx.options["match_by"] == "phone"
        if by_phone and not phone_key(v.get("phone")):
            # No phone on the row: the name finds it, so a list without phones still updates.
            key, ids, what = normalize_name(v["name"]), ctx.by_name.get(normalize_name(v["name"]), []), "الاسم"
        elif by_phone:
            key, ids, what = phone_key(v["phone"]), ctx.by_phone.get(phone_key(v["phone"]), []), "رقم الهاتف"
        else:
            key, ids, what = normalize_name(v["name"]), ctx.by_name.get(normalize_name(v["name"]), []), "الاسم"
        what_en = "phone number" if what == "رقم الهاتف" else "name"
        if key in ctx.seen:
            row.errors.append(Msg(f"{what} «{v.get('phone') if what == 'رقم الهاتف' else v['name']}» متكرر في الملف (السطر {ctx.seen[key]})",
                                  f"The {what_en} is repeated in the file (line {ctx.seen[key]})"))
            return
        ctx.seen[key] = row.line
        if len(ids) > 1:
            row.errors.append(Msg(f"فيه أكتر من {self.noun} بنفس {what} — صحّحهم الأول أو غيّر طريقة التعرف",
                                  f"More than one {self.noun_en.lower()} has the same {what_en}: fix them first or match differently"))
            return
        if ids:
            row.target = ids[0]
            row.action = "update" if ctx.options["existing"] == "update" else "skip"
            if row.action == "skip":
                return
        self._check_fields(ctx, row)
        if v.get(BALANCE_KEY):
            self.check_balance(row)
            if row.target is not None and ctx.records[row.target]["has_history"]:
                row.warnings.append(Msg(f"الرصيد الافتتاحي اتجاهل: {self.noun} ليه حركات قبل كده — استخدم «تسوية الرصيد»",
                                        f"The opening balance is ignored: the {self.noun_en.lower()} already has movements (use a balance adjustment)"))
                row.data["balance"] = None
            else:
                row.data["balance"] = v[BALANCE_KEY]

    def _check_fields(self, ctx: PartyCtx, row: Row) -> None:
        from app.framework.fields import _coerce

        extra = {}
        for key, f in ctx.fields.items():
            if key in row.values:
                try:
                    extra[f["key"]] = _coerce(f, row.values[key])
                except HTTPException as exc:
                    row.errors.append(Msg(str(exc.detail), str(exc.detail)))
            elif row.action == "create" and f.get("required") and not f.get("hidden"):
                label = f.get("label") or f["key"]
                row.errors.append(Msg(f"«{label}» مطلوب لل{self.noun} الجديد", f"«{f.get('label_en') or label}» is required"))
        row.data["extra"] = extra

    async def problems(self, db: AsyncSession, ctx: PartyCtx, rows: list[Row]) -> list[Msg]:
        if not ctx.can_balance and any(r.data.get("balance") for r in rows if not r.errors):
            return [self.balance_problem()]
        return []

    async def before_apply(self, db: AsyncSession, ctx: PartyCtx, rows: list[Row]) -> None:
        pass

    def preview_columns(self) -> list[dict]:
        return [{"key": "name", "label": "الاسم", "label_en": "Name"},
                {"key": "phone", "label": "الهاتف", "label_en": "Phone"},
                {"key": BALANCE_KEY, "label": "الرصيد الافتتاحي", "label_en": "Opening balance"}]

    def preview_values(self, ctx: PartyCtx, row: Row) -> dict:
        """The balance shown is the one that will be recorded (none when it is ignored)."""
        return {"name": row.values.get("name"), "phone": row.values.get("phone"),
                BALANCE_KEY: row.data.get("balance") if row.action != "skip" else None}

    async def clean_extra(self, db: AsyncSession, row: Row, current: dict | None) -> dict:
        from app.framework.fields import clean_extra
        from app.framework.hooks import workspace_activity

        return await clean_extra(db, self.record, row.data.get("extra") or {}, await workspace_activity(db),
                                 partial=current is not None, current=current)

    async def apply(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> None:
        if row.action == "create":
            row.target = await self.create(db, ctx, row)
        else:
            await self.update(db, ctx, row)
        if row.data.get("balance"):
            await self.set_balance(db, ctx, row)
            ctx.balances += 1

    async def create(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> uuid.UUID:
        raise NotImplementedError

    async def update(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> None:
        raise NotImplementedError

    async def set_balance(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> None:
        raise NotImplementedError

    async def finish(self, db: AsyncSession, ctx: PartyCtx, rows: list[Row], file_name: str) -> None:
        from app.platform.audit.service import log as audit_log

        user = ctx.user
        await audit_log(db, "import", self.entity, user.id, user.full_name, None,
                        {**summary_of(rows), "file": file_name[:200], "opening_balances": ctx.balances,
                         "match_by": ctx.options["match_by"], "existing": ctx.options["existing"]},
                        f"استيراد {self.label} من ملف")

    def after_commit(self, ctx: PartyCtx) -> None:
        from app.platform.community.events import deliver_soon

        deliver_soon(ctx.hooks)
