"""Imaging ingestion tests (PRD 36/48): format allow-list, corrupt and
truncated data, byte/pixel ceilings (decompression-bomb guard), EXIF
orientation + stripping, alpha handling, long-edge cap, thumbnails and
atomic JPEG saving.

Unit-level against ``app.imaging``; API-level rejection is covered in
test_api_scenes / test_security.
"""

from __future__ import annotations

import hashlib
import io
import struct
import zlib
from pathlib import Path

import pytest
from PIL import Image

from app.core.errors import ApiError
from app.imaging.decode import MAX_LONG_EDGE, validate_and_normalize
from app.imaging.hashes import dhash, sha256_bytes
from app.imaging.thumbnails import make_thumbnail, save_jpeg, to_rgb_on_white
from conftest import make_image_bytes


def assert_api_error(excinfo, status: int, code: str) -> None:
    assert excinfo.value.status == status
    assert excinfo.value.code == code


# ---------------------------------------------------------------------------
# Valid inputs / normalization
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP"])
def test_supported_formats_normalize_to_rgb(fmt):
    raw = make_image_bytes(fmt, size=(120, 80))
    result = validate_and_normalize(raw)
    assert result.format == fmt
    assert result.source_format == fmt
    assert result.pil_image.mode == "RGB"
    assert (result.width, result.height) == (120, 80)
    assert result.sha256 == hashlib.sha256(raw).hexdigest()
    assert result.pil_image.info == {}


def test_small_image_is_never_upscaled():
    result = validate_and_normalize(make_image_bytes("PNG", size=(10, 5)))
    assert (result.width, result.height) == (10, 5)


def test_long_edge_capped_at_1920_preserving_aspect():
    result = validate_and_normalize(make_image_bytes("JPEG", size=(4000, 1000)))
    assert result.width == MAX_LONG_EDGE == 1920
    assert result.height == 480


def test_alpha_composited_on_white():
    transparent_black = make_image_bytes("PNG", size=(8, 8), color=(0, 0, 0, 0))
    result = validate_and_normalize(transparent_black)
    assert result.pil_image.getpixel((0, 0)) == (255, 255, 255)

    half_red = make_image_bytes("PNG", size=(8, 8), color=(255, 0, 0, 128))
    pixel = validate_and_normalize(half_red).pil_image.getpixel((0, 0))
    assert pixel[0] > 250 and 100 < pixel[1] < 160  # pinkish, not pure red


def test_animated_png_uses_first_frame_only():
    first = Image.new("RGB", (60, 40), (255, 0, 0))
    second = Image.new("RGB", (60, 40), (0, 0, 255))
    buffer = io.BytesIO()
    first.save(buffer, format="PNG", save_all=True, append_images=[second])
    result = validate_and_normalize(buffer.getvalue())
    assert (result.width, result.height) == (60, 40)
    assert result.pil_image.getpixel((30, 20))[0] > 200  # red first frame


# ---------------------------------------------------------------------------
# EXIF: orientation applied, metadata stripped
# ---------------------------------------------------------------------------

def _jpeg_with_exif(orientation: int) -> bytes:
    image = Image.new("RGB", (40, 20), (255, 0, 0))
    exif = Image.Exif()
    exif[274] = orientation          # Orientation
    exif[271] = "TestCam"            # Make
    exif[272] = "SecretModel X100"   # Model
    exif[305] = "Firmware 1.0"       # Software
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif.tobytes())
    return buffer.getvalue()


def test_exif_orientation_applied_and_metadata_stripped():
    # Orientation 6 = stored sideways; displayed size swaps axes.
    result = validate_and_normalize(_jpeg_with_exif(6))
    assert (result.width, result.height) == (20, 40)
    assert dict(result.pil_image.getexif()) == {}
    assert result.pil_image.info == {}


def test_exif_metadata_stripped_even_without_rotation():
    result = validate_and_normalize(_jpeg_with_exif(1))
    assert (result.width, result.height) == (40, 20)
    assert dict(result.pil_image.getexif()) == {}


def test_normalized_image_reencodes_without_source_metadata(tmp_path: Path):
    result = validate_and_normalize(_jpeg_with_exif(1))
    out = save_jpeg(result.pil_image, tmp_path / "out.jpg")
    with Image.open(out) as reopened:
        assert dict(reopened.getexif()) == {}
    assert b"SecretModel" not in out.read_bytes()
    assert b"TestCam" not in out.read_bytes()


# ---------------------------------------------------------------------------
# Corrupt / unsupported / oversized
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"not an image at all",
        b"\xff\xd8\xff\xe0" + b"\x00" * 64,          # JPEG magic, garbage body
        b"\x89PNG\r\n\x1a\n" + b"\x00" * 64,          # PNG magic, garbage body
        b"GIF89a" + b"\x00" * 64,
        b'{"json": true}',
        b"<svg xmlns='http://www.w3.org/2000/svg'></svg>",  # SVG never accepted
    ],
)
def test_corrupt_or_non_image_bytes_rejected(raw):
    with pytest.raises(ApiError) as excinfo:
        validate_and_normalize(raw)
    assert excinfo.value.status in (415, 422)


