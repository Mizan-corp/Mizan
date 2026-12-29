"""A workspace's secrets for other services (its tax authority connection first), encrypted at rest.

- **A key of its own.** They are sealed (Fernet) under TENANT_SECRETS_KEY, not SECRET_KEY: changing the key
  that signs sessions must not cut every shop's connection. Several keys may be given, separated by
  commas: the first seals, all of them open, so a key is changed by putting the new one first. A key
  shorter than 32 characters is not used.
- **Where it isn't set:** on Mizan's cloud nothing can be saved (`available()` is false); on-site installs
  and development use a key derived from their own SECRET_KEY, under its own label.
- **For one workspace and one name.** Both are sealed with the value, so a row copied to another workspace
  doesn't open there.
- `read` is for the server's own calls to the service. No route gives a value back; `about` says what a
  screen may: when it was saved, when it ends, and a hint such as an id's last characters.
"""
from __future__ import annotations

import base64
import json
import uuid
from datetime import date, datetime

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import Date, DateTime, ForeignKey, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core import keys
from app.core.config import settings
from app.db.base import Base
from app.platform.tenancy.context import TenantScoped


class TenantSecret(TenantScoped, Base):
    __tablename__ = "tenant_secrets"

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    sealed: Mapped[str] = mapped_column(Text, nullable=False)
    hint: Mapped[str | None] = mapped_column(String(16), nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


MIN_KEY = 32


class NoKey(RuntimeError):
    """This server has no TENANT_SECRETS_KEY, so it can't keep a workspace's secret."""


def _fernets() -> list[Fernet]:
    given = [k.strip() for k in settings.TENANT_SECRETS_KEY.split(",") if len(k.strip()) >= MIN_KEY]
    raw = [HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=keys.TENANT_SECRETS.encode()).derive(k.encode()) for k in given]
    if not (settings.is_production and settings.MIZAN_MODE == "cloud"):
        raw.append(keys.derive(keys.TENANT_SECRETS))
    return [Fernet(base64.urlsafe_b64encode(k)) for k in raw]


def available() -> bool:
    return bool(_fernets())


def seal(tenant_id: uuid.UUID, name: str, value: str) -> str:
    if not available():
        raise NoKey
    return MultiFernet(_fernets()).encrypt(json.dumps([str(tenant_id), name, value]).encode()).decode()


def unseal(tenant_id: uuid.UUID, name: str, sealed: str) -> str | None:
    """None when it was sealed under a key this server no longer has, or for another workspace or name."""
    if not available():
        return None
    try:
        whose, what, value = json.loads(MultiFernet(_fernets()).decrypt(sealed.encode()))
    except (InvalidToken, ValueError):
        return None
    return value if (whose, what) == (str(tenant_id), name) else None


async def save(db: AsyncSession, tenant_id: uuid.UUID, name: str, value: str, *, hint: str | None = None,
               expires_on: date | None = None) -> None:
    """Write or replace one secret. The caller commits. Raises NoKey."""
    await db.execute(text("""
        INSERT INTO tenant_secrets (tenant_id, name, sealed, hint, expires_on) VALUES (:t, :n, :s, :h, :e)
        ON CONFLICT (tenant_id, name) DO UPDATE
           SET sealed = EXCLUDED.sealed, hint = EXCLUDED.hint, expires_on = EXCLUDED.expires_on, saved_at = now()
    """), {"t": tenant_id, "n": name, "s": seal(tenant_id, name, value), "h": hint, "e": expires_on})


async def _row(db: AsyncSession, tenant_id: uuid.UUID, name: str):
    return (await db.execute(text("SELECT sealed, hint, expires_on, saved_at FROM tenant_secrets WHERE tenant_id = :t AND name = :n"),
                             {"t": tenant_id, "n": name})).first()


async def read(db: AsyncSession, tenant_id: uuid.UUID, name: str) -> str | None:
    row = await _row(db, tenant_id, name)
    return unseal(tenant_id, name, row.sealed) if row else None


async def about(db: AsyncSession, tenant_id: uuid.UUID, name: str) -> dict | None:
    """What a screen may show of it: {"readable", "hint", "expires_on", "saved_at"}; None when there is none."""
    row = await _row(db, tenant_id, name)
    return row and {"readable": unseal(tenant_id, name, row.sealed) is not None, "hint": row.hint,
                    "expires_on": row.expires_on, "saved_at": row.saved_at}


async def remove(db: AsyncSession, tenant_id: uuid.UUID, name: str) -> bool:
    return bool((await db.execute(text("DELETE FROM tenant_secrets WHERE tenant_id = :t AND name = :n"),
                                  {"t": tenant_id, "n": name})).rowcount)
