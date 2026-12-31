"""The import flow every importer shares (ADR-019): read the file, match its headers to the
importer's columns, read and check every row, then either describe what would happen (preview)
or do it in one transaction (run).

An importer (products, customers, suppliers) says what its columns and options are, checks a row
against the workspace (exists? update or create? references found?), and applies a checked row
through the module's own services. The engine knows nothing about any of them.

Run modes:
- "all": all or nothing. Any row with an error stops the import before anything is written; a
  row the services refuse while applying rolls everything back.
- "valid": rows with errors are skipped and listed; each other row is applied in its own
  savepoint, so one row the services refuse is skipped alone.

A file is imported once: a run sent twice with the same key returns the first one's answer, and imports
of one kind take turns in a workspace, so the next one finds the records the one before it made.

The rows and an undo are saved inside the event `import.saving`: the ledger makes their entries as they go and writes
them last, so the shop's sales don't wait for the import to end.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
from collections.abc import Awaitable, Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import AsyncSessionLocal
from app.framework import idempotency
from app.framework.events import around
from app.platform.imports import progress
from app.platform.imports.reader import MAX_BYTES, MAX_ROWS, FileProblem, Table, read_table
from app.platform.imports.spec import Column, Msg, Option, checked_mapping, is_number, read_cell
from app.platform.imports.values import Marks, UnclearNumber, clean_text, column_marks, parse_number
from app.platform.imports.workbook import errors_xlsx
from app.platform.tenancy.context import bound_tenant_id, current_tenant_id

logger = logging.getLogger("mizan.imports")

MODES = ("all", "valid")
# How many rows and messages a preview sends back (the counts are always over the whole file).
SAMPLE_ROWS = 500
MAX_ISSUES = 1000
MANY = 500  # rows written by one file, after which the database counts the importer's tables (`fills`) again
# How many of a column's numbers a question shows.
EXAMPLES = 3
# What opens the decimals in a column: a dot ("1,500" is 1500) or a comma ("1,500" is 1.5).
ANSWERS = ("dot", "comma")
Saved = Callable[[dict], Awaitable[None]]


@dataclass
class Row:
    """One data row of the file, as read and as checked."""
    line: int
    cells: list
    values: dict[str, Any] = field(default_factory=dict)
    action: str = "create"  # create | update | skip
    target: Any = None  # the existing record a create/update/skip refers to
    errors: list[Msg] = field(default_factory=list)
    warnings: list[Msg] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)  # the importer's own notes for apply

    def has(self, key: str) -> bool:
        return self.values.get(key) is not None


class Importer(Protocol):
    entity: str  # "products", "customers", "suppliers": the audit entry and the files' names
    label: str
    label_en: str

    async def columns(self, db: AsyncSession, user) -> list[Column]: ...
    def options(self) -> list[Option]: ...
    async def prepare(self, db: AsyncSession, user, options: dict, rows: list[Row]) -> Any: ...
    async def check(self, db: AsyncSession, ctx: Any, row: Row) -> None: ...
    async def problems(self, db: AsyncSession, ctx: Any, rows: list[Row]) -> list[Msg]: ...
    async def before_apply(self, db: AsyncSession, ctx: Any, rows: list[Row]) -> None: ...
    async def apply(self, db: AsyncSession, ctx: Any, row: Row) -> None: ...
    async def finish(self, db: AsyncSession, ctx: Any, rows: list[Row], file_name: str) -> None: ...
    def after_commit(self, ctx: Any) -> None: ...


@dataclass
class Evaluation:
    table: Table
    columns: list[Column]
    mapping: dict[str, int | None]
    options: dict
    rows: list[Row]
    problems: list[Msg]
    ctx: Any
    numbers: list[dict]  # the columns whose numbers can be read two ways (_question)


def parse_settings(raw: str | None) -> dict:
    """The form field `settings`: {"mapping": {column: header index}, "options": {...}, "mode",
    "numbers": {column: "dot" | "comma"}, the answers to `_question`, "as_new": {line: seen}, the rows of
    `same_names` the person said are new}."""
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        raise HTTPException(422, "إعدادات الاستيراد مش مقروءة") from None
    return value if isinstance(value, dict) else {}


def file_problem(exc: FileProblem) -> HTTPException:
    return HTTPException(400, exc.message)


def _as_new(answers: Any) -> dict[int, int]:
    """{line: how many records had its name when the person said it is a new one}."""
    if not isinstance(answers, dict):
        return {}
    return {int(line): seen for line, seen in answers.items() if str(line).isdecimal() and type(seen) is int}


def _question(col: Column, column: list[tuple[int, Any]], marks: Marks, answer: Any) -> dict | None:
    """What to ask about a column with numbers like "1,500", which are 1500 or 1.5: asked once for the whole
    column, with examples from the sheet and both readings, and never guessed. None: they all have one reading."""
    unclear: dict[str, tuple[int, Any]] = {}
    count = 0
    for line, raw in column:
        try:
            parse_number(raw, marks)
        except UnclearNumber:
            count += 1
            unclear.setdefault(clean_text(raw), (line, raw))
        except ValueError:
            continue
    if not unclear:
        return None
    # Beside "1.250,50" a "1.500" is unclear too: such a column shows both kinds.
    commas, dots = ([t for t in unclear if ("." in t) is dot] for dot in (False, True))
    examples = [{"line": unclear[text][0], "text": text,
                 **{mark: f"{parse_number(unclear[text][1], Marks(mark, marks.dots_group)).normalize():f}" for mark in ANSWERS}}
                for text in (commas[:EXAMPLES - bool(dots)] + dots)[:EXAMPLES]]
    return {"key": col.key, "label": col.label, "label_en": col.label_en, "count": count, "examples": examples,
            "answer": answer if answer in ANSWERS else None}


async def evaluate(db: AsyncSession, user, importer: Importer, content: bytes, filename: str,
                   settings: dict) -> Evaluation:
    """Read and check the whole file; nothing is written."""
    try:
        table = read_table(content, filename)
    except FileProblem as exc:
        raise file_problem(exc) from None
    columns = await importer.columns(db, user)
    mapping = checked_mapping(settings.get("mapping"), table.headers, columns)
    given = settings.get("options") if isinstance(settings.get("options"), dict) else {}
    options = {o.key: o.read(given.get(o.key)) for o in importer.options()}
    problems: list[Msg] = []
    for col in columns:
        if col.required and mapping.get(col.key) is None:
            problems.append(Msg(f"عمود «{col.label}» مطلوب ومش متوصل بأي عمود في الملف — اختاره من «ربط الأعمدة»",
                                f"The «{col.label_en}» column is required and is not matched to any column of the file: pick it under «Match columns»"))
    if not table.rows:
        problems.append(Msg("الملف فيه صف العناوين بس، من غير ولا سطر بيانات", "The file has only the header row and no data"))
    answers = settings.get("numbers") if isinstance(settings.get("numbers"), dict) else {}
    marks: dict[str, Marks] = {}
    numbers = []
    for col in columns:
        index = mapping.get(col.key)
        if index is None or not is_number(col):
            continue
        marks[col.key] = column_marks(cells[index] for _, cells in table.rows)
        if asked := _question(col, [(line, cells[index]) for line, cells in table.rows], marks[col.key], answers.get(col.key)):
            numbers.append(asked)
            marks[col.key] = Marks(asked["answer"], marks[col.key].dots_group)
    rows = []
    for line, cells in table.rows:
        row = Row(line=line, cells=cells)
        for col in columns:
            index = mapping.get(col.key)
            if index is None:
                continue
            value, error = read_cell(col, cells[index], marks.get(col.key, Marks()))
            if error:
                row.errors.append(error)
            elif value is not None:
                row.values[col.key] = value
            elif col.required:
                row.errors.append(Msg(f"«{col.label}» فاضي — لازم يتملى", f"«{col.label_en}» is empty and is required"))
        rows.append(row)
    importer.file_name = filename  # what notes and documents written by the import name
    importer.as_new = _as_new(settings.get("as_new"))
    ctx = await importer.prepare(db, user, options, rows)
    if not problems:
        for row in rows:
            await importer.check(db, ctx, row)
        problems += await importer.problems(db, ctx, rows)
    return Evaluation(table, columns, mapping, options, rows, problems, ctx, numbers)


def _issues(rows: list[Row]) -> list[dict]:
    out = []
    for row in rows:
        for kind, messages in (("error", row.errors), ("warning", row.warnings)):
            for m in messages:
                if len(out) >= MAX_ISSUES:
                    return out
                out.append({"line": row.line, "kind": kind, **m.as_dict()})
    return out


def _error_file(ev: Evaluation, rows: list[Row]) -> str | None:
    bad = [(r.line, r.cells, [m.ar for m in r.errors]) for r in rows if r.errors]
    if not bad:
        return None
    return base64.b64encode(errors_xlsx(ev.table.headers, bad)).decode()


def _counts(rows: list[Row]) -> dict:
    ok = [r for r in rows if not r.errors]
    return {"rows": len(rows),
            "create": sum(r.action == "create" for r in ok),
            "update": sum(r.action == "update" for r in ok),
            "skip": sum(r.action == "skip" for r in ok),
            "errors": sum(bool(r.errors) for r in rows),
            "warnings": sum(len(r.warnings) for r in rows)}


def _notes(importer: Importer, ev: Evaluation, done: bool) -> list[dict]:
    """What the import does besides the rows' own fields, said once (opening stock turning stock
    tracking on). An importer without such effects says nothing."""
    notes = getattr(importer, "notes_for", None)
    return [m.as_dict() for m in notes(ev.ctx, ev.rows, done)] if notes else []


def _base(importer: Importer, ev: Evaluation, filename: str) -> dict:
    same_names = getattr(importer, "same_names", None)
    return {
        "entity": importer.entity,
        "file_name": filename,
        "sheet": ev.table.sheet,
        "headers": ev.table.headers,
        "columns": [c.as_dict() for c in ev.columns],
        "mapping": ev.mapping,
        "options": ev.options,
        "option_defs": [o.as_dict() for o in importer.options()],
        "limits": {"rows": MAX_ROWS, "bytes": MAX_BYTES},
        "problems": [m.as_dict() for m in ev.problems],
        "numbers": ev.numbers,
        "same_names": same_names(ev.rows) if same_names else [],
        "preview_columns": _preview_columns(importer, ev),
    }


def _preview_columns(importer: Importer, ev: Evaluation) -> list[dict]:
    """The few fields the preview's table of rows shows: the importer's choice, else the first three."""
    chosen = getattr(importer, "preview_columns", None)
    if chosen:
        return chosen()
    return [{"key": c.key, "label": c.label, "label_en": c.label_en} for c in ev.columns[:3]]


def _shown(v) -> str | None:
    # Never "1E+3", which is how a Decimal writes a round number.
    return f"{v:f}" if isinstance(v, Decimal) else None if v is None else str(v)


def _sample(importer: Importer, ev: Evaluation) -> list[dict]:
    """The rows that will be written (new, updated or left as they are), the first SAMPLE_ROWS of
    them, with the preview's fields: what the person checks before importing."""
    values = getattr(importer, "preview_values", None)
    keys = [c["key"] for c in _preview_columns(importer, ev)]
    out = []
    for row in ev.rows:
        if row.errors:
            continue
        if len(out) >= SAMPLE_ROWS:
            break
        shown = values(ev.ctx, row) if values else {k: row.values.get(k) for k in keys}
        out.append({"line": row.line, "action": row.action, "values": {k: _shown(shown.get(k)) for k in keys}})
    return out


