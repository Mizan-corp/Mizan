"""Which branches a user reads and changes: the one rule, for every address.

- Reading: a manager, `supervise` and `reports:finance` (accountants answer for the company's figures)
  see every branch. Anyone else sees only the ones they work in (`user_warehouses`). A page may name a
  permission of its own that opens it whole (`also`: `finance` on the finance pages).
- Changing: a manager and `supervise` reach every branch, anyone else only their own
  (`verify_warehouse_access`).

A list is limited with `readable()`. One record goes through `must_read` or `must_change`: in a branch the
user doesn't read it answers like a record that doesn't exist, so its number tells nothing. Branches
themselves are no secret (every form lists them), so naming one that isn't theirs is a 403.
"""
import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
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


async def must_read(db: AsyncSession, user, *branches, missing: str, also: tuple[str, ...] = ()) -> None:
    """A record of these branches, for a user who reads one of them. `missing` is what the address says
    of a record that doesn't exist."""
    if not (await readable(db, user, also=also)).cover(*branches):
        raise NotFoundError(missing)


async def must_change(db: AsyncSession, user, branch: uuid.UUID | None, *, missing: str) -> None:
    """A record the user is about to change: one they don't read doesn't exist for them; one they read
    in a branch that isn't theirs (an accountant) is a 403."""
    from app.dependencies import verify_warehouse_access

    await must_read(db, user, branch, missing=missing)
    await verify_warehouse_access(db, user, branch)
