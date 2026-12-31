"""What the drawer holds when a shift opens on it: what an earlier shift left there.

A branch may have a drawer for each cashier, and nothing records which one a shift was on. So its closings and
openings are followed in order: whoever opened took the amount they opened with, else what they had left themselves
if it was still there, else what was left last. What nobody took yet is what the next one may find.
"""
import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.pos.models import Shift
from app.activities.general.modules.pos.schemas import LeftInDrawer
from app.platform.auth.models.user import User

FOLLOWED = 60  # the branch's last shifts: what an older one left was taken long ago


def _found(left: list[Shift], cashier_id: uuid.UUID, opened_with: Decimal | None = None) -> Shift | None:
    """Which of `left` the cashier's drawer holds."""
    return max(left, default=None, key=lambda s: (
        opened_with is not None and s.next_day_drawer == opened_with, s.cashier_id == cashier_id, s.closed_at))


def followed(shifts: list[Shift]) -> tuple[list[Shift], list[tuple[Shift, Shift]]]:
    """Of a branch's shifts: the closed ones whose cash no later one opened on, and the others, each with the one that did."""
    moves = [(s.started_at, 1, s) for s in shifts] + [(s.closed_at, 0, s) for s in shifts if s.closed_at]
    left: list[Shift] = []
    found: list[tuple[Shift, Shift]] = []
    for _at, opens, shift in sorted(moves, key=lambda m: m[:2]):  # a hand-over closes one as it opens the next
        if not opens:
            left.append(shift)
        elif taken := _found(left, shift.cashier_id, shift.initial_amount):
            left.remove(taken)
            found.append((taken, shift))
    return left, found


def next_finds(shifts: list[Shift], cashier_id: uuid.UUID) -> Shift | None:
    """The shift whose cash `cashier_id` finds if they open one now. `shifts`: the branch's."""
    return _found(followed(shifts)[0], cashier_id)


async def left_in_drawer(db: AsyncSession, warehouse_id: uuid.UUID, cashier_id: uuid.UUID) -> LeftInDrawer:
    """The amount, who left it and when; nothing after a shift nobody counted."""
    shifts = list((await db.execute(select(Shift).where(Shift.warehouse_id == warehouse_id)
                                    .order_by(Shift.started_at.desc()).limit(FOLLOWED))).scalars())
    found = next_finds(shifts, cashier_id)
    if found is None or found.next_day_drawer is None:
        return LeftInDrawer()
    name = await db.scalar(select(User.full_name).where(User.id == found.cashier_id))
    return LeftInDrawer(amount=found.next_day_drawer, cashier_name=name, closed_at=found.closed_at)
