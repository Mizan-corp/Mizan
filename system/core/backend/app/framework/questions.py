"""One module asks the workspace's others something it can't know itself, without knowing who answers.

    shifts = await ask(db, "shifts.short", users=cashiers)     # a list, or None

A module answers in its `answers.py`: `ANSWERS = {"shifts.short": short_shifts}`, each `async def fn(db, **what)`. One
module at most answers a question (`problems()`).

None means nobody here knows: no module that answers it is on, or the answer's own None. Never read it as no. One marked
`@always` (events.py) is given while its module is off too: it is of what the module recorded, for something correcting it. An answer
checks no permission: the asker decides who may see it, and it gives no more than was asked (a yes, never the amount).
Events (`framework/events.py`) go the other way: something happened, whoever cares.
"""
from __future__ import annotations

import importlib
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession


@lru_cache(maxsize=1)
def _answers() -> dict[str, list[tuple[str, Callable]]]:
    """Question → [(module id, what answers it)], from every module's answers.py."""
    from app.framework.loader import code_in, module_dirs

    out: dict[str, list[tuple[str, Callable]]] = {}
    for module_id, path in sorted(module_dirs().items()):
        if dotted := code_in(path, "answers"):
            for question, fn in importlib.import_module(dotted).ANSWERS.items():
                out.setdefault(question, []).append((module_id, fn))
    return out


async def ask(db: AsyncSession, question: str, **what: Any) -> Any:
    from app.framework.activation import get_active_modules

    found = _answers().get(question)
    if not found:
        raise LookupError(f"no module's answers.py answers {question!r}")
    module_id, fn = found[0]
    return await fn(db, **what) if getattr(fn, "always", False) or module_id in await get_active_modules(db) else None


def problems() -> list[str]:
    return [f"{question}: {' and '.join(mid for mid, _ in found)} answer it" for question, found in sorted(_answers().items()) if len(found) > 1]
