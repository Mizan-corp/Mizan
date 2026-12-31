from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.audit.service import log as audit_log
from app.platform.auth.security import create_access_token, hash_password, verify_password
from app.platform.auth.models.user import User
from app.platform.auth.services import logins

# The same words whichever of the two is wrong.
WRONG = "اسم المستخدم أو كلمة السر غير صحيحة"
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


async def note_sign_in(db: AsyncSession, user: User, via: str | None = None, by: str | None = None) -> None:
    """`via`: signed in from another panel (the owner's, or Mizan's own team as `by`). The caller commits."""
    if user.tenant_id:
        await audit_log(db, "user", "sign_in", None if by else user.id, by or user.full_name, user.id,
                        {"via": via} if via else None, tenant_id=user.tenant_id)


async def note_refused_sign_in(db: AsyncSession, username: str, tenant_slug: str | None) -> None:
    """A refused sign-in, in the shop's audit trail; commits. A quarter of an hour's tries at one user are one
    row that counts them, so guessing passwords can't fill the table. A name nobody has is recorded
    without it: people type their password there by mistake."""
    from sqlalchemy import text

    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    found = (await db.execute(text(
        "SELECT t.id AS tenant_id, u.id, u.full_name FROM tenants t LEFT JOIN users u ON u.tenant_id = t.id AND u.username = :name"
        " WHERE t.slug = :slug" if tenant_slug else
        "SELECT u.tenant_id, u.id, u.full_name FROM users u WHERE u.username = :name AND u.tenant_id IS NOT NULL LIMIT 2"
    ), {"name": username, **({"slug": tenant_slug} if tenant_slug else {})})).all()
    if len(found) != 1:
        return  # no shop to tell, or the name is in several
    who = found[0]
    counted = await db.execute(text("""
        UPDATE audit_log SET details = (details::jsonb || jsonb_build_object(
            'times', (details::jsonb ->> 'times')::int + 1, 'last_at', to_jsonb(now())))::text
        WHERE id = (SELECT id FROM audit_log WHERE tenant_id = :t AND entity_type = 'user' AND action_type = 'sign_in_failed'
                    AND entity_id IS NOT DISTINCT FROM :u AND created_at > now() - interval '15 minutes'
                    ORDER BY created_at DESC LIMIT 1)
    """), {"t": who.tenant_id, "u": who.id})
    if not counted.rowcount:
        await audit_log(db, "user", "sign_in_failed", None, who.full_name, who.id, {"times": 1}, tenant_id=who.tenant_id)
    await db.commit()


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
    from sqlalchemy.exc import IntegrityError

    from app.core.exceptions import Refusal
    from app.platform.auth.services.branches import assign_only_branch, set_branches
    from app.platform.permissions import rights
    from app.platform.auth.services.person import say_every_branch
    from app.platform.permissions.roles import ROLE_DEFAULT_PERMISSIONS, standard_permissions
    from app.platform.tenancy.context import current_tenant_id, primary_tenant_id
    logins.check_name(data.username)
    logins.check_password(data.password, data.username)
    rights.may_give(by, standard_permissions(data.role), role_name=data.role)
    if data.warehouse_ids is not None or not data.all_branches:
        await rights.may_place(db, by, data.warehouse_ids or [])
    tid = current_tenant_id.get() or await primary_tenant_id(db)
    user = User(
        username=data.username,
        full_name=data.full_name,
        role=data.role,
        password_hash=hash_password(data.password),
        permissions=ROLE_DEFAULT_PERMISSIONS.get(data.role, []),
        tenant_id=tid,
        all_branches=False,
    )
    db.add(user)
    try:
        await db.flush()
        if data.warehouse_ids is None:
            await assign_only_branch(db, user.id)
        else:
            await set_branches(db, user.id, data.warehouse_ids)
    except IntegrityError as exc:
        await db.rollback()
        import traceback
        traceback.print_exc()
        err_msg = str(exc).lower()
        if "uq_users_tenant_username" in err_msg or "users_username_key" in err_msg or ("unique constraint" in err_msg and "username" in err_msg):
            raise Refusal(400, f"اسم الدخول «{data.username}» مستخدم بالفعل", f"The sign-in name “{data.username}” is already used", field="username") from None
        raise
    await db.refresh(user)
    # Access comes from roles (ADR-006 phase 3): the standard role for their role name.
    await rights.give_access(db, by, user, data.role, manager=data.is_manager)
    await audit_log(db, "user", "create", by.id, by.full_name, user.id,
                    {"username": user.username, "role": user.role, **({"is_manager": True} if user.is_manager else {})},
                    f"إضافة {user.full_name}")
    if data.all_branches:
        await rights.set_every_branch(db, by, user, True)
        await say_every_branch(db, by, user)
    await db.commit()
    await db.refresh(user)
    return user


async def change_password(db: AsyncSession, user: User, current_password: str, new_password: str):
    if not verify_password(current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="كلمة السر الحالية غلط")
    logins.check_password(new_password, user.username)
    user.password_hash = hash_password(new_password)
    await audit_log(db, "user", "change_password", user.id, user.full_name, user.id)
    await db.commit()
