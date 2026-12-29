"""The audit trail: who did what, when, in which branch, and what it was before.

`log` writes in the caller's transaction, so an action and its record are saved together or not at all.
A row never holds a password, a token or a customer's details: `changed(…, private=…)` says that a
phone number changed, not what it was."""
import json
import re
import uuid
from collections.abc import Collection, Mapping
from decimal import Decimal, InvalidOperation

from fastapi.encoders import jsonable_encoder
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import current_tenant_id

_SECRET = re.compile(r"passw|secret|token|credential|api_?key|private_?key", re.I)  # a name like these is always private
_LONGEST, _MOST = 200, 50  # of a text and of a list in a row: a changed paragraph isn't kept twice in full


async def log(
    db: AsyncSession,
    entity_type: str,
    action: str,
    user_id: uuid.UUID | None = None,
    user_name: str | None = None,
    entity_id: uuid.UUID | None = None,
    changes: dict | None = None,
    note: str | None = None,
    *,
    branch_id: uuid.UUID | None = None,
    tenant_id: uuid.UUID | None = None,
):
    """`entity_type` and `action` are declared by the owner in its `audited.py` (actions.py).
    Without `user_name` it is the user's name now. `tenant_id`: only where no workspace is bound yet
    (signing in)."""
    await log_many(db, entity_type, [(action, entity_id, changes, note)], user_id, user_name, branch_id=branch_id, tenant_id=tenant_id)


async def log_many(
    db: AsyncSession,
    entity_type: str,
    entries: list[tuple[str, uuid.UUID | None, dict | None, str | None]],
    user_id: uuid.UUID | None = None,
    user_name: str | None = None,
    *,
    branch_id: uuid.UUID | None = None,
    tenant_id: uuid.UUID | None = None,
):
    """Entries of one person's work in one branch over many records, each (action, entity id, changes, note),
    written together."""
    if not entries:
        return
    # Write only columns the canonical model and migration suite guarantee. Supply id explicitly: raw SQL
    # bypasses the ORM default and the migration suite sets no server default on audit_log.id, so omitting
    # it violates NOT NULL on model-provisioned databases (SQLSTATE 23502).
    same = {"entity_type": entity_type, "user_id": user_id, "user_name": user_name, "branch_id": branch_id}
    if tid := tenant_id or current_tenant_id.get():
        same["tenant_id"] = tid
    rows = [{**same, "id": str(uuid.uuid4()), "entity_id": entity_id, "action_type": action, "reason": note,
             "details": json.dumps(jsonable_encoder(changes), ensure_ascii=False) if changes else None}
            for action, entity_id, changes, note in entries]
    values = {c: f":{c}" for c in rows[0]}
    if user_id and not user_name:
        values["user_name"] = "(SELECT full_name FROM users WHERE id = :user_id)"
        for row in rows:
            del row["user_name"]
    await db.execute(text(f"INSERT INTO audit_log ({', '.join(values)}) VALUES ({', '.join(values.values())})"),  # noqa: S608
                     rows if len(rows) > 1 else rows[0])


def changed(before: Mapping, after: Mapping, *, private: Collection[str] = ()) -> dict:
    """{field: {"from", "to"}} for the fields of `after` whose value isn't what it was in `before`; for a
    `private` one only {"hidden": true}. Of a set of values (a dict) only those that differ."""
    out = {}
    for field, new in after.items():
        old = before.get(field)
        if _same(old, new):
            continue
        if field in private or _SECRET.search(field):
            out[field] = {"hidden": True}
            continue
        if isinstance(old, dict) and isinstance(new, dict):
            differ = [k for k in {**old, **new} if not _same(old.get(k), new.get(k))]
            old, new = {k: old.get(k) for k in differ}, {k: new.get(k) for k in differ}
        out[field] = {"from": _short(old), "to": _short(new)}
    return out


async def with_names(db: AsyncSession, changes: dict, tables: dict[str, str]) -> dict:
    """`changes` (from `changed`) with the ids of the fields in `tables` ({field: the table its records are
    in}) as those records' names now: a category or a branch may be gone when the row is read."""
    for field, table in tables.items():
        if field in changes and "hidden" not in changes[field]:
            sides = changes[field]
            ids = [str(i) for side in sides.values() for i in (side if isinstance(side, list) else [side]) if i]
            rows = (await db.execute(text(f"SELECT id, name FROM {table} WHERE id = ANY(CAST(:ids AS uuid[]))"), {"ids": ids})).all()  # noqa: S608
            names = {str(r.id): r.name for r in rows}
            changes[field] = {k: [names.get(str(i)) for i in side] if isinstance(side, list) else names.get(str(side)) for k, side in sides.items()}
    return changes


def _same(a, b) -> bool:
    """12 is 12.00, an id is its text and empty is nothing; but no limit (None) isn't a limit of 0."""
    if a == b or isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float, Decimal)) or isinstance(b, (int, float, Decimal)):
        try:
            return Decimal(str(a)) == Decimal(str(b))
        except InvalidOperation:
            return False
    return str("" if a is None else a) == str("" if b is None else b)


def _short(value):
    if isinstance(value, Decimal):
        return f"{value.normalize():f}"
    if isinstance(value, (list, tuple, set)):
        return [_short(v) for v in list(value)[:_MOST]] + (["…"] if len(value) > _MOST else [])
    value = jsonable_encoder(value)
    whole = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return value if len(whole) <= _LONGEST else whole[:_LONGEST] + "…"
