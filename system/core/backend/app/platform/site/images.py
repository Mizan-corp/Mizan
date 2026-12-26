"""Widths of an uploaded photo (PLAN M1-08a, SYSTEM-REVIEW R14): what `site/media.py` stores next to
the original so a page can offer `srcset`, `width` and `height` (`site/assemble.py`).

`prepare()` reads the photo once and returns its intrinsic size, as a browser draws it (the EXIF
orientation applied), and the photo at each width of `WIDTHS` below its own, in AVIF and WebP. It
never makes a photo larger: a photo narrower than the smallest width gets one copy at its own width.
An animated GIF or WebP keeps only its size (its frames would be lost). Pure and CPU-bound: callers
run it in a thread.

AVIF needs nothing beyond the pinned Pillow (its wheels carry libavif, checked on the server
image's base, python:3.12-slim-bookworm); where a Pillow without it runs, the widths are WebP only.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO

WIDTHS = (320, 640, 960, 1280, 1920, 2560)
# A photo whose own width is within this share of a step above the step gets its own width instead.
CLOSE = 0.9
# Bigger than any photo a 5 MB upload should hold; refused before the pixels are decoded, so a small
# file that unpacks to a huge picture never reaches memory.
MAX_PIXELS = 50_000_000
AVIF = {"quality": 60, "speed": 6}
WEBP = {"quality": 80, "method": 4}
# EXIF orientations that turn the picture a quarter: the drawn width is the stored height.
_QUARTER_TURNS = {5, 6, 7, 8}


class ImageRefused(ValueError):
    pass


@dataclass(frozen=True)
class Width:
    width: int
    height: int
    content_type: str
    data: bytes = field(repr=False)


@dataclass(frozen=True)
class Prepared:
    width: int
    height: int
    widths: tuple[Width, ...]


def avif_available() -> bool:
    from PIL import features

    return bool(features.check_module("avif"))


def ladder(width: int) -> list[int]:
    """The widths a photo `width` px wide gets: each step clearly below its own, then its own width
    (or the largest step, when it is wider)."""
    top = min(width, WIDTHS[-1])
    return [w for w in WIDTHS if w <= top * CLOSE] + [top]


def _orientation(img) -> int:
    try:
        return int(img.getexif().get(0x0112) or 1)
    except Exception:  # an unreadable EXIF block draws as stored
        return 1


def prepare(data: bytes) -> Prepared:
    from PIL import Image, ImageOps

    try:
        img = Image.open(BytesIO(data))
    except Exception as err:
        raise ImageRefused("The file isn't an image this server can read.") from err
    with img:
        stored_w, stored_h = img.size
        if stored_w * stored_h > MAX_PIXELS:
            raise ImageRefused(f"The photo is {stored_w} × {stored_h} px; upload one under "
                               f"{MAX_PIXELS // 1_000_000} megapixels.")
        turned = _orientation(img) in _QUARTER_TURNS
        width, height = (stored_h, stored_w) if turned else (stored_w, stored_h)
        if getattr(img, "n_frames", 1) > 1:
            return Prepared(width, height, ())
        icc = img.info.get("icc_profile") if img.mode != "CMYK" else None
        steps = ladder(width)
        # A JPEG can be decoded at 1/2, 1/4 or 1/8 of its size: no larger than the widest step needs.
        top_h = max(1, round(steps[-1] * height / width))
        img.draft(img.mode, (top_h, steps[-1]) if turned else (steps[-1], top_h))
        try:
            img.load()
            img = ImageOps.exif_transpose(img)
        except Exception as err:
            raise ImageRefused("The photo can't be read to the end. Upload it again.") from err
        has_alpha = img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info)
        img = img.convert("RGBA" if has_alpha else "RGB")
        encoders = [("image/avif", "AVIF", AVIF)] if avif_available() else []
        encoders.append(("image/webp", "WEBP", WEBP))
        out: list[Width] = []
        source = img
        for w in reversed(steps):  # widest first: each width is made from the one above it
            h = max(1, round(w * height / width))
            if source.size != (w, h):
                source = source.resize((w, h), Image.LANCZOS, reducing_gap=3.0)
            for content_type, fmt, options in encoders:
                buf = BytesIO()
                source.save(buf, fmt, **options, **({"icc_profile": icc} if icc else {}))
                out.append(Width(w, h, content_type, buf.getvalue()))
        out.sort(key=lambda r: (r.content_type, r.width))
        return Prepared(width, height, tuple(out))
