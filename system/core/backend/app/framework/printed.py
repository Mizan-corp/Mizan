"""Printed: what a module adds to the papers of a sale that came from one of its records, without sales knowing the module.

A sale made for a record keeps its module and its id (sales/services/record.py, Source). A module with something to say on
that sale's papers, such as a repair's warranty, ships a `printed.py` with

    async def lines(db, record_id, lang) -> list[str]

found here the way framework/tracking.py finds trackers. They are plain sentences in `lang`, printed as written, on the
invoice and the receipt alike. A module that isn't active any more still answers: the paper is of a sale made while it was.
"""
from __future__ import annotations

import importlib
import uuid
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession


@lru_cache(maxsize=1)
def _sources() -> dict[str, str]:
    """{module id: its printed.py}, for every module that has one."""
    from app.framework.loader import code_in, module_dirs

    return {m: dotted for m, path in sorted(module_dirs().items()) if (dotted := code_in(path, "printed"))}


async def lines(db: AsyncSession, module_id: str | None, record_id: uuid.UUID | None, lang: str) -> list[str]:
    dotted = _sources().get(module_id or "")
    return await importlib.import_module(dotted).lines(db, record_id, lang) if dotted and record_id else []
