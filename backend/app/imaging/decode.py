"""Image ingestion: validation and normalization (PRD Agents 10/11).

Policy (frozen in docs/CONTRACTS.md / docs/STAGE0_REPORT.md):
- Accepted formats: JPEG, PNG, WEBP only.
- Byte-size limit (default 25 MB) and decoded-pixel limit (40 MP).
- EXIF orientation is applied, then all EXIF/metadata is stripped by
  building a brand-new image; original bytes are not retained by callers.
- Output is RGB (alpha composited on white), long edge capped at 1920 px.

Errors are raised as ``app.core.errors.ApiError(status, code, message)``.
That module is owned by BatchA-1 and may not exist yet while Batch A runs in
parallel, so it is imported lazily inside the raising helper; if it is
unavailable a compatible local fallback exception is used instead.
"""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from .hashes import sha256_bytes
from .thumbnails import to_rgb_on_white

__all__ = ["NormalizedImage", "validate_and_normalize", "ApiError"]

ALLOWED_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})
MAX_PIXELS = 40_000_000  # 40 MP decoded-pixel ceiling
MAX_LONG_EDGE = 1920

# Decompression-bomb guard: never let Pillow decode beyond our pixel ceiling.
# Pillow warns above MAX_IMAGE_PIXELS and raises DecompressionBombError above
# twice it; we additionally check header dimensions ourselves before loading,
# so oversized images are rejected with our structured 413 before any large
# allocation. Only ever lower the global, never raise an existing stricter cap.
if Image.MAX_IMAGE_PIXELS is None or Image.MAX_IMAGE_PIXELS > MAX_PIXELS:
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class _FallbackApiError(Exception):
    """Stand-in for app.core.errors.ApiError until BatchA-1 lands it."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.status_code = status
        self.code = code
        self.message = message


# Exported so callers/tests can catch whichever class is in effect; the
# raising helper below prefers the real app.core.errors.ApiError at call time.
ApiError = _FallbackApiError


def _raise(status: int, code: str, message: str) -> None:
    """Raise ApiError, importing the real class lazily to avoid batch races."""
    cls = None
    try:
        from app.core.errors import ApiError as _RealApiError

        cls = _RealApiError
    except Exception:
        try:
            from ..core.errors import ApiError as _RealApiError  # type: ignore

            cls = _RealApiError
        except Exception:
            cls = _FallbackApiError
    raise cls(status, code, message)


@dataclass
class NormalizedImage:
    """Result of :func:`validate_and_normalize`.

    ``width``/``height`` are the normalized image's dimensions (after EXIF
    orientation and the 1920 px long-edge cap). ``sha256`` is the hex digest
    of the *original uploaded bytes* (exact-duplicate detection).
    ``source_format`` is Pillow's canonical format name: "JPEG"|"PNG"|"WEBP".
    """

    pil_image: Image.Image
    width: int
    height: int
    sha256: str
    source_format: str

    @property
    def format(self) -> str:
        """Alias matching the field name used in docs/CONTRACTS.md."""
        return self.source_format


def _open_and_check(data: bytes) -> tuple[str, tuple[int, int]]:
    """Open header, enforce format + pixel limits, verify integrity.

    Returns (format, size). Raises ApiError 413/415/422. Does not decode
    pixel data beyond what ``verify()`` needs.
    """
    try:
        with warnings.catch_warnings():
            # We enforce the pixel ceiling ourselves right below.
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as img:
                fmt = img.format
                size = img.size
                if fmt is None:
                    _raise(422, "invalid_image", "File is not a recognizable image.")
                if fmt not in ALLOWED_FORMATS:
                    _raise(
                        415,
                        "unsupported_image",
                        f"Unsupported image format '{fmt}'. "
                        "Supported formats: JPEG, PNG, WEBP.",
                    )
                width, height = size
                if width <= 0 or height <= 0:
                    _raise(422, "invalid_image", "Image has invalid dimensions.")
                if width * height > MAX_PIXELS:
                    _raise(
                        413,
                        "image_dimensions_too_large",
                        f"Image is {width}x{height} "
                        f"({width * height / 1_000_000:.1f} MP); "
                        "the limit is 40 megapixels.",
                    )
                img.verify()
    except Image.DecompressionBombError:
        _raise(
            413,
            "image_dimensions_too_large",
            "Image dimensions exceed the 40 megapixel limit.",
        )
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        if hasattr(exc, "code") and hasattr(exc, "status"):
            raise  # an ApiError raised above; never remap it
        _raise(422, "invalid_image", "Image could not be decoded. The file may be corrupt or truncated.")
    return fmt, size  # type: ignore[return-value]


def validate_and_normalize(data: bytes, max_mb: int = 25) -> NormalizedImage:
    """Validate uploaded image bytes and return a normalized RGB image.

    Raises ApiError:
    - 413 ``image_too_large`` if ``len(data)`` exceeds ``max_mb`` MiB.
    - 415 ``unsupported_image`` if the format is not JPEG/PNG/WEBP.
    - 413 ``image_dimensions_too_large`` if decoded pixels exceed 40 MP.
    - 422 ``invalid_image`` if the data is empty or malformed/truncated.

    Normalization: EXIF orientation applied; first frame only for animated
    images; converted to RGB with alpha composited on white; long edge
    capped at 1920 px (LANCZOS, aspect preserved, never upscaled); all
    EXIF/metadata stripped (fresh image, empty ``info``).
    """
    if not data:
        _raise(422, "invalid_image", "Uploaded file is empty.")
    max_bytes = int(max_mb * 1024 * 1024)
    if len(data) > max_bytes:
        _raise(
            413,
            "image_too_large",
            f"Image is {len(data) / (1024 * 1024):.1f} MB; "
            f"the limit is {max_mb} MB.",
        )

    fmt, _size = _open_and_check(data)

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as img:
                if img.format != fmt:  # header changed between passes: reject
                    _raise(422, "invalid_image", "Image header is inconsistent.")
                try:
                    img.seek(0)  # first frame only (animated PNG/WEBP)
                except EOFError:
                    _raise(422, "invalid_image", "Image has no frames.")
                # Applies EXIF orientation and loads pixel data; truncated
                # files raise here because LOAD_TRUNCATED_IMAGES stays False.
                oriented = ImageOps.exif_transpose(img)
                rgb = to_rgb_on_white(oriented)
    except Image.DecompressionBombError:
        _raise(
            413,
            "image_dimensions_too_large",
            "Image dimensions exceed the 40 megapixel limit.",
        )
    except MemoryError:
        _raise(
            413,
            "image_dimensions_too_large",
            "Image is too large to decode safely.",
        )
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        if hasattr(exc, "code") and hasattr(exc, "status"):
            raise
        _raise(422, "invalid_image", "Image could not be decoded. The file may be corrupt or truncated.")

    if max(rgb.size) > MAX_LONG_EDGE:
        rgb.thumbnail((MAX_LONG_EDGE, MAX_LONG_EDGE), Image.Resampling.LANCZOS)

    # Fresh image => no EXIF, ICC profile, comments, or other metadata.
    normalized = Image.new("RGB", rgb.size)
    normalized.paste(rgb)

    return NormalizedImage(
        pil_image=normalized,
        width=normalized.width,
        height=normalized.height,
        sha256=sha256_bytes(data),
        source_format=fmt,
    )
