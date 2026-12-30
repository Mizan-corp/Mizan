"""Storage quota (ADR-006 D3): what a workspace stores, analysed by module.

What counts: its database rows (each table's rows times that table's average row size), the
data of removed modules that is kept, exports taken before deleting a module's data, and
the files its records point to. Limits come from the plan: a warning at 80%; at 100% new
uploads are refused, while sales and daily work never stop.

What doesn't: the widths the platform makes from a workspace's photos (platform/site/photos.py),
neither their files nor their records. The owner uploaded one photo. `measure` returns their size as
`generated_bytes` and the nightly job logs it, so the platform still sees the disk they take; the job's message has the total.

Measuring touches every workspace table, so the result is kept in storage_usage and refreshed
by the nightly job, or on demand when it's older than a few minutes.
"""
from __future__ import annotations

import logging
import os
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import BigInteger, DateTime, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.catalog import canonical_module
from app.db.base import Base

log = logging.getLogger(__name__)

WARN_AT = 0.8
FRESH = timedelta(minutes=10)
DEFAULT_ROW_BYTES = 200
# Tables that hold records of the generated widths -> the rows of the workspace's own.
_OWN_ROWS = {
    "workspace_files": "kind <> ALL(:widths)",
    "workspace_file_blobs": "url NOT IN (SELECT url FROM workspace_files WHERE tenant_id = :t AND kind = ANY(:widths))",
    "site_media": "false",  # what the pipeline knows of each photo
}


class StorageUsage(Base):
    """The last measurement of a workspace's storage (one row per workspace)."""
    __tablename__ = "storage_usage"

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    by_module: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


def _table_modules() -> dict[str, str]:
    """table -> the module whose models define it ('core' for the platform's own)."""
    from app.framework.composition import module_tables
    from app.framework.loader import module_dirs

    out: dict[str, str] = {}
    for module_id in module_dirs():
        for table in module_tables(module_id):
            out.setdefault(table.name, module_id)
    return out


def _file_bytes(paths: list[str]) -> int:
    from app.core.config import settings

    total = 0
    root = getattr(settings, "UPLOAD_DIR", "uploads")
    for url in paths:
        if not url or not url.startswith("/uploads/"):
            continue
        path = os.path.join(root, url.removeprefix("/uploads/"))
        if os.path.isfile(path):
            total += os.path.getsize(path)
    return total


async def measure(db: AsyncSession, tenant_id) -> dict:
    """Measure now, the workspace's rows only (each count filters on it; RLS is a second wall)."""
    tables = (await db.execute(text("""
        SELECT c.relname, pg_total_relation_size(c.oid) AS bytes, GREATEST(c.reltuples, 0) AS tuples
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
          AND EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.oid AND a.attname = 'tenant_id' AND NOT a.attisdropped)
    """))).all()
    from app.framework.files import WIDTH_KINDS, total_bytes, width_bytes

    owners = _table_modules()
    kept = {canonical_module(m) for m in (await db.execute(text(
        "SELECT module_id FROM module_retention WHERE tenant_id = :t AND mode = 'kept'"), {"t": tenant_id})).scalars()}
    by_module: dict[str, dict] = {}
    for name, size, tuples in tables:
        own = _OWN_ROWS.get(name)
        rows = await db.scalar(text(f'SELECT count(*) FROM "{name}" WHERE tenant_id = :t' + (f" AND {own}" if own else "")),
                               {"t": tenant_id, **({"widths": list(WIDTH_KINDS)} if own and ":widths" in own else {})})
        if not rows:
            continue
        per_row = (size / tuples) if tuples and tuples > 0 else DEFAULT_ROW_BYTES
        module = owners.get(name, "core")
        entry = by_module.setdefault(module, {"bytes": 0, "rows": 0, "kept": module in kept})
        entry["bytes"] += int(rows * per_row)
        entry["rows"] += rows
    exports = await db.scalar(text("SELECT COALESCE(sum(length(export)), 0) FROM module_retention"
                                   " WHERE tenant_id = :t AND export IS NOT NULL"), {"t": tenant_id})
    if exports:
        by_module["module_exports"] = {"bytes": int(exports), "rows": 0, "kept": False}
    # Files the files service stored (their real sizes), plus older ones on an on-site disk.
    files = await total_bytes(db, tenant_id) + _file_bytes(list((await db.execute(text("""
        SELECT image_url FROM products WHERE tenant_id = :t AND image_url IS NOT NULL
        UNION ALL SELECT value FROM store_settings WHERE tenant_id = :t AND key = 'logo_url'
        EXCEPT SELECT url FROM workspace_files WHERE tenant_id = :t
    """), {"t": tenant_id})).scalars()))
    if files:
        by_module["files"] = {"bytes": files, "rows": 0, "kept": False}
    total = sum(e["bytes"] for e in by_module.values())
    await db.execute(text("""
        INSERT INTO storage_usage (tenant_id, measured_at, total_bytes, by_module) VALUES (:t, now(), :b, CAST(:m AS jsonb))
        ON CONFLICT (tenant_id) DO UPDATE SET measured_at = now(), total_bytes = EXCLUDED.total_bytes, by_module = EXCLUDED.by_module
    """), {"t": tenant_id, "b": total, "m": __import__("json").dumps(by_module)})
    generated = await width_bytes(db, tenant_id)
    log.info("storage of workspace %s: %d bytes in its quota (%d of files), and %d bytes of photo widths outside it",
             tenant_id, total, files, generated)
    return {"total_bytes": total, "by_module": by_module, "generated_bytes": generated, "measured_at": datetime.now(UTC)}


