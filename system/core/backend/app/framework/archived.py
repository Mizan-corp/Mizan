"""Which branches an archived document belongs to.

The archive keeps a document's type and the record it was made from, not its branch. The module that
files a type says where its branch is written, in its archived.py:

    BRANCHES = {"sale_invoice": "SELECT s.warehouse_id FROM sales s WHERE s.tenant_id = {doc}.tenant_id AND s.id = {doc}.ref_id"}

({doc} is the document's row), found here the way framework/tracking.py finds trackers, so no platform
code names a module's table. A document may have two (a transfer's ends). One of a type nobody declares,
or whose record is gone, has none: only who reads every branch sees it (platform/permissions/branches.py).

A document may read as another kind than it is filed as. A return is filed as an invoice; its sale says it is a return:

    READS_AS = {"sale_return": ("sale_invoice", "SELECT 1 FROM sales s WHERE ... s.id = {doc}.ref_id AND s.return_of IS NOT NULL")}

Its row is never rewritten: a release from before the kind would fail on it. So whatever lists, filters, names or counts
documents by kind asks `kind_sql`, never the column. A document whose record is gone stays what it was filed as.
"""
import importlib
import uuid
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import bound_tenant_id


def _said(name: str) -> dict:
    """What every module, switched on or not, says of its documents under `name` in its archived.py."""
    from app.framework.loader import code_in, module_dirs

    out: dict = {}
    for module_id, path in sorted(module_dirs().items()):
        if dotted := code_in(path, "archived"):
            for kind, said in getattr(importlib.import_module(dotted), name, {}).items():
                if kind in out:
                    raise ValueError(f"{module_id}: another module already says {name} of a {kind}")
                out[kind] = said
    return out


@lru_cache(maxsize=1)
def sources() -> dict[str, str]:
    """Document type -> the query of its branches."""
    return _said("BRANCHES")


@lru_cache(maxsize=1)
def reads_as() -> dict[str, tuple[str, str]]:
    """Kind -> what it is filed as, and the query that finds a row when a document is one."""
    return _said("READS_AS")


def filed_as(kind: str) -> str:
    return reads_as()[kind][0] if kind in reads_as() else kind


def kind_sql(doc: str = "ad") -> str:
    """What the archived_documents row called `doc` is, as text."""
    whens = " ".join(f"WHEN {doc}.doc_type::text = '{filed}' AND EXISTS ({query.format(doc=doc)}) THEN '{kind}'"
                     for kind, (filed, query) in sorted(reads_as().items()))
    return f"(CASE {whens} ELSE {doc}.doc_type::text END)"


def branches_sql(doc: str = "ad") -> str:
    """The branches of the archived_documents row called `doc`, as a text[] of ids."""
    whens = " ".join(f"WHEN '{doc_type}' THEN ARRAY(SELECT b.id::text FROM ({query.format(doc=doc)}) b(id) WHERE b.id IS NOT NULL)"
                     for doc_type, query in sorted(sources().items()))
    return f"(CASE {doc}.doc_type::text {whens} ELSE ARRAY[]::text[] END)"


async def branches_of(db: AsyncSession, doc_id: uuid.UUID) -> list[str]:
    found = await db.scalar(text(f"SELECT {branches_sql()} FROM archived_documents ad WHERE ad.tenant_id = :t AND ad.id = :id"),  # noqa: S608
                            {"t": bound_tenant_id(), "id": doc_id})
    return list(found or ())


async def kind_of(db: AsyncSession, doc_id: uuid.UUID) -> str | None:
    return await db.scalar(text(f"SELECT {kind_sql()} FROM archived_documents ad WHERE ad.tenant_id = :t AND ad.id = :id"),  # noqa: S608
                           {"t": bound_tenant_id(), "id": doc_id})
