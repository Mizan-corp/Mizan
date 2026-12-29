"""What an uploaded picture really is, read from its bytes. Its name and the type a browser declares are only claims: a text
file renamed .jpg claims to be a JPEG, and would be stored and shown as a broken picture."""
from __future__ import annotations

from io import BytesIO

from fastapi import HTTPException

# MPO: a JPEG that carries a second picture, as many phones save them.
_TYPES = {"JPEG": "image/jpeg", "MPO": "image/jpeg", "PNG": "image/png", "GIF": "image/gif", "WEBP": "image/webp"}
NOT_A_PICTURE = "الملف ده مش صورة، حتى لو اسمه كده. اختار صورة بتفتح عندك: JPEG أو PNG أو GIF أو WebP."


def picture_type(data: bytes) -> str | None:
    """The type the bytes decode as, or None when they aren't a picture a browser shows."""
    from PIL import Image

    try:
        with Image.open(BytesIO(data)) as img:
            img.verify()
            return _TYPES.get(img.format)
    except Exception:
        return None


def checked_picture_type(data: bytes) -> str:
    """The picture's own type, whatever the upload declared; refused with the reason when it isn't a picture."""
    found = picture_type(data)
    if found is None:
        raise HTTPException(400, NOT_A_PICTURE)
    return found