async def preview(db: AsyncSession, user, importer: Importer, content: bytes, filename: str, settings: dict) -> dict:
    ev = await evaluate(db, user, importer, content, filename, settings)
    await db.rollback()  # nothing a preview looked at is kept
    return {**_base(importer, ev, filename), "counts": _counts(ev.rows), "issues": _issues(ev.rows),
            "sample": _sample(importer, ev), "notes": _notes(importer, ev, False),
            "error_file": _error_file(ev, ev.rows)}


def _refusal(exc: Exception) -> Msg:
    if isinstance(exc, HTTPException):
        detail = exc.detail if isinstance(exc.detail, str) else "تعذّر حفظ السطر"
        return Msg(detail, detail)
    if isinstance(exc, IntegrityError):
        return Msg("السطر بيتعارض مع سجل موجود (قيمة لازم تكون فريدة)", "The row conflicts with an existing record (a value that must be unique)")
    return Msg("تعذّر حفظ السطر — راجع قيمه", "The row could not be saved: check its values")


async def _in_turn(db: AsyncSession, importer: Importer) -> None:
    """Wait until no other import of this kind is being saved or undone in the workspace; held to the end of
    the transaction. Taken before the records are read, so they are read as the one before left them."""
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"import:{bound_tenant_id()}:{importer.entity}"})


