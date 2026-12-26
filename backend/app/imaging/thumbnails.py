"""Thumbnail creation and atomic JPEG saving.

Contract compatibility: docs/CONTRACTS.md describes
``make_thumbnail(img, path, max_px=480)`` while the BatchA-3 task describes
``make_thumbnail(img, max_px=480) -> Image``. Both call shapes are supported:
if the second positional argument is a path, the thumbnail is also saved
there (atomically, as JPEG); the thumbnail ``Image`` is always returned.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Union

from PIL import Image

__all__ = ["make_thumbnail", "save_jpeg", "to_rgb_on_white"]

PathLike = Union[str, os.PathLike]


def to_rgb_on_white(img: Image.Image) -> Image.Image:
    """Return an RGB copy of ``img``, compositing any alpha on white."""
    if img.mode == "RGB":
        return img.copy()
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        return background
    return img.convert("RGB")


def make_thumbnail(
    img: Image.Image,
    path_or_max_px: Union[PathLike, int, None] = None,
    max_px: int = 480,
) -> Image.Image:
    """Return a thumbnail copy of ``img`` capped at ``max_px`` on the long edge.

    Aspect ratio is preserved and the image is never upscaled. The source
    image is not modified. If a path is given (second positional argument or
    ``path=`` via that argument), the thumbnail is additionally written there
    as an atomic JPEG via :func:`save_jpeg`.
    """
    path: PathLike | None = None
    if isinstance(path_or_max_px, (str, os.PathLike)):
        path = path_or_max_px
    elif isinstance(path_or_max_px, int):
        max_px = path_or_max_px
    elif path_or_max_px is not None:
        raise TypeError("second argument must be a path or an int max_px")
    if max_px <= 0:
        raise ValueError("max_px must be positive")

    thumb = to_rgb_on_white(img)
    thumb.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
    # Drop any metadata carried over from the source.
    thumb.info.clear()
    if path is not None:
        save_jpeg(thumb, path)
    return thumb


def save_jpeg(img: Image.Image, path: PathLike, quality: int = 88) -> Path:
    """Save ``img`` as JPEG at ``path`` atomically; return the final ``Path``.

    Parent directories are created. The JPEG is written to a temporary file
    in the destination directory, flushed/fsynced, then moved over the target
    with :func:`os.replace`, so a crash never leaves a partial file at
    ``path`` and any previous file stays intact until the new one is ready.
    Alpha (if any) is composited on white; no EXIF/metadata is written.
    """
    if not 1 <= quality <= 95:
        raise ValueError("quality must be between 1 and 95")
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    rgb = to_rgb_on_white(img)
    rgb.info.clear()

    fd, tmp_name = tempfile.mkstemp(
        dir=str(dest.parent), prefix=f".{dest.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as fh:
            rgb.save(fh, format="JPEG", quality=quality)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, dest)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return dest
