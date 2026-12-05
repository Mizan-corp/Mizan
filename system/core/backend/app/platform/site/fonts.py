"""Self-hosted website fonts (app/platform/site/assets/fonts).

The site theme's @font-face rules point at /site/assets/fonts/<file> (see render._font_faces).
The files are the same woff2 subsets the Studio already ships: IBM Plex Sans Arabic 400-700 and
Cairo 600-800, arabic and latin per weight. They live in the kernel so the public website serves
them from its own origin, with no third-party font CDN in the visitor's path.

Only the recorded files are served: the set is fixed at import time, so any other name (including
a path segment that tries to climb out of the directory) is a 404 and never a filesystem read.
Cached for a year because a file name carries family, weight and subset: a changed font ships
under a new name instead of being invalidated.
"""
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

FONT_DIR = Path(__file__).resolve().parent / "assets" / "fonts"
FONT_FILES = frozenset(p.name for p in FONT_DIR.glob("*.woff2")) if FONT_DIR.is_dir() else frozenset()
CACHE_HEADERS = {"cache-control": "public, max-age=31536000, immutable"}

fonts_router = APIRouter(prefix="/site/assets/fonts", tags=["Site fonts"])


@fonts_router.get("/{filename}")
async def font_file(filename: str):
    if filename not in FONT_FILES:
        raise HTTPException(404, "الخط غير موجود")
    return FileResponse(FONT_DIR / filename, media_type="font/woff2", headers=CACHE_HEADERS)
