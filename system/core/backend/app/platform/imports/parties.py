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
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.imports import progress
from app.platform.imports.engine import Row, summary_of
from app.platform.imports.spec import Column, Msg, Option
from app.platform.imports.values import normalize_name
from app.platform.tenancy.context import bound_tenant_id

BALANCE_KEY = "opening_balance"
OPENING_NOTE = "استيراد من ملف"


def opening_note(file_name: str) -> str:
    """The note on an imported opening balance: the statement's label says what it is («رصيد قديم قبل ميزان» on a customer's)."""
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
    only = ""  # " AND …": the rows of the table that a file may be about
    record = ""  # the custom fields' record ("customer", "supplier")
    noun = ""
    noun_en = ""
    history_sql = ""  # the ids (as :ids) that already have documents or account movements
    file_name = ""  # the file being imported, or whose import is undone (engine.py)

    def __init__(self) -> None:
        self._fields: dict[str, dict] = {}

    def own_columns(self) -> list[Column]:
        return []

    async def can_balance(self, db: AsyncSession, user) -> bool:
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
            f"SELECT id, name, phone, balance, extra FROM {self.table} WHERE tenant_id = :tid AND is_active{self.only}"),
            {"tid": bound_tenant_id()})).mappings().all()
        records = {r["id"]: {**dict(r), "has_history": False} for r in found}
        if records:
            ids = list(records)
            for (rid,) in (await db.execute(text(self.history_sql), {"tid": bound_tenant_id(), "ids": ids})).all():
                if rid in records:
                    records[rid]["has_history"] = True
        by_phone: dict[str, list] = {}
        by_name: dict[str, list] = {}
        for rid, r in records.items():
            if phone_key(r["phone"]):
                by_phone.setdefault(phone_key(r["phone"]), []).append(rid)
            by_name.setdefault(normalize_name(r["name"]), []).append(rid)
        return PartyCtx(user=user, options=options, fields=self._fields, records=records, by_phone=by_phone,
                        by_name=by_name, can_balance=await self.can_balance(db, user), file_name=getattr(self, "file_name", ""))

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
            effects: dict = {"created": str(row.target)}
        else:
            effects = {"party": str(row.target), "changes": await self.update(db, ctx, row) or {}}
        if row.data.get("balance"):
            recorded = await self.set_balance(db, ctx, row)
            if recorded:
                effects["balance"] = recorded
            ctx.balances += 1
        row.data["effects"] = effects

    async def create(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> uuid.UUID:
        raise NotImplementedError

    async def update(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> dict:
        """Change the filled fields; returns {field: [old, new]} (JSON values) for undo."""
        raise NotImplementedError

    async def set_balance(self, db: AsyncSession, ctx: PartyCtx, row: Row) -> dict:
        """Record the opening balance; returns {"id", "amount"} of what was recorded, for undo."""
        raise NotImplementedError

    async def before_balance_goes(self, db: AsyncSession, party_id: uuid.UUID, balance_id: uuid.UUID) -> None:
        """Undo is about to remove this opening balance: let go of what it settled, if the module keeps that."""

    async def after_balance_went(self, db: AsyncSession, party_id: uuid.UUID) -> None:
        """It is gone, and the balance is what it was."""

    # ── Undo («تراجع عن الاستيراد») ──────────────────────────────────────────────────────────
    # A module sets where its balances are recorded and which ledger entry they post, and the
    # query naming the parties (ids :ids) with anything besides the import's own balances (:mine).
    balance_table = ""
    balance_fk = ""
    ledger_entry: tuple[str, str] = ("", "")
    other_history_sql = ""
    money_fields: tuple[str, ...] = ()

    def undo_record(self, ctx: PartyCtx, rows: list[Row]) -> dict:
        return {"parties": [r.data["effects"] for r in rows if r.data.get("effects")]}

    @staticmethod
    def _ids(record: dict) -> tuple[list[uuid.UUID], list[uuid.UUID]]:
        items = record.get("parties") or []
        parties = [uuid.UUID(e.get("created") or e["party"]) for e in items]
        balances = [uuid.UUID(e["balance"]["id"]) for e in items if e.get("balance")]
        return parties, balances

    async def undo_blockers(self, db: AsyncSession, user, record: dict, since) -> list[Msg]:
        parties, balances = self._ids(record)
        if not parties:
            return []
        out: list[Msg] = []
        names = (await db.execute(text(self.other_history_sql), {"ids": parties, "mine": balances, "since": since})).scalars().all()
        if names:
            shown = "، ".join(f"«{n}»" for n in names[:5]) + ("…" if len(names) > 5 else "")
            shown_en = ", ".join(f"«{n}»" for n in names[:5]) + ("…" if len(names) > 5 else "")
            out.append(Msg(f"{self.label} من الاستيراد ليهم حركات بعده (فواتير أو دفعات أو تسويات): {shown}",
                           f"{self.label_en} from the import have movements since (invoices, payments or adjustments): {shown_en}"))
        if balances and not await self.can_balance(db, user):
            out.append(self.balance_problem())
        return out

    async def undo(self, db: AsyncSession, user, record: dict) -> dict:
        import json

        from app.framework.events import notify
        from app.platform.audit.service import log as audit_log

        items = record.get("parties") or []
        kept: list[Msg] = []
        # 1. Opening balances: the ledger reverses their entries, then the rows go and the balance
        #    returns to what it was.
        recorded = [e["balance"] for e in items if e.get("balance")]
        existing = (await db.execute(text(
            f"SELECT id, {self.balance_fk} AS party, amount FROM {self.balance_table} WHERE id = ANY(:ids)"),  # noqa: S608
            {"ids": [uuid.UUID(b["id"]) for b in recorded]})).all() if recorded else []
        progress.expect(len(existing) + len(items))
        if existing:
            await notify("import.undoing", db, entries=[(self.ledger_entry[0], r.id, self.ledger_entry[1]) for r in existing],
                         file_name=self.file_name, user_id=user.id)
        for r in existing:
            progress.step()
            await self.before_balance_goes(db, r.party, r.id)
            await db.execute(text(f"DELETE FROM {self.balance_table} WHERE id = :id"), {"id": r.id})  # noqa: S608
            await db.execute(text(f"UPDATE {self.table} SET balance = balance - :a WHERE id = :p"), {"a": r.amount, "p": r.party})  # noqa: S608
            await self.after_balance_went(db, r.party)
            await audit_log(db, self.balance_table, "undo_opening", user.id, user.full_name, r.id,
                            {"party_id": str(r.party), "amount": str(r.amount)}, "إلغاء رصيد افتتاحي (تراجع عن استيراد)")
        # 2. Parties the import changed: each field back to what it was, unless changed again since.
        restored = 0
        for e in items:
            if not e.get("created"):
                progress.step()
            if not e.get("party") or not e.get("changes"):
                continue
            pid = uuid.UUID(e["party"])
            current = (await db.execute(text(f"SELECT * FROM {self.table} WHERE id = :id"), {"id": pid})).mappings().first()  # noqa: S608
            if current is None:
                continue
            back = {}
            for key, (old, new) in e["changes"].items():
                if _json(current[key]) == new:
                    back[key] = old
                else:
                    kept.append(Msg(f"«{current['name']}»: {key} اتعدّل بعد الاستيراد، فسيبناه زي ما هو",
                                    f"«{current['name']}»: {key} was changed after the import, so it was left as it is"))
            if back:
                sets = ", ".join(f"{k} = CAST(:{k} AS jsonb)" if k == "extra" else f"{k} = :{k}" for k in back)
                params = {k: (json.dumps(v) if k == "extra" else (Decimal(v) if k in self.money_fields and v is not None else v))
                          for k, v in back.items()}
                await db.execute(text(f"UPDATE {self.table} SET {sets} WHERE id = :id"), {**params, "id": pid})  # noqa: S608
                restored += 1
        # 3. Parties the import made: deleted; one referred to elsewhere since is stopped instead.
        removed = 0
        for e in items:
            if not e.get("created"):
                continue
            progress.step()
            pid = uuid.UUID(e["created"])
            name = await db.scalar(text(f"SELECT name FROM {self.table} WHERE id = :id"), {"id": pid})  # noqa: S608
            if name is None:
                continue
            try:
                async with db.begin_nested():
                    await db.execute(text(f"DELETE FROM {self.table} WHERE id = :id"), {"id": pid})  # noqa: S608
                removed += 1
            except (IntegrityError, DBAPIError):
                await db.execute(text(f"UPDATE {self.table} SET is_active = false WHERE id = :id"), {"id": pid})  # noqa: S608
                kept.append(Msg(f"«{name}» مستخدم في حتة تانية، فاتوقف بدل ما يتمسح",
                                f"«{name}» is referred to elsewhere, so it was stopped instead of deleted"))
        return {"removed": removed, "restored": restored, "balances_reversed": len(existing), "kept": kept}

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


def _json(value):
    """A column's value as the import's record keeps it (JSON)."""
    if value is None or isinstance(value, (bool, int, str, list, dict)):
        return value
    return str(value)
