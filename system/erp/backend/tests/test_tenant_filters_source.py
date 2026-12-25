"""Raw SQL keeps to its workspace by its own WHERE, never by row-level security alone.

A production boot made many TenantScoped tables without RLS (M0-03), so on the server a raw
`DELETE FROM clinic_patients` in a bound request removed every workspace's patients. This scans the
backends' source (not tests, not migrations.py) for raw UPDATE, DELETE, SELECT * and SELECT ... FOR
UPDATE on a TenantScoped table, the table named or built at run time (f"DELETE FROM {table.name}"),
whose statement neither filters on tenant_id nor pins the primary key. A new one fails here; one
that is right without a filter goes in ALLOWED with the reason.

The runtime half is the guard in app/platform/tenancy/context.py (UnfilteredTenantWrite).
"""
import ast
import re
from pathlib import Path

import main  # noqa: F401  (loads every model)
from app.db.base import Base
from app.platform.tenancy.context import TenantScoped

ROOT = Path(__file__).resolve().parents[4]
SOURCES = ("system/core/backend/app", "system/erp/backend", "website/backend/website_api",
           "owner/backend/owner_api", "admin/backend/admin_api")

# "path:VERB:table" -> why it is right without a tenant_id filter.
ALLOWED = {
    "system/core/backend/app/framework/idempotency.py:DELETE:idempotency_keys":
        "the nightly cleanup (idempotency_cleanup job): runs with no workspace bound, over every workspace",
    "system/core/backend/app/platform/site/checkout_draft.py:UPDATE:site_carts":
        "purge_expired, the nightly cleanup (idempotency_cleanup job): clears refused checkouts' drafts "
        "older than 30 minutes, under app.bypass with no workspace bound, over every workspace",
    "system/core/backend/app/platform/site/cart_retention.py:DELETE:site_carts":
        "purge_abandoned, the nightly cleanup (idempotency_cleanup job, #521): removes open carts 30 "
        "days unchanged (a signed-in customer's 90), under app.bypass with no workspace bound, over "
        "every workspace",
    "system/core/backend/app/framework/files.py:DELETE:workspace_file_blobs":
        "delete_prefix: a deleted workspace's uploads under app.bypass, by a path prefix that names the "
        "workspace (files._prefix: t/<tenant_id>/)",
    "system/core/backend/app/activities/general/modules/purchases/routes/suppliers.py:SELECT *:suppliers":
        "its WHERE is built by _filters, which always starts with tenant_id = :tid",
}

_STATEMENT = re.compile(r"\b(UPDATE|DELETE\s+FROM|SELECT\s+\*\s+FROM|SELECT\b(?:(?!\bSELECT\b).)*?\bFROM)\s+"
                        r"(?:ONLY\s+)?(?:public\.)?(\"?\w+\"?|\{[^}]*\})", re.I | re.S)


def _scoped() -> dict[str, tuple[str, ...]]:
    return {m.local_table.name: tuple(c.name for c in m.local_table.primary_key.columns)
            for m in Base.registry.mappers if issubclass(m.class_, TenantScoped)}


def _sql(node) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(str(v.value) if isinstance(v, ast.Constant) else "{" + ast.unparse(v.value) + "}"
                       for v in node.values)
    return None


def _offences(text: str, scoped: dict) -> list[tuple[str, str]]:
    found = []
    matches = list(_STATEMENT.finditer(text))
    for i, m in enumerate(matches):
        verb = " ".join(m.group(1).split()[:2]).upper()
        verb = "UPDATE" if verb.startswith("UPDATE") else "DELETE" if verb.startswith("DELETE") else verb
        rest = text[m.end():matches[i + 1].start()] if i + 1 < len(matches) else text[m.end():]
        if verb == "UPDATE" and not re.match(r"\s+(?:\w+\s+)?SET\b", rest, re.I):
            continue
        if verb.startswith("SELECT") and verb != "SELECT *":
            if not re.search(r"\bFOR\s+UPDATE\b", text, re.I):
                continue
            verb = "SELECT FOR UPDATE"
        table = m.group(2).strip('"')
        if not table.startswith("{") and table not in scoped:
            continue
        if re.search(r"\btenant_id\b", rest):
            continue
        where = re.split(r"\bWHERE\b", rest, maxsplit=1, flags=re.I)
        keys = scoped.get(table, ("id",))
        if len(where) == 2 and all(re.search(rf"(?<![\w$]){k}\s*(=|IN\b)", where[1], re.I) for k in keys):
            continue
        found.append((verb, table))
    return found


def _scan() -> dict[str, list[int]]:
    scoped = _scoped()
    out: dict[str, list[int]] = {}
    for root in SOURCES:
        for path in sorted((ROOT / root).rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if "/tests/" in rel or rel.endswith("/migrations.py"):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            inner = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
            for node in ast.walk(tree):
                text = None if id(node) in inner else _sql(node)
                for verb, table in _offences(text, scoped) if text else ():
                    out.setdefault(f"{rel}:{verb}:{table}", []).append(node.lineno)
    return out


def test_raw_sql_on_tenant_tables_filters_on_the_workspace():
    found = _scan()
    new = {k: v for k, v in found.items() if k not in ALLOWED}
    assert not new, "Raw SQL on a TenantScoped table without a tenant_id filter (add `tenant_id = :t`, or an " \
                    "ALLOWED entry with the reason):\n" + "\n".join(f"  {k} (line {', '.join(map(str, v))})"
                                                                  for k, v in sorted(new.items()))


def test_every_allowed_entry_is_still_needed():
    found = _scan()
    assert not [k for k in ALLOWED if k not in found], "ALLOWED holds entries the source no longer needs"
    assert all(reason.strip() for reason in ALLOWED.values())


def test_it_sees_the_shapes_that_leaked():
    scoped = {"clinic_patients": ("id",), "expenses": ("id",)}
    assert _offences("DELETE FROM {table.name}", scoped) == [("DELETE", "{table.name}")]
    assert _offences("SELECT * FROM {table.name}", scoped) == [("SELECT *", "{table.name}")]
    assert _offences("SELECT e.id FROM expenses e WHERE e.is_recurring FOR UPDATE OF e SKIP LOCKED", scoped) == [
        ("SELECT FOR UPDATE", "expenses")]
    assert _offences("UPDATE expenses SET a = 1 WHERE status = 'x'", scoped) == [("UPDATE", "expenses")]
    assert _offences("DELETE FROM {table.name} WHERE tenant_id = :t", scoped) == []
    assert _offences("UPDATE expenses SET a = 1 WHERE id = :id", scoped) == []
    assert _offences("SELECT * FROM expenses WHERE id = :id FOR UPDATE", scoped) == []
    assert _offences("SELECT a FROM expenses WHERE status = 'x'", scoped) == []  # a plain read: not this check's
    assert _offences("UPDATE tenants SET a = 1", scoped) == []
