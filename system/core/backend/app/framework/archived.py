"""Which branches an archived document belongs to.

The archive keeps a document's type and the record it was made from, not its branch. The module that
files a type says where its branch is written, in its archived.py:

    BRANCHES = {"sale_invoice": "SELECT s.warehouse_id FROM sales s WHERE s.tenant_id = {doc}.tenant_id AND s.id = {doc}.ref_id"}

({doc} is the document's row), found here the way framework/tracking.py finds trackers, so no platform
code names a module's table. A document may have two (a transfer's ends). One of a type nobody declares,
or whose record is gone, has none: only who reads every branch sees it (platform/permissions/branches.py).
"""
import importlib
import uuid
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import bound_tenant_id


@lru_cache(maxsize=1)
def sources() -> dict[str, str]:
    """Document type -> the query of its branches, from every module, switched on or not."""
    from app.framework.loader import code_in, module_dirs

    out: dict[str, str] = {}
    for module_id, path in sorted(module_dirs().items()):
        if dotted := code_in(path, "archived"):
            for doc_type, query in importlib.import_module(dotted).BRANCHES.items():
                if doc_type in out:
                    raise ValueError(f"{module_id}: another module already says where a {doc_type} belongs")
                out[doc_type] = query
    return out


def branches_sql(doc: str = "ad") -> str:
    """The branches of the archived_documents row called `doc`, as a text[] of ids."""
    whens = " ".join(f"WHEN '{doc_type}' THEN ARRAY(SELECT b.id::text FROM ({query.format(doc=doc)}) b(id) WHERE b.id IS NOT NULL)"
                     for doc_type, query in sorted(sources().items()))
    return f"(CASE {doc}.doc_type::text {whens} ELSE ARRAY[]::text[] END)"


async def branches_of(db: AsyncSession, doc_id: uuid.UUID) -> list[str]:
    found = await db.scalar(text(f"SELECT {branches_sql()} FROM archived_documents ad WHERE ad.tenant_id = :t AND ad.id = :id"),  # noqa: S608
                            {"t": bound_tenant_id(), "id": doc_id})
    return list(found or ())
