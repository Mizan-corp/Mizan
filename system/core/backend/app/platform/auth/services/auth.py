from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.auth.security import create_access_token, hash_password, verify_password
from app.platform.auth.models.user import User

# The same words whichever of the two is wrong.
WRONG = "اسم المستخدم أو كلمة المرور غير صحيحة"
STOPPED = "دخولك متوقّف. كلّم صاحب المحل."
OWNER_STOPPED = "هذا الحساب موقوف. تواصل مع دعم ميزان."  # as authenticate_owner says it: no one above him in the shop


def _checked(user: User | None, password: str) -> User:
    """`user`, once his password matches. That his access was stopped is said only then, so it tells guessers nothing."""
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=WRONG)
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=OWNER_STOPPED if user.owner_account_id else STOPPED)
    return user


async def authenticate(db: AsyncSession, username: str, password: str, tenant_slug: str | None = None) -> User:
    from sqlalchemy import text
    from app.platform.tenancy.addresses import moved_workspace
    from app.platform.tenancy.models import Tenant

    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))

    if tenant_slug:
        tenant_res = await db.execute(select(Tenant).where(Tenant.slug == tenant_slug))
        # At an address the workspace had before: a till there may still have sales to send.
        tenant = tenant_res.scalar_one_or_none() or await moved_workspace(db, tenant_slug)
        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="اسم المنشأة أو بيانات الاعتماد غير صحيحة",
            )
        stmt = select(User).where(User.username == username, User.tenant_id == tenant.id)
        return _checked((await db.execute(stmt)).scalar_one_or_none(), password)

    # No tenant_slug provided:
    everyone = (await db.execute(select(User).where(User.username == username))).scalars().all()
    # Those who may sign in; one who was stopped is only looked at when nobody else has the name.
    users = [u for u in everyone if u.is_active] or everyone
    if not users or (len(users) > 1 and not users[0].is_active):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=WRONG)

    # If multiple accounts have this username across different tenants:
    if len(users) > 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="اسم المستخدم مسجل في عدة منشآت. يرجى تحديد معرف المنشأة (tenant_slug) للمتابعة",
        )

    # Exactly one user found
    return _checked(users[0], password)


def issue_token(user: User, key: str | None = None) -> dict:
    """A session for `user`: an ERP session, or the admin API's with `key=keys.ADMIN_SESSION`."""
    token = create_access_token({
        "sub": str(user.id),
        "role": user.role,
        "username": user.username,
        "tid": str(user.tenant_id) if user.tenant_id else None,
    }, key=key)
    return {"access_token": token, "token_type": "bearer", "user_id": str(user.id),
            "username": user.username, "role": user.role, "full_name": user.full_name or user.username,
            "tenant_id": str(user.tenant_id) if user.tenant_id else None}


async def create_user(db: AsyncSession, data, by: User) -> User:
    from fastapi import HTTPException
    from sqlalchemy.exc import IntegrityError

    from app.platform.auth.services.branches import assign_only_branch, set_branches
    from app.platform.permissions import rights
    from app.platform.permissions.roles import ROLE_DEFAULT_PERMISSIONS, standard_permissions
    from app.platform.tenancy.context import current_tenant_id, primary_tenant_id
    if len(data.password) < 8:
        raise HTTPException(status_code=400, detail="كلمة المرور يجب أن تكون 8 أحرف على الأقل")
    rights.may_give(by, standard_permissions(data.role), role_name=data.role)
    tid = current_tenant_id.get() or await primary_tenant_id(db)
    user = User(
        username=data.username,
        full_name=data.full_name,
        role=data.role,
        password_hash=hash_password(data.password),
        permissions=ROLE_DEFAULT_PERMISSIONS.get(data.role, []),
        tenant_id=tid,
    )
    db.add(user)
    try:
        await db.flush()
        if data.warehouse_ids is None:
            await assign_only_branch(db, user.id)
        else:
            await set_branches(db, user.id, data.warehouse_ids)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        import traceback
        traceback.print_exc()
        err_msg = str(exc).lower()
        if "uq_users_tenant_username" in err_msg or "users_username_key" in err_msg or ("unique constraint" in err_msg and "username" in err_msg):
            raise HTTPException(400, f"اسم المستخدم '{data.username}' مستخدم بالفعل") from None
        raise
    await db.refresh(user)
    # Access comes from roles (ADR-006 phase 3): the standard role for their role name.
    await rights.give_access(db, by, user, data.role)
    await db.commit()
    await db.refresh(user)
    return user


async def change_password(db: AsyncSession, user: User, current_password: str, new_password: str):
    if not verify_password(current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password incorrect")
    if len(new_password) < 8:
        raise HTTPException(status_code=400, detail="كلمة المرور يجب أن تكون 8 أحرف على الأقل")
    user.password_hash = hash_password(new_password)
    await db.commit()
