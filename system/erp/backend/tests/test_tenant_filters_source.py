"""Raw SQL keeps to its workspace by its own WHERE, never by row-level security alone.

A production boot made many TenantScoped tables without RLS (M0-03), so on the server a raw
`DELETE FROM clinic_patients` in a bound request removed every workspace's patients. This scans the
backends' source (not tests, not migrations.py) for raw UPDATE, DELETE and SELECT on a TenantScoped
table, the table named or built at run time (f"DELETE FROM {table.name}"), whose statement neither
filters on tenant_id nor pins the primary key. A new one fails here; one that is right without a
filter goes in ALLOWED with the reason.

A plain read (_reads) is checked query by query: every TenantScoped table of every query, UNION
branch, CTE and subquery must filter on its own tenant_id, pin its primary key, or be joined by an
equality to a table that does (the rows it points to, or that point to it). The filter must be in the
statement's own text: one added through {where} cannot be seen here, and the next edit can lose it.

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

ONTO_SCHEDULING = ("the clinic's move onto the engine, run by its migration only: every workspace's rooms, hours and bookings, tenant_id "
                   "copied with each, and then counted")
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
    "system/core/backend/app/framework/storage.py:SELECT:workspace_files":
        "generated_everywhere, the nightly storage job: one total of the disk the photos' resized copies "
        "take, under app.bypass with no workspace bound, over every workspace; it returns no rows",
    "system/core/backend/app/platform/auth/services/auth.py:SELECT:users":
        "note_refused_sign_in: a sign-in that names no workspace is looked up by its username in all of "
        "them, as the sign-in itself is, and written down only when one alone has it",
    "system/core/backend/app/platform/permissions/migrate.py:SELECT:users":
        "migrate_users, run by migrations only: gives every workspace's users their roles, each in the "
        "tenant_id of its row",
    "system/core/backend/app/activities/healthcare/modules/clinic/migrate.py:SELECT:{t}":
        "backfill_care_team, run by migrations only: copies every workspace's doctor links, tenant_id "
        "included",
    "system/core/backend/app/activities/healthcare/modules/clinic/audit_without_medical_details.py:SELECT:audit_log":
        "migration 20261229_05 only: cleans every workspace's old entries, each written back by its id",
    "system/core/backend/app/activities/healthcare/modules/clinic/audit_without_medical_details.py:SELECT:clinic_patients":
        "the same: a name is looked up by its workspace and its id together",
    "system/core/backend/app/activities/healthcare/modules/clinic/audit_without_medical_details.py:SELECT:{table}":
        "the same: a record's branch is looked up by its workspace and its number together",
    "system/core/backend/app/activities/healthcare/modules/clinic/onto_scheduling.py:SELECT:clinic_appointments": ONTO_SCHEDULING,
    "system/core/backend/app/activities/healthcare/modules/clinic/onto_scheduling.py:SELECT:clinic_doctor_schedules": ONTO_SCHEDULING,
    "system/core/backend/app/activities/healthcare/modules/clinic/onto_scheduling.py:SELECT:clinic_rooms": ONTO_SCHEDULING,
    "system/core/backend/app/activities/healthcare/modules/clinic/onto_scheduling.py:SELECT:scheduling_booking_resources": ONTO_SCHEDULING,
    "system/core/backend/app/activities/healthcare/modules/clinic/onto_scheduling.py:SELECT:scheduling_bookings": ONTO_SCHEDULING,
    "system/core/backend/app/activities/healthcare/modules/clinic/onto_scheduling.py:SELECT:scheduling_hours": ONTO_SCHEDULING,
    "system/core/backend/app/activities/healthcare/modules/clinic/onto_scheduling.py:SELECT:scheduling_resources": ONTO_SCHEDULING,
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


_FROM = re.compile(r"(?<!DISTINCT\s)\b(?:(LEFT|FULL)\s+(?:OUTER\s+)?JOIN|JOIN|FROM|,)\s+(?:ONLY\s+)?(?:LATERAL\s+)?"
                   r"(?:public\.)?(\"?\w+\"?|\{\d+\})"
                   r"(?:\s+(?:AS\s+)?(?!(?:ON|WHERE|LEFT|FULL|INNER|CROSS|JOIN|GROUP|ORDER|LIMIT|FOR|OFFSET|SET|USING|HAVING)\b)(\w+))?",
                   re.I)
_TAIL = re.compile(r"\b(?:WHERE|GROUP\s+BY|ORDER\s+BY|HAVING|LIMIT|FOR\s+(?:UPDATE|SHARE))\b", re.I)


def _queries(sql: str) -> list[str]:
    """The text of each query of the statement: a parenthesis that opens a SELECT is a query of its
    own, left as QUERY in the text of the one around it."""
    out = [""]
    stack = [(0, False)]
    for part in re.split(r"([()])", sql):
        if part == "(":
            stack.append((stack[-1][0], None))
            continue
        top, own = stack[-1]
        if own is None:  # what the parenthesis opens
            own = bool(re.match(r"\s*(?:SELECT|WITH)\b", part, re.I))
            if own:
                out.append("")
                stack[-1] = (len(out) - 1, True)
                out[top] += " QUERY "
            else:
                out[top] += "("
                stack[-1] = (top, False)
        if part == ")":
            if len(stack) > 1:
                top, own = stack.pop()
                if not own:
                    out[top] += ")"
            continue
        out[stack[-1][0]] += part
    return out


def _reads(text: str, scoped: dict) -> list[str]:
    """The TenantScoped tables a statement's queries read without keeping to one workspace."""
    names: list[str] = []
    sql = re.sub(r"\{[^{}]*\}", lambda m: names.append(m.group()) or "{%d}" % (len(names) - 1), text)
    sql = re.sub(r"--[^\n]*|'(?:[^']|'')*'", " '' ", sql)
    found = []
    for query in _queries(sql):
        for branch in re.split(r"\b(?:UNION|INTERSECT|EXCEPT)\b", query, flags=re.I):
            flat = branch
            while (less := re.sub(r"\([^()]*\)", " ", flat)) != flat:
                flat = less
            start = re.search(r"(?<!DISTINCT )\bFROM\b", flat, re.I if re.search(r"\bSELECT\b", flat, re.I) else 0)
            if not start or re.search(r"\b(?:DELETE|UPDATE)\b", flat[:start.start()]):
                continue  # not a read (one split over two strings has its FROM in the second)
            tables = []  # (alias, table, optional)
            for m in _FROM.finditer(_TAIL.split(flat[start.start():])[0]):
                name = m.group(2).strip('"')
                name = names[int(name[1:-1])] if name.startswith("{") else name
                tables.append((m.group(3) or name, name, bool(m.group(1))))
            order = [a for a, _, _ in tables]
            optional = {a for a, _, left in tables if left}
            held = {a for a, t, _ in tables if not (t in scoped or t.startswith("{"))}
            for a, t, _ in tables:
                col = rf"(?:\b{re.escape(a)}\.|(?<![\w.$:]))" if len(tables) == 1 else rf"\b{re.escape(a)}\."
                fixed = [bool(re.search(rf"{col}{k}\s*(?:=(?!\s*\w+\.\w)|IN\b)", branch, re.I))
                         for k in ("tenant_id", *scoped.get(t, ("id",)))]
                if fixed[0] or all(fixed[1:]):
                    held.add(a)
            links = [(a or order[0], b) for a, b in re.findall(r"(?:\b(\w+)\.|(?<![\w.:$]))\w+(?:::\w+)?\s*=\s*(\w+)\.\w+", branch)]
            links += [(b, a) for a, b in links]
            grew = True
            while grew:
                grew = False
                for a, b in links:
                    # b is of the query around this one (checked there), or held here; a LEFT JOIN's
                    # filter does not hold the tables before it.
                    if a in order and a not in held and (b not in order or b in held and not (
                            b in optional and order.index(a) < order.index(b))):
                        held.add(a)
                        grew = True
            found += [t for a, t, _ in tables if a not in held]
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
                found = _offences(text, scoped) if text else []
                seen = {table for _, table in found}
                found += [("SELECT", table) for table in dict.fromkeys(_reads(text, scoped) if text else ()) if table not in seen]
                for verb, table in found:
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
    assert _offences("SELECT a FROM expenses WHERE status = 'x'", scoped) == []  # a plain read: _reads checks it
    assert _offences("UPDATE tenants SET a = 1", scoped) == []


