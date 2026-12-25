"""Private tenant-scoped offerings. No product, booking or payable quote identity."""
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import Boolean, CheckConstraint, DateTime, Numeric, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base
from app.platform.tenancy.context import TenantScoped

class HelpdeskOffering(TenantScoped, Base):
    # Mirrors the tracked migration contract (migrations/001_offerings.sql) exactly:
    # create_all boot output must verify-and-adopt against it.
    __tablename__ = "helpdesk_offerings"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    # English name for a bilingual site; empty means the page falls back to `name`.
    name_en: Mapped[str | None] = mapped_column(String(256), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    description_en: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    starting_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    __table_args__ = (CheckConstraint("starting_amount >= 0", name="helpdesk_amount_nonnegative"),
                      CheckConstraint("currency IN ('EGP','USD','EUR','GBP','SAR','AED','QAR')", name="helpdesk_offerings_currency_check"))

# Append-only worksheet snapshots. Source tables and native lifecycle stay intact.
from sqlalchemy import Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB

class HelpdeskExecutionRevision(TenantScoped, Base):
    __tablename__ = 'helpdesk_execution_revisions'
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),primary_key=True)
    source_module: Mapped[str] = mapped_column(String(32),nullable=False)
    source_id: Mapped[str] = mapped_column(String(36),nullable=False)
    revision: Mapped[int] = mapped_column(Integer,nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64),nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB,nullable=False)
    resource_labels: Mapped[dict] = mapped_column(JSONB,nullable=False,default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),server_default=func.now())
    __table_args__ = (UniqueConstraint('tenant_id','source_module','source_id','revision',name='uq_helpdesk_execution_source_revision'),
                     CheckConstraint('revision > 0',name='helpdesk_execution_positive_revision'),
                     CheckConstraint("source_module IN ('field_service','real_estate')",name='helpdesk_execution_revisions_source_module_check'))


class HelpdeskEnquiry(TenantScoped, Base):
    """A visitor's request for a published service: work intake, never an order.

    The offering's starting amount stays on the site as a presentation floor and
    is deliberately absent here. offering_id carries no foreign key: archiving an
    offering must never change or remove the enquiries it received, and
    service_name is the snapshot of what the visitor actually picked.
    """
    __tablename__ = "helpdesk_enquiries"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()"))
    reference: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(40), nullable=False)
    # The site-wide phone rule (app/platform/site/phone_match.py): digits, last ten.
    phone_tail: Mapped[str] = mapped_column(String(10), nullable=False)
    offering_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    service_name: Mapped[str] = mapped_column(String(256), nullable=False, default="", server_default=text("''"))
    note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="new", server_default=text("'new'"))
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="website", server_default=text("'website'"))
    page_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    block_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    work_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    work_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    work_reference: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Values of the fields variants and the workspace add (app/framework/fields.py).
    extra: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (CheckConstraint("status IN ('new','contacted','closed')", name="helpdesk_enquiry_status_check"),
                      CheckConstraint("(work_source IS NULL) = (work_id IS NULL) AND (work_id IS NULL) = (work_reference IS NULL)",
                                      name="helpdesk_enquiry_work_link_check"),
                      CheckConstraint("char_length(phone_tail) = 10", name="helpdesk_enquiry_phone_tail_check"))
