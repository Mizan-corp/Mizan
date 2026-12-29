"""Document numbers per workspace (PLAT-6): INV-000001, RET-000001, DEP-000001… each workspace
counts its own, under a row lock on its counter (doc_counters), so two documents never get the
same number and one workspace's numbers say nothing about another's. The formats are the ones
the global invoice_seq gave."""
import re
from collections.abc import Awaitable, Callable
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import current_tenant_id

# Where numbers of each kind were already given (before the counter existed, or by the demo data):
# a workspace's first counter starts after the highest of them.
_SOURCES = {
    "DEP": ("sales", "archived_documents", "safe_deposits"),
}
_DEFAULT_SOURCES = ("sales", "archived_documents")
_COLUMN = {"sales": "invoice_number", "archived_documents": "doc_number", "safe_deposits": "doc_number"}


async def _highest_given(db: AsyncSession, prefix: str) -> int:
    pattern = f"^{prefix}-([0-9]{{1,18}})$"
    parts = " UNION ALL ".join(
        f"SELECT substring({_COLUMN[t]} from :pat)::bigint AS n FROM {t} "
        "WHERE tenant_id = COALESCE(CAST(:tid AS uuid), NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
        f"AND {_COLUMN[t]} LIKE :like"
        for t in _SOURCES.get(prefix, _DEFAULT_SOURCES))
    return int((await db.execute(text(f"SELECT COALESCE(MAX(n), 0) FROM ({parts}) x"),
                                 {"pat": pattern, "like": f"{prefix}-%", "tid": current_tenant_id.get()})).scalar() or 0)


async def next_value(db: AsyncSession, prefix: str, *,
                     highest: Callable[[], Awaitable[int]] | None = None, step: int = 1) -> int:
    """The next number of `prefix` in the bound workspace (in the caller's transaction: a rolled
    back document gives its number back). `highest` says where a new counter starts after (by
    default the documents that used the global sequence). With `step` 0 it is the last one given."""
    tid = current_tenant_id.get()
    params = {"tid": tid, "t": prefix, "step": step}
    value = (await db.execute(text(
        "UPDATE doc_counters SET last_value = last_value + :step, updated_at = now() "
        "WHERE tenant_id = COALESCE(CAST(:tid AS uuid), NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
        "AND doc_type = :t RETURNING last_value"), params)).scalar()
    if value is None:
        start = await (highest() if highest else _highest_given(db, prefix))
        value = (await db.execute(text(
            "INSERT INTO doc_counters (tenant_id, doc_type, last_value) "
            "VALUES (COALESCE(CAST(:tid AS uuid), NULLIF(current_setting('app.tenant_id', true), '')::uuid), :t, :v) "
            "ON CONFLICT (tenant_id, doc_type) DO UPDATE SET last_value = doc_counters.last_value + :step, updated_at = now() "
            "RETURNING last_value"), {**params, "v": start + step})).scalar()
    return int(value)


async def hold(db: AsyncSession, prefix: str) -> None:
    """The counter of `prefix`, locked now for a number this transaction takes later."""
    await next_value(db, prefix, step=0)


async def next_number(db: AsyncSession, prefix: str) -> str:
    """`INV-000123`: the prefix and the workspace's next number, six digits at least."""
    return f"{prefix}-{await next_value(db, prefix):06d}"


# Codes in a format (E1-01, website orders first): capital letters, digits and "-", the date tokens
# {YYYY} {YY} {MM} {YYMM}, and one {seqN} at the end (N digits at least): "ORD-{YYMM}-{seq4}" gives
# ORD-2612-0001, ORD-2612-0002… The text before {seqN} on the day of the document is its series,
# counted on its own: a format with the month in it starts again at 1 each month.
_CODE_FORMAT = re.compile(r"(?P<series>[A-Z](?:[A-Z0-9-]|\{(?:YYYY|YYMM|YY|MM)\})*)\{seq(?P<width>[1-9])\}")
# The series is the counter's doc_type (varchar(16)), and never one of the documents' own prefixes.
_RESERVED = {"INV", "RET", "QUO", "DRF", "DEP", "JE"}
_IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]*")


def code_series(fmt: str, when: date) -> tuple[str, int]:
    """The series a format gives on `when` ("ORD-2612-") and the sequence's width; ValueError for a
    format this module can't number."""
    m = _CODE_FORMAT.fullmatch(fmt or "")
    if m is None:
        raise ValueError(f"code format {fmt!r}: letters, digits, '-', {{YYYY}} {{YY}} {{MM}} {{YYMM}}, "
                         "then {seqN} at the end")
    series = (m["series"].replace("{YYYY}", f"{when:%Y}").replace("{YYMM}", f"{when:%y%m}")
              .replace("{YY}", f"{when:%y}").replace("{MM}", f"{when:%m}"))
    key = series.rstrip("-")
    if len(key) > 16 or key in _RESERVED:
        raise ValueError(f"code format {fmt!r}: its series {key!r} is too long or a document prefix")
    return series, int(m["width"])


async def next_code(db: AsyncSession, fmt: str, *, when: date, table: str, column: str) -> str:
    """The bound workspace's next code in `fmt` for a document dated `when`. A series' first code
    comes after the highest one `table.column` already holds in the workspace, so codes given before
    the counter (or by hand) are never given again."""
    series, width = code_series(fmt, when)
    if not (_IDENTIFIER.fullmatch(table) and _IDENTIFIER.fullmatch(column)):
        raise ValueError("table and column are identifiers")

    async def highest() -> int:
        # The series holds only [A-Z0-9-]: nothing in it is special to LIKE or to a regex.
        return int((await db.execute(text(
            f"SELECT COALESCE(MAX(substring({column} from :pat)::bigint), 0) FROM {table} "
            f"WHERE tenant_id = COALESCE(CAST(:tid AS uuid), NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
            f"AND {column} LIKE :like"),
            {"pat": f"^{series}([0-9]{{1,18}})$", "like": f"{series}%", "tid": current_tenant_id.get()})).scalar() or 0)

    return f"{series}{await next_value(db, series.rstrip('-'), highest=highest):0{width}d}"
