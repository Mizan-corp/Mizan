"""Which branches a user reads and changes: the one rule, for every address.

A role says what somebody may do, and their branches say where: the ones they work in (`user_warehouses`), or every
one of them for the owner and for who has «كل الفروع» (`users.all_branches`), those opened later too. The mark widens
what somebody manages (MANAGING): with it a cashier is still a cashier of their own branches.

What belongs to the whole company and to no branch (COMPANY: the salaries, closing the months, the settings) is only
for who reaches every branch. access.load_acting takes it out of what the others hold, so no address asks. A record
that names no branch (an expense of the company) is theirs alone too. In a shop of one place everything is that place's.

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
from app.platform.tenancy.context import bound_tenant_id

COMPANY_FIGURES = "reports:finance"
COMPANY = frozenset({"admin", "settings", "payroll", "payroll:approve", "payroll:pay", "accounting:close", "accounting:settings"})
MANAGING = ("supervise", "users", "finance", "attendance", COMPANY_FIGURES, *sorted(COMPANY))

# The same of a row of `users u`, for a query about people. It doesn't ask what they manage: the query names the right it is about.
EVERY_BRANCH_SQL = ("(u.all_branches OR u.owner_account_id IS NOT NULL"
                    " OR (SELECT count(*) FROM warehouses places WHERE places.tenant_id = u.tenant_id) < 2)")


def manages(permissions, is_manager: bool = False) -> bool:
    """There is something «كل الفروع» would widen."""
    return bool(is_manager or set(permissions) & set(MANAGING))


def every_branch(user) -> bool:
    """`one_place` is access.load_acting's: whoever manages the only branch manages all there is, marked or not."""
    if getattr(user, "owner_account_id", None) is not None:
        return True
    return bool((getattr(user, "all_branches", False) or getattr(user, "one_place", False)) and manages(getattr(user, "effective_permissions", ()), getattr(user, "is_manager", False)))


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


async def readable(db: AsyncSession, user, warehouse_id: uuid.UUID | None = None) -> Branches:
    """The branches a list covers: the one asked for (a 403 when the user doesn't read it), else every
    one they read."""
    if every_branch(user):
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


async def one_place(db: AsyncSession) -> bool:
    """The shop has never had a second branch or store: what is the company's is that place's, and nobody is asked where."""
    return (await db.scalar(text("SELECT count(*) FROM warehouses WHERE tenant_id = :t"), {"t": bound_tenant_id()}) or 0) < 2


async def runs_company(db: AsyncSession, user) -> bool:
    """Decides what is the whole company's, for a page whose right is a branch manager's too: an expense of no branch, a role."""
    return every_branch(user) or await one_place(db)


async def lacking(db: AsyncSession) -> frozenset[str]:
    """What this workspace doesn't have yet of what a screen or a section of the settings may need ("needs")."""
    return frozenset() if await several(db) else frozenset({"branches"})


async def must_read(db: AsyncSession, user, *branches, missing: str, what: str = "") -> None:
    """A record of these branches, for a user who reads one of them. `missing` is what the address says
    of a record that doesn't exist (`what` is must_change's: a helper may be given either)."""
    if not (await readable(db, user)).cover(*branches):
        raise NotFoundError(missing)


async def must_change(db: AsyncSession, user, branch: uuid.UUID | None, *, missing: str, what: str) -> None:
    """A record the user is about to change: one they don't read doesn't exist for them. `what` («أمر الشراء ده») is for
    a record of several branches, one of which isn't theirs."""
    await must_read(db, user, branch, missing=missing)
    await must_work_in(db, user, branch, what=what)


async def works_in(db: AsyncSession, user, branch: uuid.UUID | None) -> bool:
    """This person, who may not be the one asking (a manager approving at somebody's till), works in the branch."""
    return every_branch(user) or bool(branch and await db.scalar(
        text("SELECT 1 FROM user_warehouses WHERE user_id = :u AND warehouse_id = :w"), {"u": user.id, "w": branch}))


async def must_work_in(db: AsyncSession, user, *branches, what: str = "") -> None:
    """The user works in every one of `branches` (None: the company's, open to who holds the page's
    permission). The refusal says which branch and what to do: with `what` it is about a record they see,
    without it about the branch they named."""
    if every_branch(user):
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


def in_order(table: str = "w") -> str:
    """How every list of branches is sorted: WH2 before WH10, by the number in the code (its letters first)."""
    return (f"regexp_replace({table}.code, '[0-9].*$', ''), CAST(substring({table}.code FROM '[0-9]+') AS numeric) NULLS FIRST, "
            f"{table}.code, {table}.name")


def called(name: str) -> str:
    """«فرع المعادي», but «المخزن الرئيسي» and an English name as they are (BranchNote.tsx says it the same way)."""
    return name if re.match(r"(ال)?(فرع|مخزن|معرض|محل)(\s|$)", name) or not re.search("[\u0600-\u06ff]", name) else f"فرع {name}"