class _Refused(Exception):
    """A row was refused while it was being saved, and the file is saved whole or not at all."""
    def __init__(self, line: int):
        self.line = line


async def _save(db: AsyncSession, user, importer: Importer, ev: Evaluation, mode: str, base: dict, filename: str, keepers: list) -> dict:
    """Write the rows and what is said about them, all but the commit. `keepers`: what the listeners of `import.saving` gave;
    each forgets, with its `apart()`, what it kept of a row that is refused by itself."""
    todo = [r for r in ev.rows if not r.errors and r.action != "skip"]
    todo.sort(key=lambda r: r.action == "update")  # last, what the shop may be selling: it is held from its row to the end
    await importer.before_apply(db, ev.ctx, todo)
    progress.expect(len(todo))
    for row in todo:
        progress.step()
        try:
            if mode == "all":
                await importer.apply(db, ev.ctx, row)
                continue
            with ExitStack() as stack:  # around the savepoint, which can still be refused as it closes
                for keeper in keepers:
                    stack.enter_context(keeper.apart())
                async with db.begin_nested():
                    await importer.apply(db, ev.ctx, row)
        except (HTTPException, IntegrityError, DBAPIError) as exc:
            row.errors.append(_refusal(exc))
            if mode == "all":
                raise _Refused(row.line) from exc
    await importer.finish(db, ev.ctx, ev.rows, filename)
    done = [r for r in ev.rows if not r.errors]
    counts = {"rows": len(ev.rows),
              "created": sum(r.action == "create" for r in done),
              "updated": sum(r.action == "update" for r in done),
              "skipped": sum(r.action == "skip" for r in done),
              "errors": sum(bool(r.errors) for r in ev.rows),
              "warnings": sum(len(r.warnings) for r in ev.rows)}
    batch = await _remember(db, user, importer, ev, filename, mode, counts)
    return {**base, "committed": True, "counts": counts, "issues": _issues(ev.rows), "notes": _notes(importer, ev, True),
            "error_file": _error_file(ev, ev.rows), "batch_id": str(batch.id) if batch else None}


