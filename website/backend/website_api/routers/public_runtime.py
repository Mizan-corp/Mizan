"""/_m/<hash>/<file> on a site's host: the public runtime's modules and the page styles
(ADR-021 D10, PLAN M1-13; app/platform/site/runtime_files.py).

In production nginx serves these from the web image (deploy/server/storefront-hosts.sh) and hands
this route only what the image does not hold: the styles of a release whose web image is not out
yet. In development this route serves everything, the modules from the runtime's own build
(npm run build -w system/site-runtime).

Only the recorded files answer: any other hash or name is a 404 and never a filesystem path.
"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.platform.site import runtime_files

router = APIRouter(tags=["Public site runtime"])

_KEEP = "public, max-age=31536000, immutable"


@router.api_route("/_m/{version}/{name}", methods=["GET", "HEAD"], include_in_schema=False)
async def runtime_file(version: str, name: str):
    found = runtime_files.lookup(version, name)
    if found is None:
        raise HTTPException(404, "Not found")
    body, media_type, exact = found
    return Response(body, media_type=media_type,
                    headers={"Cache-Control": _KEEP if exact else "no-cache", "X-Content-Type-Options": "nosniff"})
