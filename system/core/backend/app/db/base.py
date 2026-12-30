from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


def _async_url(url: str) -> str:
    if url.startswith(("postgresql://", "postgres://")) and "+asyncpg" not in url:
        return url.replace("postgres://", "postgresql+asyncpg://", 1).replace(
            "postgresql://", "postgresql+asyncpg://", 1
        )
    return url


def _async_engine_settings(url: str) -> tuple[str, dict]:
    """Return (async url, connect_args) sanitizing libpq-only query params
    that asyncpg rejects (sslmode, sslrootcert, sslcert, sslkey, channel_binding)."""
    connect_args: dict = {}
    parts = urlsplit(url)
    if parts.query:
        query = parse_qsl(parts.query)
        sslmode = next((v for k, v in query if k == "sslmode"), None)
        if sslmode and sslmode not in ("disable", "allow", "prefer"):
            connect_args["ssl"] = "require"
        kept = [q for q in query if q[0] not in ("sslmode", "sslrootcert", "sslcert", "sslkey", "channel_binding")]
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment))
    return url, connect_args


# How the pool is sized and what a statement may do (settings, so a host changes them without a
# release; app/core/config.py).
#
# The outage these exist for (2026-12-30): the box's disk slowed queries past the 15 s the pool
# waited for a free connection, every connection stayed busy with a query that was still running,
# the pool never came back on its own, /api/health could not answer and the API stayed down until
# someone restarted it. So:
#
# - statement_timeout: one statement may not run longer than this. A query the disk is holding up
#   is cancelled by the server and its connection goes back to the pool, instead of holding it
#   until it finishes. 15 s is far above a normal request on this box and below pool_timeout, so a
#   queued request outlives one stuck query instead of timing out behind it.
# - idle_in_transaction_session_timeout: a connection left inside an open transaction is one the
#   pool never gets back by itself. 5 minutes is long enough for a request that talks to a slow
#   outside service inside its transaction, and short enough that a leaked one does not take a
#   connection for the rest of the process's life.
#
# The size: one uvicorn worker per slot (deploy/server/Dockerfile.api), and two slots are up
# together only while a release moves the edge. 10 + 5 overflow = 15 per slot, 30 across a
# release, against the 40 Postgres allows on the box (deploy/server/compose.yaml); the rest is
# for the standby's walreceiver, the guard's psql, a backup's pg_dump and an operator.
STATEMENT_TIMEOUT_MS = settings.DB_STATEMENT_TIMEOUT_MS
IDLE_IN_TRANSACTION_TIMEOUT_MS = settings.DB_IDLE_IN_TRANSACTION_TIMEOUT_MS

_async_url, _connect_args = _async_engine_settings(_async_url(settings.DATABASE_URL))
_connect_args.setdefault("server_settings", {})["search_path"] = "public"
if STATEMENT_TIMEOUT_MS:
    _connect_args["server_settings"]["statement_timeout"] = str(STATEMENT_TIMEOUT_MS)
if IDLE_IN_TRANSACTION_TIMEOUT_MS:
    _connect_args["server_settings"]["idle_in_transaction_session_timeout"] = str(IDLE_IN_TRANSACTION_TIMEOUT_MS)

engine = create_async_engine(
    _async_url,
    connect_args=_connect_args,
    echo=False,
    hide_parameters=True,  # errors and logs show the SQL, not the values (customers' data, salaries)
    # A connection that died while it sat in the pool (a database restart, a fenced primary) is
    # discarded instead of handed to a request.
    pool_pre_ping=True,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_recycle=settings.DB_POOL_RECYCLE,
    pool_timeout=settings.DB_POOL_TIMEOUT,
)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


class Base(DeclarativeBase):
    pass


async def allow_long_statements(conn) -> None:
    """Lift the statement limit for the rest of this transaction: migrations, backfills and
    one-off tools, which are allowed to take minutes and serve no request. Everything that runs
    inside a request keeps the limit (app/db/migrate.py calls this, nothing in a handler does)."""
    if STATEMENT_TIMEOUT_MS:
        await conn.execute(text("SET LOCAL statement_timeout = 0"))


async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            # release the connection with no tenant bound (pool hygiene)
            try:
                from app.platform.tenancy.context import unbind_tenant
                await unbind_tenant(session)
            except Exception:
                pass
