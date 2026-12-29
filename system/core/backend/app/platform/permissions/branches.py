"""Which branches a user reads and changes: the one rule, for every address.

- Reading: a manager, `supervise` and `reports:finance` (accountants answer for the company's figures)
  see every branch. Anyone else sees only the ones they work in (`user_warehouses`). A page may name a
  permission of its own that opens it whole (`also`: `finance` on the finance pages).
- Changing: a manager and `supervise` reach every branch, anyone else only their own. That holds for
  `finance` too: a head-office accountant is put on the branches they work for (Users page).

A list is limited with `readable()`. One record goes through `must_read` or `must_change`: in a branch the
user doesn't read it answers like a record that doesn't exist, so its number tells nothing. One they read
and may not change is a 403 that says so (`must_work_in`), and so is naming a branch that isn't theirs:
branches themselves are no secret, every form lists them.
"""
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.platform.permissions.access import can
from app.platform.tenancy.context import bound_tenant_id

COMPANY_FIGURES = "reports:finance"


def changes_every_branch(user) -> bool:
    return bool(getattr(user, "is_manager", False) or can(user, "supervise"))


def reads_every_branch(user, *also: str) -> bool:
    return changes_every_branch(user) or can(user, COMPANY_FIGURES, *also)


@dataclass(frozen=True)
class Branches:
    """The branches a read covers. `warehouses` None: every one of them."""
    warehouses: tuple[uuid.UUID, ...] | None
    # The shop has this one branch: what names no branch is theirs too.
    alone: bool = False

    @property
    def everything(self) -> bool:
        return self.warehouses is None

    def sql(self, column: str, params: dict) -> str:
        """An `AND` filter on `column` (empty for every branch). Rows whose branch is NULL (an expense
        of the company) are left out."""
        if self.warehouses is None:
            return ""
        params["scope_wh"] = list(self.warehouses)
        return f" AND {column} = ANY(:scope_wh)"

    def sql_any(self, array: str, params: dict) -> str:
        """The same for a record of several branches (a transfer's two ends): `array` is a text[] of
        their ids, and one of them is enough."""
        if self.warehouses is None:
            return ""
        params["scope_ids"] = [str(w) for w in self.warehouses]
        unnamed = f" OR cardinality({array}) = 0" if self.alone else ""
        return f" AND ({array} && CAST(:scope_ids AS text[]){unnamed})"

    def limit(self, query, column):
        """The same for a SQLAlchemy query."""
        return query if self.warehouses is None else query.where(column.in_(self.warehouses))

    def cover(self, *branches) -> bool:
        """One of a record's branches is read. A record that names none is the company's."""
        if self.warehouses is None:
            return True
        named = {str(b) for b in branches if b}
        return bool(named & {str(w) for w in self.warehouses}) if named else self.alone

    def out(self) -> list[str] | None:
        return None if self.warehouses is None else [str(w) for w in self.warehouses]


async def readable(db: AsyncSession, user, warehouse_id: uuid.UUID | None = None, *, also: tuple[str, ...] = ()) -> Branches:
    """The branches a list covers: the one asked for (a 403 when the user doesn't read it), else every
    one they read."""
    if reads_every_branch(user, *also):
        return Branches(None if warehouse_id is None else (warehouse_id,))
    if warehouse_id is not None:
        from app.dependencies import verify_warehouse_access

        await verify_warehouse_access(db, user, warehouse_id)
        return Branches((warehouse_id,))
    rows = (await db.execute(text("""
        SELECT uw.warehouse_id, (SELECT count(*) FROM warehouses a WHERE a.tenant_id = :t) = 1 AS alone
        FROM user_warehouses uw JOIN warehouses w ON w.id = uw.warehouse_id
        WHERE uw.user_id = :u ORDER BY w.name"""), {"u": user.id, "t": bound_tenant_id()})).all()
    return Branches(tuple(r.warehouse_id for r in rows), bool(rows) and rows[0].alone)


async def several(db: AsyncSession) -> bool:
    """The workspace works in more than one place."""
    return (await db.scalar(text("SELECT count(*) FROM warehouses WHERE tenant_id = :t AND is_active"), {"t": bound_tenant_id()}) or 0) > 1


async def must_read(db: AsyncSession, user, *branches, missing: str, what: str = "", also: tuple[str, ...] = ()) -> None:
    """A record of these branches, for a user who reads one of them. `missing` is what the address says
    of a record that doesn't exist (`what` is must_change's: a helper may be given either)."""
    if not (await readable(db, user, also=also)).cover(*branches):
        raise NotFoundError(missing)


async def must_change(db: AsyncSession, user, branch: uuid.UUID | None, *, missing: str, what: str) -> None:
    """A record the user is about to change: one they don't read doesn't exist for them; one they read in a
    branch they don't work in (an accountant) is refused by name, `what` («أمر الشراء ده»)."""
    await must_read(db, user, branch, missing=missing)
    await must_work_in(db, user, branch, what=what)


async def must_work_in(db: AsyncSession, user, *branches, what: str = "") -> None:
    """The user works in every one of `branches` (None: the company's, open to who holds the page's
    permission). The refusal says which branch and what to do: with `what` it is about a record they see,
    without it about the branch they named."""
    if changes_every_branch(user):
        return
    named = {b for b in branches if b}
    if not named:
        return
    away = named - set((await db.execute(text("SELECT warehouse_id FROM user_warehouses WHERE user_id = :u"), {"u": user.id})).scalars())
    if away:
        names = (await db.execute(text("SELECT name FROM warehouses WHERE tenant_id = :t AND id = ANY(:ids) ORDER BY name"),
                                  {"t": bound_tenant_id(), "ids": list(away)})).scalars().all()
        place = " و".join(called(n) for n in names) or "الفرع ده"
        said = f"{what} على {place}، وانت مش مضاف {'عليهم' if len(names) > 1 else 'عليه'}" if what else f"انت مش مضاف على {place}"
        raise ForbiddenError(f"{said}. اطلب من المدير يضيفك.")


def called(name: str) -> str:
    """«فرع المعادي», but «المخزن الرئيسي» and an English name as they are (BranchNote.tsx says it the same way)."""
    return name if re.match(r"(ال)?(فرع|مخزن|معرض|محل)(\s|$)", name) or not re.search("[\u0600-\u06ff]", name) else f"فرع {name}"
