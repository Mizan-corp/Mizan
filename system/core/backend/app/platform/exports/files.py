"""The files a workspace's data comes in, each declared by the module that owns the records, in its `exports.py`:

    FILES = (File("customers", "العملاء", "Customers", icon="Users", order=10, sql=…, by="c.name, c.id"),)
"""
from __future__ import annotations

import asyncio
import importlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.sheets import Book, field_columns
from app.platform.tenancy.context import bound_tenant_id

AT_A_TIME = 2000


@dataclass(frozen=True)
class File:
    id: str  # its address
    name: str
    name_en: str
    icon: str
    order: int
    sql: str  # the workspace's rows (`:tid`), without an order
    by: str  # their order
    record: str | None = None  # the record whose custom fields are in the column `extra`
    words: Callable[[AsyncSession], Awaitable[dict[str, dict[str, str]]]] | None = None  # {column: {code: what to write}}


@lru_cache(maxsize=1)
def by_module() -> tuple[tuple[str, File], ...]:
    from app.framework.loader import code_in, module_dirs

    found = [(module, file) for module, folder in module_dirs().items() if (dotted := code_in(folder, "exports"))
             for file in importlib.import_module(dotted).FILES]
    return tuple(sorted(found, key=lambda f: f[1].order))


async def listed(db: AsyncSession, active: list[str]) -> list[tuple[File, int]]:
    """The files there are, each with its number of rows: those of the modules that are on, and what was kept from the others."""
    counted = [(module, file, await db.scalar(text(f"SELECT count(*) FROM ({file.sql}) f"), {"tid": bound_tenant_id()}))  # noqa: S608
               for module, file in by_module()]
    return [(file, rows) for module, file, rows in counted if rows or module in active]


async def write(db: AsyncSession, file: File, to: Path) -> None:
    """All of a file's rows, read and written a part at a time."""
    words = await file.words(db) if file.words else {}
    result = await db.stream(text(f"{file.sql} ORDER BY {file.by}"), {"tid": bound_tenant_id()})
    keys, put = list(result.keys()), dict
    if file.record:
        keys, put = await field_columns(db, file.record, keys)
    book = Book(file.name, keys)
    async for part in result.mappings().partitions(AT_A_TIME):
        rows = [put(dict(r)) for r in part]
        for column, said in words.items():
            for row in rows:
                row[column] = said.get(row[column], row[column])
        await asyncio.to_thread(book.add, rows)
    await asyncio.to_thread(book.save, to)
