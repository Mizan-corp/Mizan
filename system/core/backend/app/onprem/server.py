"""Server mode: one process and one address for the app and the API.

`/api/*` is the system API, `/uploads/*` a stored file (the API's own guarded route), everything else is
the built ERP (with the SPA fallback to index.html). Writes are refused while the licence is expired or
revoked (the workspace stays readable, and an open shift can be closed). In the background the install checks in
with Mizan Cloud when it's online, and runs the scheduled jobs (jobs.py).
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import re
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.routing import Match

from app.platform.licensing import keys as licensing
from app.core.config import settings
from app.dependencies import get_current_user
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.onprem import checkin, jobs, licence, state

READ_ONLY_DETAIL = {
    "expired": "انتهى ترخيص ميزان على هذا الجهاز. البيانات متاحة للعرض فقط. جدّد الاشتراك من لوحة المالك أو أدخل مفتاح ترخيص جديد.",
    "revoked": "تم إيقاف ترخيص ميزان لهذه النسخة. البيانات متاحة للعرض فقط. تواصل مع الدعم.",
    "missing": "لا يوجد ترخيص لهذه النسخة. أدخل مفتاح الترخيص من لوحة المالك.",
    "invalid": "مفتاح الترخيص غير صالح. أدخل المفتاح من لوحة المالك.",
}

# Signing in and fixing the licence must work while read-only.
ALWAYS_ALLOWED = ("/auth/login", "/auth/logout", "/auth/reauthenticate", "/auth/print-token", "/onprem/")

# What the app's pages may load: the cloud ERP's policy (deploy/server/nginx.conf, $mizan_csp_erp) without
# the cloud API's address. Why each part is there: deploy/server/README.md.
PAGE_POLICY = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "img-src 'self' data: blob: https:; connect-src 'self'; "
    "frame-src 'self' https://*.allmizan.live https://www.youtube.com https://www.youtube-nocookie.com https://player.vimeo.com https://www.google.com; "
    "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"
)


def page_policy(file: Path) -> str:
    """The policy a file goes out with. A page's own inline scripts may run, by hash: read from the page itself, so the two
    can't disagree after an update."""
    if file.suffix != ".html":
        return PAGE_POLICY
    scripts = re.findall(r"<script>(.*?)</script>", file.read_text(encoding="utf-8"), re.S)
    hashes = "".join(f" 'sha256-{base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()}'" for s in scripts)
    return PAGE_POLICY.replace("script-src 'self'", f"script-src 'self'{hashes}", 1)


router = APIRouter(prefix="/onprem", tags=["on-premise"])


@router.get("/status")
async def status():
    lic = licence.current()
    payload = lic.get("payload") or {}
    st = state.read_state()
    return {
        "mode": settings.MIZAN_MODE,
        "workspace": (payload.get("workspace") or {}).get("name"),
        # Its sign-in page is plain /login here: this says whose look, name and logo it wears.
        "slug": (payload.get("workspace") or {}).get("slug"),
        "licence": {"status": lic["status"], "valid_until": lic.get("valid_until"), "days_left": lic.get("days_left")},
        "installation_id": str(state.installation_id()),
        "last_check_in_at": st.get("last_check_in_at"),
        "app_version": checkin.APP_VERSION,
        # Updates (#89): a newer release Mizan offered, and how the last update went.
        "update_available": (st.get("update_available") or {}).get("version"),
        "last_update": st.get("last_update"),
        "other_device": bool(st.get("other_device")),
        "ca_certificate": _ca_path() is not None,
    }


def _ca_path() -> Path | None:
    import os

    tls_dir = os.environ.get("MIZAN_TLS_DIR")
    path = Path(tls_dir) / "mizan-ca.crt" if tls_dir else None
    return path if path and path.exists() else None


@router.get("/ca.crt")
async def ca_certificate():
    """LAN installs: the certificate tills install once to trust this server's HTTPS."""
    path = _ca_path()
    if path is None:
        raise HTTPException(status_code=404, detail="No certificate on this install")
    return FileResponse(path, media_type="application/x-x509-ca-cert", filename="mizan-ca.crt")