SPECIAL = {"core": "النظام والمستخدمون والسجلات", "module_exports": "نسخ بيانات الوحدات المحذوفة", "files": "الملفات والصور"}


def _name(module_id: str) -> str:
    from app.framework.loader import manifest_index

    return SPECIAL.get(module_id) or manifest_index().get(module_id, {}).get("name", module_id)


async def limit_bytes(db: AsyncSession, tenant_id) -> int:
    from app.platform.billing.plans import get_plan_limits

    plan = await db.scalar(text("SELECT plan FROM tenants WHERE id = :t"), {"t": tenant_id})
    return int(get_plan_limits(plan or "trial")["max_storage_mb"]) * 1024 * 1024


async def usage(db: AsyncSession, tenant_id, refresh: bool = False) -> dict:
    """The workspace's storage: used, limit, state (ok, warn, full) and the analysis by module."""
    row = (await db.execute(text("SELECT measured_at, total_bytes, by_module FROM storage_usage WHERE tenant_id = :t"),
                            {"t": tenant_id})).first()
    if row is None or refresh and datetime.now(UTC) - row.measured_at > FRESH:
        measured = await measure(db, tenant_id)
        used, by_module, at = measured["total_bytes"], measured["by_module"], measured["measured_at"]
    else:
        used, by_module, at = row.total_bytes, row.by_module, row.measured_at
    limit = await limit_bytes(db, tenant_id)
    share = used / limit if limit else 0
    return {
        "used_bytes": used, "limit_bytes": limit, "percent": round(share * 100, 1),
        "state": "full" if share >= 1 else "warn" if share >= WARN_AT else "ok",
        "measured_at": at.isoformat() if hasattr(at, "isoformat") else at,
        "by_module": sorted(({"module": k, "name": _name(k), **v} for k, v in (by_module or {}).items()),
                            key=lambda e: -e["bytes"]),
    }


async def ensure_room(db: AsyncSession, incoming: int) -> None:
    """Refuse an upload when the bound workspace is out of storage (daily work is never blocked)."""
    from app.platform.tenancy.context import current_tenant_id

    tenant_id = current_tenant_id.get()
    if tenant_id is None:
        return
    u = await usage(db, tenant_id)
    if u["used_bytes"] + incoming > u["limit_bytes"]:
        raise HTTPException(413, "مساحة التخزين ممتلئة: لا يمكن رفع ملفات جديدة. حرّر مساحة أو رقِّ الباقة من لوحة المالك؛ البيع والعمل اليومي مستمران.")


async def measure_all(db: AsyncSession) -> int:
    """Nightly: measure every active workspace, and warn those past 80%."""
    from app.platform.notifications.write import notify_people
    from app.platform.tenancy.context import bind_tenant, current_tenant_id

    tenants = (await db.execute(text("SELECT id FROM tenants WHERE status <> 'deleted'"))).scalars().all()
    for tid in tenants:
        await bind_tenant(db, tid)
        u = await usage(db, tid, refresh=True)
        if u["state"] != "ok":
            recent = await db.scalar(text("""
                SELECT 1 FROM notifications WHERE tenant_id = :t AND type = 'storage_alert'
                  AND created_at > now() - interval '1 day' LIMIT 1
            """), {"t": tid})
            if not recent:
                full = u["state"] == "full"
                await notify_people(
                    db, "settings", tenant_id=tid, type="storage_alert", severity="error" if full else "warning", link="/settings/plan",
                    title=("مساحة التخزين اتملت" if full else "مساحة التخزين قرّبت تتملي",
                           "Storage is full" if full else "Storage is nearly full"),
                    body=(f"مستخدم {u['percent']}% من مساحة التخزين. فضّي مساحة أو كبّر الباقة من لوحة المالك."
                          + (" رفع الملفات واقف لحد ما تفضّي مساحة؛ البيع وشغل اليوم مكمّلين." if full else ""),
                          f"Your business uses {u['percent']}% of its storage. Free some space or upgrade the plan "
                          "from the owner portal." + (" Uploads are stopped until then; selling and daily work go on."
                                                      if full else "")),
                )
        await db.commit()
    current_tenant_id.set(None)
    return len(tenants)


async def generated_everywhere(db: AsyncSession) -> int:
    """What the photos' widths take in every workspace together: disk no quota shows. Runs with no
    workspace bound (the nightly job), so the bypass is set for this transaction only."""
    from app.framework.files import WIDTH_KINDS

    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    total = await db.scalar(text("SELECT COALESCE(sum(size), 0) FROM workspace_files WHERE kind = ANY(:widths)"),
                            {"widths": list(WIDTH_KINDS)})
    await db.commit()
    return int(total or 0)