def sent_of(content: bytes, filename: str, settings: dict) -> dict:
    """What a key names: the file, its name and what was chosen for it."""
    return {"file": hashlib.sha256(content).hexdigest(), "name": filename, "settings": settings}


async def run(db: AsyncSession, user, importer: Importer, content: bytes, filename: str, settings: dict,
              key: str | None = None, saved: Saved | None = None) -> dict:
    """Import the file. Returns what was done ({committed, counts, issues, error_file}). A run that wrote
    nothing leaves its `key` free: the rollback takes the claim with it. `saved` is given the answer last in the
    transaction that saves the records."""
    await _in_turn(db, importer)
    scope = f"import.{importer.entity}"
    if (first := await idempotency.claim(db, scope, key, sent_of(content, filename, settings), getattr(user, "id", None))) is not None:
        return first
    mode = settings.get("mode") if settings.get("mode") in MODES else "all"
    ev = await evaluate(db, user, importer, content, filename, settings)
    # Not a row's own error: "valid" would leave the row out, and the rest of the file is as unclear.
    ev.problems += [Msg(f"أرقام «{q['label']}» بتتقري بطريقتين، زي «{q['examples'][0]['text']}». اختار الصح الأول",
                        f"The numbers in «{q['label_en']}» can be read two ways, like «{q['examples'][0]['text']}». Choose the right one first")
                    for q in ev.numbers if q["answer"] is None]
    base = {**_base(importer, ev, filename), "mode": mode}
    if ev.problems:
        await db.rollback()
        return {**base, "committed": False, "counts": _counts(ev.rows), "issues": _issues(ev.rows),
                "error_file": _error_file(ev, ev.rows)}
    if mode == "all" and any(r.errors for r in ev.rows):
        await db.rollback()
        return {**base, "committed": False, "counts": _counts(ev.rows), "issues": _issues(ev.rows),
                "error_file": _error_file(ev, ev.rows)}
    try:
        async with around("import.saving", db) as keepers:
            done_now = await _save(db, user, importer, ev, mode, base, filename, keepers)
            await idempotency.remember(db, scope, key, done_now)
        if saved:
            await saved(done_now)
    except _Refused as exc:
        await db.rollback()
        problem = Msg(f"السطر {exc.line} اترفض، فمفيش حاجة اتحفظت من الملف", f"Line {exc.line} was refused, so nothing from the file was saved")
        return {**base, "committed": False, "problems": [problem.as_dict()], "counts": _counts(ev.rows),
                "issues": _issues(ev.rows), "error_file": _error_file(ev, ev.rows)}
    await db.commit()
    if done_now["counts"]["created"] + done_now["counts"]["updated"] >= MANY and (tables := getattr(importer, "fills", None)):
        await _count_again(tables)
    importer.after_commit(ev.ctx)
    return done_now


