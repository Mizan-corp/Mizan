"""How far a long import, or undoing one, has got. The importer counts as it goes; whoever carries it out shows it
(jobs.py). In a request nobody asks, and counting does nothing."""
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class Progress:
    done: int = 0
    total: int = 0


shown: ContextVar[Progress | None] = ContextVar("import_progress", default=None)


def expect(total: int) -> None:
    if (now := shown.get()) is not None:
        now.done, now.total = 0, total


def step(by: int = 1) -> None:
    if (now := shown.get()) is not None:
        now.done += by