@pytest.mark.parametrize("fmt", ["GIF", "BMP", "TIFF"])
def test_unsupported_formats_rejected_415(fmt):
    with pytest.raises(ApiError) as excinfo:
        validate_and_normalize(make_image_bytes(fmt, size=(20, 20)))
    assert_api_error(excinfo, 415, "unsupported_image")


def test_truncated_jpeg_rejected():
    import os

    noise = Image.frombytes("RGB", (200, 200), os.urandom(200 * 200 * 3))
    buffer = io.BytesIO()
    noise.save(buffer, format="JPEG", quality=95)
    raw = buffer.getvalue()
    for cut in (10, len(raw) // 2, len(raw) - 5):
        with pytest.raises(ApiError) as excinfo:
            validate_and_normalize(raw[:cut])
        assert_api_error(excinfo, 422, "invalid_image")


def test_byte_size_limit_413():
    # Valid JPEG padded past the limit: size is checked before decode.
    raw = make_image_bytes("JPEG") + b"\x00" * (2 * 1024 * 1024)
    with pytest.raises(ApiError) as excinfo:
        validate_and_normalize(raw, max_mb=1)
    assert_api_error(excinfo, 413, "image_too_large")


def _png_with_declared_size(width: int, height: int) -> bytes:
    """Minimal PNG whose IHDR declares huge dimensions (bomb header).

    The decoder must reject from the header, before allocating/decoding
    tens of megapixels — so the file itself stays tiny.
    """

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IEND", b"")
    )


def test_pixel_limit_rejected_from_header_413():
    # 8000x6000 = 48 MP > 40 MP ceiling, in a <100 byte file.
    raw = _png_with_declared_size(8000, 6000)
    assert len(raw) < 200
    with pytest.raises(ApiError) as excinfo:
        validate_and_normalize(raw)
    assert_api_error(excinfo, 413, "image_dimensions_too_large")


def test_appended_payload_does_not_survive_normalization(tmp_path: Path):
    # Polyglot: valid JPEG + appended script. Normalization re-encodes
    # from decoded pixels, so the payload cannot ride along.
    raw = make_image_bytes("JPEG") + b"<script>alert(1)</script>"
    result = validate_and_normalize(raw)
    out = save_jpeg(result.pil_image, tmp_path / "clean.jpg")
    assert b"<script>" not in out.read_bytes()


# ---------------------------------------------------------------------------
# Thumbnails / save_jpeg / hashes
# ---------------------------------------------------------------------------

def test_make_thumbnail_caps_long_edge_and_preserves_source():
    source = Image.new("RGB", (960, 480), (10, 20, 30))
    thumb = make_thumbnail(source, max_px=480)
    assert thumb.size == (480, 240)
    assert source.size == (960, 480)  # not mutated
    small = make_thumbnail(Image.new("RGB", (100, 50)), max_px=480)
    assert small.size == (100, 50)  # never upscaled
    with pytest.raises(ValueError):
        make_thumbnail(source, max_px=0)


def test_make_thumbnail_can_also_save(tmp_path: Path):
    dest = tmp_path / "nested" / "thumb.jpg"
    thumb = make_thumbnail(Image.new("RGB", (960, 480)), dest, max_px=240)
    assert thumb.size == (240, 120)
    assert dest.is_file()
    with Image.open(dest) as saved:
        assert saved.format == "JPEG"
        assert saved.size == (240, 120)


def test_save_jpeg_is_atomic_and_validates_quality(tmp_path: Path):
    dest = tmp_path / "img.jpg"
    returned = save_jpeg(Image.new("RGBA", (50, 50), (0, 0, 0, 0)), dest)
    assert returned == dest
    assert dest.read_bytes()[:2] == b"\xff\xd8"
    # No temp-file leftovers in the destination directory.
    assert [p.name for p in tmp_path.iterdir()] == ["img.jpg"]
    # Overwrite works and stays atomic.
    save_jpeg(Image.new("RGB", (20, 20), (255, 0, 0)), dest)
    with Image.open(dest) as saved:
        assert saved.size == (20, 20)
    for bad_quality in (0, 96, 100):
        with pytest.raises(ValueError):
            save_jpeg(Image.new("RGB", (10, 10)), tmp_path / "x.jpg",
                      quality=bad_quality)


def test_to_rgb_on_white_modes():
    assert to_rgb_on_white(Image.new("L", (4, 4), 128)).mode == "RGB"
    assert to_rgb_on_white(Image.new("RGBA", (4, 4), (0, 0, 0, 0))).getpixel((0, 0)) == (255, 255, 255)
    rgb = Image.new("RGB", (4, 4), (1, 2, 3))
    copied = to_rgb_on_white(rgb)
    assert copied is not rgb and copied.getpixel((0, 0)) == (1, 2, 3)


def test_hashes():
    assert sha256_bytes(b"abc") == hashlib.sha256(b"abc").hexdigest()
    gradient = Image.linear_gradient("L").resize((64, 64)).convert("RGB")
    digest = dhash(gradient)
    assert len(digest) == 16
    int(digest, 16)  # valid hex
    assert dhash(gradient) == digest  # deterministic
    with pytest.raises(ValueError):
        dhash(gradient, hash_size=0)
