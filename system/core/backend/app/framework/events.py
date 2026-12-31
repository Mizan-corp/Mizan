"""Events: one module tells the workspace's other modules that something happened (ADR-014 D3).

Hooks (`framework/hooks.py`) let an activity's variant change how a module works. Events go the
other way: a module announces a business fact ("sale.confirmed", "expense.approved") without
knowing who cares, and every *active* module of the workspace that listens to it reacts, in the
same transaction. The accounting module posts its journal entries this way, so sales, POS and
finance never import it.

A module listens by having a `listeners.py` with
    LISTENERS = {"sale.confirmed": on_sale_confirmed, ...}
where each listener is `async def fn(db, **ctx)`. A listener may raise (an HTTPException or a
BusinessError) to refuse the change: the caller's transaction is then rolled back as a whole.
Modules that aren't active in the workspace don't run, unless the listener is marked `@always`: it keeps right what its
module already recorded (the cost of what was sold), which stays while the module is off. Neither does a listener that is
part of a feature that is off (`of_feature`, framework/features.py).

A change that is wrong without a listener's part (a completed order without its invoice) marks it `@needed`: while its
module or its feature is off, the event refuses the change and says what to turn on. The sender doesn't know which that is.

Long work that a module has something to do before and after is announced with `around`, not `notify`: its listeners are
async context managers.
"""
from __future__ import annotations

import importlib
import inspect
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from functools import lru_cache
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError


class ModuleOff(ConflictError):
    """What was asked needs a module that is off. `en` is for a screen in English (`detail_en`, app/factory.py)."""

    def __init__(self, module_id: str, why: str, why_en: str):
        from app.framework.shape import part_of

        name, name_en = part_of(module_id)
        super().__init__(f"وحدة «{name}» مقفولة، و{why}. شغّلها من «شكل الشغل» في الإعدادات، أو اطلب من صاحب المحل، وجرّب تاني.")
        self.en = (f"The “{name_en}” module is off, and {why_en}. Turn it on under Settings › How you work, "
                   "or ask the shop's owner, then try again.")


def needed(why: str, why_en: str) -> Callable:
    """Marks a listener its event can't go without. `why`: what it does, as the refusal says it after "and"."""
    def mark(fn: Callable) -> Callable:
        fn.needed = (why, why_en)
        return fn
    return mark


def always(fn: Callable) -> Callable:
    """Marks a listener that runs while its module is off too: it corrects what the module already recorded, adds nothing."""
    fn.always = True
    return fn


@lru_cache(maxsize=1)
def _listeners() -> dict[str, list[tuple[str, Callable]]]:
    """Event → [(module id, listener)], from every module's listeners.py."""
    from app.framework.loader import code_in, module_dirs

    out: dict[str, list[tuple[str, Callable]]] = {}
    for module_id, path in sorted(module_dirs().items()):
        if not (dotted := code_in(path, "listeners")):
            continue
        mod = importlib.import_module(dotted)
        for event, fn in (getattr(mod, "LISTENERS", None) or {}).items():
            out.setdefault(event, []).append((module_id, fn))
    return out


def listeners_of(event: str) -> list[str]:
    """The modules that listen to `event` (active or not)."""
    return [mid for mid, _ in _listeners().get(event, [])]


def parts() -> list[tuple[str, str, str]]:
    """(event, module id, feature) of every listener that is part of a feature of its module."""
    return [(event, mid, fn.feature) for event, found in sorted(_listeners().items()) for mid, fn in found if hasattr(fn, "feature")]


async def _running(event: str, db: AsyncSession) -> list[Callable]:
    """The listeners of `event` of the workspace's active modules, and the `always` ones. Refused if one that is `needed`
    is in a module that is off."""
    subscribed = _listeners().get(event)
    if not subscribed:
        return []
    from app.framework.activation import get_active_modules
    from app.framework.features import FeatureOff, of_workspace
    from app.platform.tenancy.context import current_tenant_id

    if current_tenant_id.get() is None:
        return []
    active = set(await get_active_modules(db))
    running = []
    for module_id, fn in subscribed:
        if module_id not in active and not hasattr(fn, "always"):
            if hasattr(fn, "needed"):
                raise ModuleOff(module_id, *fn.needed)
            continue
        if (feature := getattr(fn, "feature", None)) and not (await of_workspace(db)).anywhere(f"{module_id}.{feature}"):
            if hasattr(fn, "needed"):
                raise FeatureOff(f"{module_id}.{feature}")
            continue
        running.append(fn)
    return running


async def notify(event: str, db: AsyncSession, **ctx: Any) -> None:
    """Run the listeners of `event`, in the caller's transaction. Which ones is decided before any of them runs."""
    for fn in await _running(event, db):
        result = fn(db, **ctx)
        if inspect.isawaitable(result):
            await result


@asynccontextmanager
async def around(event: str, db: AsyncSession, **ctx: Any) -> AsyncIterator[list]:
    """Do the work inside: the listeners of `event` are entered before it and left after it, or told that it was refused.
    Gives what they gave."""
    async with AsyncExitStack() as stack:
        yield [await stack.enter_async_context(fn(db, **ctx)) for fn in await _running(event, db)]
