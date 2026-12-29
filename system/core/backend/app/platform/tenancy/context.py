"""Row-level multi-tenancy.

Every tenant-owned row carries tenant_id (TenantScoped mixin). Reads and
writes are scoped automatically:

- Reads/updates/deletes: `with_loader_criteria` injects `tenant_id == ctx`
  into every ORM statement while a tenant is in context.
- Inserts: `before_flush` stamps tenant_id from context when left unset.

The context is set by `get_current_user` from the authenticated user, or
explicitly by public routes (storefront) after resolving their tenant.
Scripts and migrations run with no context and see everything.
"""
import logging
import os
import re
import sys
import time
import uuid
from contextvars import ContextVar

from sqlalchemy import CompoundSelect, ForeignKey, event
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.engine import Engine
from sqlalchemy.pool import Pool
from sqlalchemy.orm import Mapped, Session, declared_attr, mapped_column, with_loader_criteria

current_tenant_id: ContextVar[uuid.UUID | None] = ContextVar("current_tenant_id", default=None)


def bound_tenant_id() -> uuid.UUID:
    """The bound workspace, for an explicit `tenant_id = :t` filter. Raises when none is bound: a
    filter on NULL matches nothing, so the caller would silently read and change nothing."""
    tid = current_tenant_id.get()
    if tid is None:
        raise RuntimeError(f"{sys._getframe(1).f_code.co_name}() needs a bound workspace (bind_tenant), and none is bound")
    return tid


class TenantScoped:
    """Mixin for models whose rows belong to exactly one tenant."""

    @declared_attr
    def tenant_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(
            UUID(as_uuid=True),
            ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )


_tenancy_events_installed = False


class UnfilteredTenantWrite(RuntimeError):
    """A bulk UPDATE or DELETE on a workspace's table, run while a workspace is bound, whose WHERE
    neither filters on tenant_id nor pins the primary key. Refused: a table without row-level
    security would let it change every workspace's rows."""


_WRITE = re.compile(r'^\s*(UPDATE|DELETE\s+FROM)\s+(?:ONLY\s+)?(?:"?public"?\.)?"?(\w+)"?', re.I)
_WHERE = re.compile(r"\bWHERE\b", re.I)
_TENANT_FILTER = re.compile(r'\btenant_id"?\s*(=|IN\b|IS\s+NOT\s+DISTINCT\s+FROM\b)', re.I)
_BYPASS_SET = re.compile(r"set_config\(\s*'app\.bypass'\s*,\s*'(on|off)'", re.I)
_BYPASS_RESET = re.compile(r"\bRESET\s+(app\.bypass|ALL)\b", re.I)
_BYPASS_KEY = "mizan_rls_bypass"
_scoped_keys: dict[str, tuple[str, ...]] = {}
_scoped_mappers = -1


def _tenant_scoped_keys() -> dict[str, tuple[str, ...]]:
    """TenantScoped table -> its primary key columns, from the loaded models."""
    global _scoped_mappers
    from app.db.base import Base

    mappers = Base.registry.mappers
    if len(mappers) != _scoped_mappers:
        _scoped_keys.clear()
        for m in mappers:
            if issubclass(m.class_, TenantScoped):
                _scoped_keys[m.local_table.name] = tuple(c.name for c in m.local_table.primary_key.columns)
        _scoped_mappers = len(mappers)
    return _scoped_keys


def unfiltered_write(statement: str) -> str | None:
    """The TenantScoped table a bulk UPDATE/DELETE writes without filtering on tenant_id or pinning
    every primary key column (as the ORM's own saves do: WHERE t.id = $1); None otherwise."""
    m = _WRITE.match(statement)
    if not m:
        return None
    keys = _tenant_scoped_keys().get(m.group(2))
    if keys is None:
        return None
    parts = _WHERE.split(statement, maxsplit=1)
    if len(parts) == 2:
        where = parts[1]
        if _TENANT_FILTER.search(where):
            return None
        if all(re.search(rf'(?<![\w$])"?{re.escape(k)}"?\s*(=|IN\b)', where, re.I) for k in keys):
            return None
    return m.group(2)


def _guard_bulk_writes(conn, cursor, statement, parameters, context, executemany) -> None:
    """Refuse a bound transaction's unfiltered bulk write (see UnfilteredTenantWrite). Transactions
    with no workspace bound, or with the RLS bypass on (platform code), are not checked."""
    bypass = _BYPASS_SET.search(statement)
    if bypass or _BYPASS_RESET.search(statement):
        conn.info[_BYPASS_KEY] = bool(bypass) and bypass.group(1).lower() == "on"
        return
    if statement.lstrip()[:6].upper() not in ("UPDATE", "DELETE"):
        return
    tid = current_tenant_id.get()
    if tid is None or conn.info.get(_BYPASS_KEY):
        return
    table = unfiltered_write(statement)
    if table is None:
        return
    first_line = statement.strip().splitlines()[0][:200]
    logging.getLogger("mizan.tenancy").error(
        "Refused a bulk write on %s without a tenant_id filter while workspace %s is bound: %s",
        table, tid, first_line)
    raise UnfilteredTenantWrite(
        f"Refused: a bulk write on {table} must filter on tenant_id while a workspace is bound ({first_line})")


def _end_bypass(conn) -> None:
    conn.info.pop(_BYPASS_KEY, None)


