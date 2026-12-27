"""Signing in to the admin panel (E1-12). The session is an httpOnly cookie on this API's host
(app/platform/auth/admin_session.py); the panel gets the user and the session's CSRF token."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ratelimit import RateLimiter
from app.db.base import get_db
from app.platform.auth import admin_session as session
from app.platform.auth.models.user import User
from app.platform.auth.services import auth as auth_service
from app.platform.auth.sessions import revoke

router = APIRouter(prefix="/auth", tags=["admin: session"])

login_limiter = RateLimiter(max_requests=10, window_seconds=60)


class SignIn(BaseModel):
    username: str = Field(max_length=150)
    password: str = Field(max_length=200)


def _answer(user: User, payload: dict) -> dict:
    return {"id": str(user.id), "username": user.username, "full_name": user.full_name, "role": user.role,
            "is_superadmin": bool(user.is_superadmin), "tenant_id": str(user.tenant_id) if user.tenant_id else None,
            "permissions": [], "is_manager": bool(user.is_manager), "default_warehouse_id": None,
            "csrf_token": session.csrf_token(payload)}


@router.post("/login")
async def login(data: SignIn, request: Request, db: AsyncSession = Depends(get_db), _=Depends(login_limiter)):
    if not session.from_panel(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sign in from the admin panel")
    user = await auth_service.authenticate(db, data.username, data.password)
    if not session.is_staff(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="This account can't use the admin panel. Ask a teammate to give you access.")
    token = session.issue(user)
    resp = JSONResponse(_answer(user, session.payload_of(token)))
    session.set_session_cookie(resp, token)
    return resp


@router.get("/me")
async def me(request: Request, user: User = Depends(session.require_admin)):
    return _answer(user, session.payload_of(request.cookies.get(session.COOKIE)))


@router.post("/logout", status_code=204)
async def logout(request: Request, db: AsyncSession = Depends(get_db)):
    """Ends this session on the server too (#77): its token is refused from now on."""
    payload = session.payload_of(request.cookies.get(session.COOKIE))
    if payload:
        await revoke(db, payload)
        await db.commit()
    resp = Response(status_code=204)
    session.clear_session_cookie(resp)
    return resp