async def _count_again(tables: tuple[str, ...]) -> None:
    """The database plans by what it counted last, and to it a shop that has just got its first 5,000 products has none:
    whatever joins its stock took 9 seconds until it counted again by itself, which it does when a tenth of the table has
    changed. In a session of its own with no workspace bound: the tables are everybody's."""
    token = current_tenant_id.set(None)
    try:
        async with AsyncSessionLocal() as own:
            await own.execute(text(f"ANALYZE (SKIP_LOCKED) {', '.join(tables)}"))
            await own.commit()
    except DBAPIError as exc:  # the file is saved: a slow screen is all there is to lose
        logger.warning("ANALYZE after an import: %s", exc)
    finally:
        current_tenant_id.reset(token)


# ── Import history and undo («تراجع عن الاستيراد») ─────────────────────────────────────────────

ALREADY_UNDONE = Msg("الاستيراد ده اتلغى قبل كده", "This import was already undone")
NOT_FOUND = "عملية الاستيراد مش موجودة"


async def _remember(db: AsyncSession, user, importer: Importer, ev: Evaluation, filename: str, mode: str, counts: dict):
    """The finished import, with what undoing it needs (the importer's undo_record), in the same
    transaction as the rows. An importer that can't be undone records nothing."""
    record_of = getattr(importer, "undo_record", None)
    if record_of is None:
        return None
    from app.platform.imports.models import ImportBatch

    written = [r for r in ev.rows if not r.errors and r.action != "skip"]
    batch = ImportBatch(entity=importer.entity, file_name=(filename or "")[:255], mode=mode, counts=counts,
                        record=record_of(ev.ctx, written), created_by=getattr(user, "id", None),
                        created_by_name=getattr(user, "full_name", None))
    db.add(batch)
    await db.flush()
    return batch


async def _batch(db: AsyncSession, importer: Importer, batch_id, lock: bool = False):
    from sqlalchemy import select

    from app.platform.imports.models import ImportBatch

    found = select(ImportBatch).where(ImportBatch.id == batch_id, ImportBatch.entity == importer.entity)
    batch = (await db.execute(found.with_for_update() if lock else found)).scalar_one_or_none()
    if batch is None:
        raise HTTPException(404, NOT_FOUND)
    return batch


