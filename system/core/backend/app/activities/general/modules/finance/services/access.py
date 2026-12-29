"""Who reads which money: the permissions and branches the finance routes check.

Balances, histories and money reports need `finance` (`reports` for the summaries). Their branches are
those the user reads (platform/permissions/branches.py), and `finance` opens these pages whole:
`branch_scope` gives the list to filter on (None: every branch).
"""
import uuid

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, require_perm
from app.platform.auth.models.user import User
from app.platform.permissions.branches import readable

MANAGER_ONLY = "هذه العملية تحتاج إلى مدير لديه صلاحية المالية"


def can(user, *perms: str) -> bool:
    from app.platform.permissions.access import can as _can

    return _can(user, *perms)


def sees_balances(user) -> bool:
    return can(user, "finance", "reports")


async def require_finance_manager(user: User = Depends(require_perm("finance"))) -> User:
    """`finance`, and the manager flag: taking money out of a safe by hand."""
    if not user.is_manager:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=MANAGER_ONLY)
    return user


async def require_finance_or_manager(user: User = Depends(get_current_user)) -> User:
    """`finance`, or a manager: writing off what a customer owes, removing or stopping a customer."""
    if can(user, "finance") or user.is_manager:
        return user
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="هذه العملية تحتاج إلى صلاحية المالية أو مدير")


async def branch_scope(db: AsyncSession, user, warehouse_id: uuid.UUID | None) -> list[uuid.UUID] | None:
    """The branches a read covers (None: every one): the one asked for, if the user may use it, else
    those they read (possibly none). `finance` opens these pages whole."""
    scope = await readable(db, user, warehouse_id, also=("finance",))
    return None if scope.everything else list(scope.warehouses)
