"""Layout Studio: API routes. None on the system API: an activity's defaults are the admin API's
(admin_api/routers/layouts.py), and a workspace's own layouts are the owner API's (owner_api/routers/layout.py)."""
from fastapi import APIRouter

router = APIRouter(prefix="/layout-studio", tags=["Layout Studio"])