async def undo_reasons(db: AsyncSession, user, importer: Importer, batch) -> list[Msg]:
    """Why the import can't be undone now (nothing: it can): already undone; a record it made or
    changed has had anything else since (a sale, a purchase, a payment, a stock movement); the user
    may not reverse what it recorded; the ledger's opening entry, posted after it, holds its
    balances; the month is closed."""
    if batch.status != "done":
        return [ALREADY_UNDONE]
    reasons = list(await importer.undo_blockers(db, user, batch.record, batch.created_at))
    from app.framework.events import notify

    try:
        async with db.begin_nested():
            await notify("import.undo_check", db, since=batch.created_at, user_id=getattr(user, "id", None))
    except HTTPException as exc:
        reasons.append(Msg(str(exc.detail), str(exc.detail)))
    from app.dependencies import require_open_period

    try:
        await require_open_period(db, user)
    except HTTPException as exc:
        reasons.append(Msg(f"الشهر الحالي مقفول، فالتراجع مش ممكن: {exc.detail}", f"The current month is closed, so it can't be undone: {exc.detail}"))
    return reasons


def _batch_out(batch, reasons: list[Msg] | None) -> dict:
    return {"id": str(batch.id), "entity": batch.entity, "file_name": batch.file_name, "mode": batch.mode,
            "counts": batch.counts, "status": batch.status,
            "created_at": batch.created_at.isoformat() if batch.created_at else None, "created_by_name": batch.created_by_name,
            "undone_at": batch.undone_at.isoformat() if batch.undone_at else None, "undone_by_name": batch.undone_by_name,
            "can_undo": reasons == [] if reasons is not None else False,
            "reasons": [m.as_dict() for m in reasons or []]}


async def history(db: AsyncSession, user, importer: Importer, limit: int = 20) -> list[dict]:
    """The latest imports of this kind, newest first, each with whether it can be undone and why not."""
    from sqlalchemy import select

    from app.platform.imports.models import ImportBatch

    rows = (await db.execute(select(ImportBatch).where(ImportBatch.entity == importer.entity)
                             .order_by(ImportBatch.created_at.desc()).limit(limit))).scalars().all()
    out = []
    for batch in rows:
        out.append(_batch_out(batch, await undo_reasons(db, user, importer, batch)))
    await db.rollback()
    return out


async def file_of(db: AsyncSession, importer: Importer, batch_id) -> str:
    return (await _batch(db, importer, batch_id)).file_name or ""


async def batch_state(db: AsyncSession, user, importer: Importer, batch_id) -> dict:
    batch = await _batch(db, importer, batch_id)
    out = _batch_out(batch, await undo_reasons(db, user, importer, batch))
    await db.rollback()
    return out


async def undo(db: AsyncSession, user, importer: Importer, batch_id, saved: Saved | None = None) -> dict:
    """Undo a finished import in one transaction, if nothing has happened to its records since:
    the importer reverses its opening stock and balances (the ledger reverses their entries, never
    a loss or a write-off), puts back the fields it changed (those not changed again since), and
    deletes the records it made (one used elsewhere is stopped instead). Audited."""
    from datetime import UTC, datetime

    from app.platform.audit.service import log as audit_log

    await _in_turn(db, importer)
    batch = await _batch(db, importer, batch_id, lock=True)
    reasons = await undo_reasons(db, user, importer, batch)
    if reasons:
        raise HTTPException(409, "، ".join(m.ar for m in reasons))
    importer.file_name = batch.file_name or ""
    async with around("import.saving", db):
        result = await importer.undo(db, user, batch.record)
        batch.status = "undone"
        batch.undone_at = datetime.now(UTC)
        batch.undone_by = getattr(user, "id", None)
        batch.undone_by_name = getattr(user, "full_name", None)
        await audit_log(db, "import", "undo", user.id, user.full_name, batch.id,
                        {"entity": batch.entity, "file": batch.file_name, **{k: v for k, v in result.items() if k != "kept"},
                         "kept": [m.ar for m in result.get("kept", [])]},
                        f"تراجع عن استيراد {importer.label} من ملف")
    out = {**_batch_out(batch, None), **{k: v for k, v in result.items() if k != "kept"},
           "kept": [m.as_dict() for m in result.get("kept", [])]}
    if saved:
        await saved(out)
    await db.commit()
    return out


def summary_of(rows: list[Row]) -> dict:
    """What an audit entry records about a finished import."""
    done = [r for r in rows if not r.errors]
    return {"created": sum(r.action == "create" for r in done), "updated": sum(r.action == "update" for r in done),
            "skipped": sum(r.action == "skip" for r in done), "errors": sum(bool(r.errors) for r in rows)}
