"""Central audit logging service."""
import json
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import current_tenant_id


async def log(
    db: AsyncSession,
    entity_type: str,
    action: str,
    user_id: uuid.UUID | None = None,
    user_name: str | None = None,
    entity_id: uuid.UUID | None = None,
    changes: dict | None = None,
    note: str | None = None,
):
    await log_many(db, entity_type, [(action, entity_id, changes, note)], user_id, user_name)


async def log_many(
    db: AsyncSession,
    entity_type: str,
    entries: list[tuple[str, uuid.UUID | None, dict | None, str | None]],
    user_id: uuid.UUID | None = None,
    user_name: str | None = None,
):
    """Entries of one action over many records, each (action, entity id, changes, note), written together."""
    if not entries:
        return
    # Write only columns the canonical model and migration suite guarantee
    # (action_type/details/reason); fresh databases carry no other shape.
    # Supply id explicitly: raw SQL bypasses the ORM default and the migration
    # suite sets no server default on audit_log.id, so omitting it violates
    # NOT NULL on model-provisioned databases (SQLSTATE 23502).
    tid = current_tenant_id.get()
    rows = [{
        "id": str(uuid.uuid4()),
        **({"tid": tid} if tid is not None else {}),
        "etype": entity_type,
        "eid": entity_id,
        "atype": action,
        "uid": user_id,
        "uname": user_name,
        "det": json.dumps(changes) if changes else None,
        "why": note,
    } for action, entity_id, changes, note in entries]
    if tid is not None:
        await db.execute(text("""
            INSERT INTO audit_log (id, tenant_id, entity_type, entity_id, action_type, user_id, user_name, details, reason)
            VALUES (:id, :tid, :etype, :eid, :atype, :uid, :uname, :det, :why)
        """), rows if len(rows) > 1 else rows[0])
    else:
        await db.execute(text("""
            INSERT INTO audit_log (id, entity_type, entity_id, action_type, user_id, user_name, details, reason)
            VALUES (:id, :etype, :eid, :atype, :uid, :uname, :det, :why)
        """), rows if len(rows) > 1 else rows[0])
