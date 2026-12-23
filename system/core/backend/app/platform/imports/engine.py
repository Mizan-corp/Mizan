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
"""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from fastapi import HTTPException
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.imports.reader import MAX_BYTES, MAX_ROWS, FileProblem, Table, read_table
from app.platform.imports.spec import Column, Msg, Option, checked_mapping, read_cell
from app.platform.imports.workbook import errors_xlsx

MODES = ("all", "valid")
# How many rows and messages a preview sends back (the counts are always over the whole file).
SAMPLE_ROWS = 500
MAX_ISSUES = 1000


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


def parse_settings(raw: str | None) -> dict:
    """The form field `settings`: {"mapping": {column: header index}, "options": {...}, "mode"}."""
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        raise HTTPException(422, "إعدادات الاستيراد مش مقروءة") from None
    return value if isinstance(value, dict) else {}


def file_problem(exc: FileProblem) -> HTTPException:
    return HTTPException(400, exc.message)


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
    rows = []
    for line, cells in table.rows:
        row = Row(line=line, cells=cells)
        for col in columns:
            index = mapping.get(col.key)
            if index is None:
                continue
            value, error = read_cell(col, cells[index])
            if error:
                row.errors.append(error)
            elif value is not None:
                row.values[col.key] = value
            elif col.required:
                row.errors.append(Msg(f"«{col.label}» فاضي — لازم يتملى", f"«{col.label_en}» is empty and is required"))
        rows.append(row)
    importer.file_name = filename  # what notes and documents written by the import name
    ctx = await importer.prepare(db, user, options, rows)
    if not problems:
        for row in rows:
            await importer.check(db, ctx, row)
        problems += await importer.problems(db, ctx, rows)
    return Evaluation(table, columns, mapping, options, rows, problems, ctx)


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
        "preview_columns": _preview_columns(importer, ev),
    }


def _preview_columns(importer: Importer, ev: Evaluation) -> list[dict]:
    """The few fields the preview's table of rows shows: the importer's choice, else the first three."""
    chosen = getattr(importer, "preview_columns", None)
    if chosen:
        return chosen()
    return [{"key": c.key, "label": c.label, "label_en": c.label_en} for c in ev.columns[:3]]


def _shown(v) -> str | None:
    return None if v is None else str(v)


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


async def run(db: AsyncSession, user, importer: Importer, content: bytes, filename: str, settings: dict) -> dict:
    """Import the file. Returns what was done ({committed, counts, issues, error_file})."""
    mode = settings.get("mode") if settings.get("mode") in MODES else "all"
    ev = await evaluate(db, user, importer, content, filename, settings)
    base = {**_base(importer, ev, filename), "mode": mode}
    if ev.problems:
        await db.rollback()
        return {**base, "committed": False, "counts": _counts(ev.rows), "issues": _issues(ev.rows),
                "error_file": _error_file(ev, ev.rows)}
    if mode == "all" and any(r.errors for r in ev.rows):
        await db.rollback()
        return {**base, "committed": False, "counts": _counts(ev.rows), "issues": _issues(ev.rows),
                "error_file": _error_file(ev, ev.rows)}
    todo = [r for r in ev.rows if not r.errors and r.action != "skip"]
    await importer.before_apply(db, ev.ctx, todo)
    for row in todo:
        if mode == "all":
            try:
                await importer.apply(db, ev.ctx, row)
            except (HTTPException, IntegrityError, DBAPIError) as exc:
                await db.rollback()
                row.errors.append(_refusal(exc))
                problem = Msg(f"السطر {row.line} اترفض، فمفيش حاجة اتحفظت من الملف", f"Line {row.line} was refused, so nothing from the file was saved")
                return {**base, "committed": False, "problems": [problem.as_dict()], "counts": _counts(ev.rows),
                        "issues": _issues(ev.rows), "error_file": _error_file(ev, ev.rows)}
        else:
            try:
                async with db.begin_nested():
                    await importer.apply(db, ev.ctx, row)
            except (HTTPException, IntegrityError, DBAPIError) as exc:
                row.errors.append(_refusal(exc))
    await importer.finish(db, ev.ctx, ev.rows, filename)
    await db.commit()
    importer.after_commit(ev.ctx)
    done = [r for r in ev.rows if not r.errors]
    counts = {"rows": len(ev.rows),
              "created": sum(r.action == "create" for r in done),
              "updated": sum(r.action == "update" for r in done),
              "skipped": sum(r.action == "skip" for r in done),
              "errors": sum(bool(r.errors) for r in ev.rows),
              "warnings": sum(len(r.warnings) for r in ev.rows)}
    return {**base, "committed": True, "counts": counts, "issues": _issues(ev.rows), "notes": _notes(importer, ev, True),
            "error_file": _error_file(ev, ev.rows)}


def summary_of(rows: list[Row]) -> dict:
    """What an audit entry records about a finished import."""
    done = [r for r in rows if not r.errors]
    return {"created": sum(r.action == "create" for r in done), "updated": sum(r.action == "update" for r in done),
            "skipped": sum(r.action == "skip" for r in done), "errors": sum(bool(r.errors) for r in rows)}
