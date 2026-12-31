"""Who reads which money: the permissions and branches the finance routes check.

Balances, histories and money reports need `finance` (`reports` for the summaries). Their branches are
those the user reads (platform/permissions/branches.py): `branch_scope` gives the list to filter on
(None: every branch, and what is the company's).
"""
import uuid

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Refusal
from app.db.base import get_db
from app.dependencies import get_current_user, require_perm
from app.platform.auth.models.user import User
from app.platform.permissions.branches import readable, runs_company

MANAGER_ONLY = "هذه العملية تحتاج إلى مدير لديه صلاحية المالية"


def can(user, *perms: str) -> bool:
    from app.platform.permissions.access import can as _can

    return _can(user, *perms)


def sees_balances(user) -> bool:
    return can(user, "finance", "reports")


async def require_finance_manager(user: User = Depends(require_perm("finance"))) -> User:
    """`finance`, and the manager flag: taking money out of a safe by hand. Whose safe it is: accounts.must_run."""
    if not user.is_manager:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=MANAGER_ONLY)
    return user


async def require_finance_or_manager(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> User:
    """`finance`, or a manager: writing off what a customer owes, removing or stopping a customer. A customer is every branch's, so
    it is who reaches every branch."""
    if not (can(user, "finance") or user.is_manager):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="هذه العملية تحتاج إلى صلاحية المالية أو مدير")
    if not await runs_company(db, user):
        raise Refusal(403, "العميل ده بيتعامل مع كل الفروع، فالقرار ده للمدير العام.", "Customers belong to every branch, so this is the general manager's to decide.")
    return user


async def branch_scope(db: AsyncSession, user, warehouse_id: uuid.UUID | None) -> list[uuid.UUID] | None:
    """The branches a read covers (None: every one): the one asked for, if the user may use it, else
    those they read (possibly none). What names no branch is only in "every one", which a shop's one branch is too."""
    scope = await readable(db, user, warehouse_id)
    return None if scope.everything or scope.alone else list(scope.warehouses)
