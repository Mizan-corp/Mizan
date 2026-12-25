"""Readiness: whether this process can serve requests. Answered by GET /health (app/factory.py).

A release waits for it before moving traffic to a new slot (deploy/server/deploy.sh) and the uptime
monitor polls it (deploy/uptime), so it is 503 unless all three hold:

- the database answers;
- the database has every migration this code carries (schema_migrations against
  app.db.migrations.MIGRATIONS). "Behind" means the database lacks a migration the code has. A
  database that is ahead is fine: that is the old slot while a release migrates for the new code;
- the workspace role (MIZAN_DB_APP_ROLE, default mizan_app) exists and the login role may switch
  to it. Without it, requests bound to a workspace run as the login role, which bypasses RLS
  (app/platform/tenancy/context.py). An empty MIZAN_DB_APP_ROLE turns the role off on purpose; that
  is reported as "off" and is not a fault.

It only reads (two SELECTs in a read-only transaction on one pooled connection) and the whole
check is bounded by TIMEOUT_SECONDS, under the 5 s the release's curl gives it. Whether the process
is alive at all is /healthz (deploy/server/asgi.py), which never touches the database.
"""
import asyncio
import logging

from sqlalchemy import String, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY

from app.db import base as db_base
from app.db import migrations as db_migrations
from app.platform.tenancy import context as tenancy

TIMEOUT_SECONDS = 3.0
LISTED = 5  # pending migrations named in the answer; the count covers the rest

logger = logging.getLogger("mizan.health")
_last_state: tuple | None = None
_inflight: asyncio.Task | None = None

_ROLE_AND_TRACKING = text(
    "SELECT to_regclass('public.schema_migrations') IS NOT NULL AS tracked, "
    "CASE WHEN CAST(:role AS text) = '' THEN 'off' "
    "WHEN NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :role) THEN 'missing' "
    "WHEN pg_has_role(current_user, :role, 'MEMBER') THEN 'usable' "
    "ELSE 'not_granted' END AS app_role"
)
_PENDING = text(
    "SELECT m.id FROM unnest(:ids) WITH ORDINALITY AS m(id, n) "
    "WHERE NOT EXISTS (SELECT 1 FROM schema_migrations s WHERE s.id = m.id) ORDER BY m.n"
).bindparams(bindparam("ids", type_=ARRAY(String)))


async def _probe() -> dict:
    ids = [mid for mid, _ in db_migrations.MIGRATIONS]
    connected = False
    try:
        async with db_base.engine.connect() as conn:
            connected = True
            conn = await conn.execution_options(postgresql_readonly=True)
            row = (await conn.execute(_ROLE_AND_TRACKING, {"role": tenancy.APP_ROLE or ""})).one()
            pending = list((await conn.execute(_PENDING, {"ids": ids})).scalars()) if row.tracked else ids
    except Exception as exc:  # noqa: BLE001 - any failure is "not ready"; the class name says which
        logger.debug("health: database check failed: %s", type(exc).__name__)
        return {"database": "error" if connected else "disconnected"}
    return {"database": "connected", "pending": pending, "app_role": row.app_role}


def _answer(probe: dict) -> tuple[bool, dict]:
    if probe["database"] != "connected":
        return False, {"status": "not_ready", "not_ready": ["database"], "database": probe["database"]}
    pending, role = probe["pending"], probe["app_role"]
    body = {"database": "connected", "migrations": "behind" if pending else "current", "app_role": role}
    problems = [name for name, bad in (("migrations", bool(pending)), ("app_role", role not in ("usable", "off"))) if bad]
    if pending:
        body["pending_count"] = len(pending)
        body["pending"] = pending[:LISTED]
    if problems:
        return False, {"status": "not_ready", "not_ready": problems, **body}
    return True, {"status": "ok", **body}


async def _bounded_probe() -> dict:
    """The probe, waited for at most TIMEOUT_SECONDS.

    A probe stuck on a database that accepts connections but does not answer is left to finish on
    its own instead of being cancelled: cancelling an asyncpg query waits for the server too, which
    is exactly what is not answering (measured with a paused database: the cancelled probe was still
    waiting 20 s later). Until it finishes, every check shares it and reports "timeout", so a hung
    database never costs more than one pooled connection however often /health is polled.
    """
    global _inflight
    if _inflight is None or _inflight.done() or _inflight.get_loop() is not asyncio.get_running_loop():
        _inflight = asyncio.ensure_future(_probe())
    task = _inflight
    done, _ = await asyncio.wait({task}, timeout=TIMEOUT_SECONDS)
    if not done or task.cancelled():
        return {"database": "timeout"}
    return task.result()


async def check() -> tuple[bool, dict]:
    """(ready, body). The body names what is not ready and never carries a secret: no address,
    no user name, no error text (a driver's error can quote the connection string)."""
    global _last_state
    ready, body = _answer(await _bounded_probe())
    state = (ready, tuple(body.get("not_ready", ())), body.get("database"), body.get("pending_count"))
    if state != _last_state:  # polled every few seconds: log the changes, not every answer
        _last_state = state
        if ready:
            logger.info("health: ready")
        else:
            logger.warning("health: not ready: %s", {k: v for k, v in body.items() if k != "status"})
    return ready, body