def _end_bypass_on_checkin(dbapi_connection, connection_record) -> None:
    if connection_record is not None:
        connection_record.info.pop(_BYPASS_KEY, None)


# While a workspace is bound, every transaction runs as this role (SET LOCAL ROLE), which has no
# BYPASSRLS: the connection's login role may bypass RLS (Neon's owner, a local superuser), and
# then RLS would not isolate raw SQL at all (#112). Transaction-local, so it is safe behind
# PgBouncer in transaction mode. Scripts and migrations (no workspace bound) keep the login role.
APP_ROLE = os.environ.get("MIZAN_DB_APP_ROLE", "mizan_app")
_role_ready: bool = False
_role_checked_at: float = 0.0


def restrict_to_app_role(connection) -> None:
    """Run the rest of this transaction as APP_ROLE (sync connection; called in a transaction)."""
    global _role_ready, _role_checked_at
    if not APP_ROLE:
        return
    from sqlalchemy import text

    if not _role_ready and time.monotonic() - _role_checked_at > 60:
        _role_checked_at = time.monotonic()
        _role_ready = bool(connection.execute(text(
            "SELECT CASE WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :r)"
            " THEN pg_has_role(current_user, :r, 'MEMBER') ELSE false END"
        ), {"r": APP_ROLE}).scalar())
        if not _role_ready:
            logging.getLogger("mizan.tenancy").critical(
                "Database role %r is missing or not granted to the login role: workspace isolation "
                "relies on RLS, which this login role may bypass. Apply the migrations (#112).", APP_ROLE)
    if _role_ready:
        connection.exec_driver_sql(f'SET LOCAL ROLE "{APP_ROLE}"')


def install_tenancy_events() -> None:
    """Attach global scoping listeners to the sync Session class (all sessions).

    Idempotent: services built in the same process must not stack listeners.
    """
    global _tenancy_events_installed
    if _tenancy_events_installed:
        return
    _tenancy_events_installed = True

    # Raw SQL keeps to the bound workspace by its own WHERE, not by RLS alone: a table without RLS
    # would otherwise let one workspace's bulk write change every workspace's rows.
    event.listen(Engine, "before_cursor_execute", _guard_bulk_writes)
    event.listen(Engine, "commit", _end_bypass)
    event.listen(Engine, "rollback", _end_bypass)
    event.listen(Pool, "checkin", _end_bypass_on_checkin)

    @event.listens_for(Session, "after_begin")
    def _set_pg_tenant(session, transaction, connection):
        tid = current_tenant_id.get()
        if tid is not None:
            from sqlalchemy import text
            connection.execute(
                text("SELECT set_config('app.tenant_id', :t, true)"),
                {"t": str(tid)},
            )
            restrict_to_app_role(connection)

    @event.listens_for(Session, "do_orm_execute")
    def _scope_statements(execute_state):
        if not (execute_state.is_select or execute_state.is_update or execute_state.is_delete):
            return
        tid = current_tenant_id.get()
        if tid is None:
            return
        execute_state.statement = execute_state.statement.options(
            with_loader_criteria(
                TenantScoped,
                lambda cls: cls.tenant_id == tid,
                include_aliases=True,
            )
        )
        # A union (intersect, except) run by itself keeps the first workspace's id in SQLAlchemy's compiled cache and gives it
        # to the next one: compile it for each call. Inside a select, as a subquery or a CTE, it has always been right.
        if isinstance(execute_state.statement, CompoundSelect):
            execute_state.update_execution_options(compiled_cache=None)

    @event.listens_for(Session, "before_flush")
    def _stamp_tenant(session, flush_context, instances):
        tid = current_tenant_id.get()
        for obj in session.new:
            if isinstance(obj, TenantScoped):
                obj_tid = getattr(obj, "tenant_id", None)
                if obj_tid is None:
                    if tid is not None:
                        obj.tenant_id = tid
                elif tid is not None and str(obj_tid) != str(tid):
                    raise PermissionError(
                        f"Tenant isolation mismatch: {obj.__class__.__name__} carrying tenant_id={obj_tid} "
                        f"does not match active tenant_id={tid}"
                    )


async def primary_tenant_id(db) -> uuid.UUID | None:
    """The platform's first (default) workspace — legacy users land here."""
    from sqlalchemy import select

    from app.platform.tenancy.models import Tenant

    res = await db.execute(select(Tenant.id).order_by(Tenant.created_at).limit(1))
    return res.scalar()


async def bind_tenant(db, tid: uuid.UUID | None) -> None:
    """Bind the tenant to BOTH the request context (ORM stamping/scoping)
    and the Postgres GUC (RLS — enforces raw SQL too). Uses transaction-local
    setting (true) so the pool automatically clears on commit/rollback."""
    from sqlalchemy import text
    current_tenant_id.set(tid)
    if tid is not None:
        await db.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tid)})
        conn = await db.connection()
        await conn.run_sync(restrict_to_app_role)


async def unbind_tenant(db) -> None:
    from sqlalchemy import text
    current_tenant_id.set(None)
    try:
        await db.execute(text("RESET app.tenant_id"))
        await db.execute(text("RESET app.bypass"))
        await db.execute(text("RESET ROLE"))
    except Exception:
        pass  # connection already gone