def test_it_sees_plain_reads_that_leave_the_workspace():
    scoped = {t: ("id",) for t in ("expenses", "expense_vendors", "products", "warehouses", "stock_balances", "sales",
                                   "sale_items", "site_pages")}
    leaks = {
        "SELECT a, b FROM expenses WHERE status = 'x'": ["expenses"],
        "SELECT COUNT(*) FROM expenses e WHERE {where}": ["expenses"],
        "SELECT count(*) FROM {table}": ["{table}"],
        "SELECT a FROM site_pages WHERE slug = :p": ["site_pages"],
        "SELECT a FROM expenses WHERE note = 'tenant_id = 1'": ["expenses"],  # a literal is not a filter
        "FROM expenses e LEFT JOIN expense_vendors v ON v.id = e.vendor_id WHERE 1=1": ["expenses", "expense_vendors"],
        # each table, query, branch and subquery on its own
        "SELECT 1 FROM products p CROSS JOIN warehouses w WHERE p.tenant_id = :t": ["warehouses"],
        "SELECT a FROM expenses WHERE tenant_id = :t UNION SELECT a FROM sales": ["sales"],
        "SELECT (SELECT count(*) FROM sales) AS n, a FROM expenses WHERE tenant_id = :t": ["sales"],
        "WITH x AS (SELECT a FROM sales) SELECT * FROM x": ["sales"],
        "SELECT 1 FROM products p LEFT JOIN (SELECT product_id, SUM(qty) AS q FROM stock_balances GROUP BY 1) b"
        " ON b.product_id = p.id WHERE p.tenant_id = :t": ["stock_balances"],
        # a LEFT JOIN's filter leaves the first table open; one table's tenant_id is not another's filter
        "SELECT 1 FROM expenses e LEFT JOIN expense_vendors v ON v.id = e.vendor_id AND v.tenant_id = :t": ["expenses"],
        "SELECT 1 FROM expenses e JOIN expense_vendors v ON v.tenant_id = e.tenant_id": ["expenses", "expense_vendors"],
    }
    for sql, tables in leaks.items():
        assert _reads(sql, scoped) == tables, sql
    for sql in (
        "SELECT a FROM expenses WHERE tenant_id = :t AND {where}",
        "SELECT a FROM expenses WHERE id = ANY(:ids)",
        "SELECT v.name FROM expenses e LEFT JOIN expense_vendors v ON v.id = e.vendor_id WHERE e.tenant_id = :t",
        "SELECT SUM(si.qty) FROM sale_items si JOIN sales s ON s.id = si.sale_id WHERE s.tenant_id = :t",
        "SELECT v.*, (SELECT count(*) FROM expenses e WHERE e.vendor_id = v.id) AS n FROM expense_vendors v WHERE v.tenant_id = :t",
        "SELECT s.a, EXTRACT(DAY FROM s.created_at) FROM sales s WHERE s.a IS DISTINCT FROM s.b AND s.tenant_id = :t",
        "SELECT s.a FROM tenants t JOIN sales s ON s.tenant_id = t.id",
        "SELECT name FROM tenants",
        "The rows come from expenses, one per line.",
    ):
        assert _reads(sql, scoped) == [], sql