def _require_admin(user: User = Depends(get_current_user)) -> User:
    if not can(user, "admin"):
        raise HTTPException(status_code=403, detail="فقط مدير النظام يستطيع تغيير الترخيص")
    return user


class LicenceKey(BaseModel):
    key: str = Field(min_length=10, max_length=8000)


@router.post("/licence")
async def set_licence(body: LicenceKey, _: User = Depends(_require_admin)):
    try:
        payload = licence.accept_key(body.key)
    except licensing.LicenceError as e:
        raise HTTPException(status_code=400, detail=f"مفتاح الترخيص غير مقبول: {e}") from None
    await licence.apply_plan()
    return {"ok": True, "valid_until": payload["valid_until"], "status": licence.current()["status"]}


@router.post("/check-in")
async def check_in_now(_: User = Depends(_require_admin)):
    return await checkin.renew()


def _finishes(api: FastAPI, scope: dict) -> bool:
    """Whether the request's route is marked `allowed_after_end`. Read here because the gate runs before the routing."""
    for route in api.router.routes:
        match, found = route.matches(scope)
        if match is Match.FULL:
            return hasattr(found.get("endpoint"), "allowed_after_end")
    return False


def _licence_gate(api: FastAPI) -> None:
    @api.middleware("http")
    async def enforce_licence(request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            path = request.scope.get("path", "")
            root = request.scope.get("root_path", "")
            if root and path.startswith(root):
                path = path[len(root):]
            if not any(path.startswith(p) for p in ALWAYS_ALLOWED):
                lic = licence.current()
                if lic["status"] != "active" and not _finishes(api, request.scope):
                    return JSONResponse(status_code=403, content={"detail": READ_ONLY_DETAIL[lic["status"]], "code": "licence_read_only"})
        return await call_next(request)


def build_server_app(api: FastAPI) -> FastAPI:
    """Wrap the system API for an on-premise install."""
    api.include_router(router)
    _licence_gate(api)
    web_dir = Path(settings.MIZAN_WEB_DIR).resolve() if settings.MIZAN_WEB_DIR else None

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        async with api.router.lifespan_context(api):  # mounted apps don't get their own lifespan
            tasks = [asyncio.create_task(loop()) for loop in (checkin.run_forever, jobs.run_forever)]
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()

    root = FastAPI(title=f"Mizan ({settings.MIZAN_MODE})", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    root.mount("/api", api)

    async def pictures(scope, receive, send):
        await api({**scope, "root_path": ""}, receive, send)

    # A stored file's address is /uploads/…: the cloud's nginx answers it on the app's own address, so this server does too.
    root.mount("/uploads", pictures)

    @root.get("/{path:path}", include_in_schema=False)
    async def web(path: str):
        if web_dir is None or not (web_dir / "index.html").exists():
            return JSONResponse({"detail": "The app isn't installed here (MIZAN_WEB_DIR)."}, status_code=404)
        target = (web_dir / path).resolve()
        if path and target.is_file() and target.is_relative_to(web_dir):
            return FileResponse(target, headers={"Content-Security-Policy": page_policy(target)})
        return FileResponse(web_dir / "index.html", headers={"Cache-Control": "no-cache", "Content-Security-Policy": page_policy(web_dir / "index.html")})

    return root

def _lan_addresses() -> list[str]:
    """This computer's IPv4 addresses on local networks (best effort)."""
    import socket

    found: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    try:  # the address used to reach other networks
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            found.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(a for a in found if not a.startswith("127."))


@router.get("/network")
async def network(_: User = Depends(get_current_user)):
    """How tills reach this server (#88): its name and addresses. The app adds the port it's
    served on (the browser knows it)."""
    import socket

    lan = settings.MIZAN_MODE == "lan"
    return {"mode": settings.MIZAN_MODE, "hostname": socket.gethostname(),
            "mdns": "mizan.local" if lan else None, "addresses": _lan_addresses() if lan else [],
            "ca_certificate": _ca_path() is not None}
