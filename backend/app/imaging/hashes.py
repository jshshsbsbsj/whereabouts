"""Hashing helpers for WHEREABOUTS imaging.

- ``sha256_bytes``: cryptographic digest of raw (uploaded) bytes, used for
  exact-duplicate detection / integrity.
- ``dhash``: 64-bit perceptual difference hash of a decoded image, used for
  near-duplicate hints. It is *not* an identity claim about physical objects.
"""

from __future__ import annotations

import hashlib

from PIL import Image

__all__ = ["sha256_bytes", "dhash"]


def sha256_bytes(data: bytes) -> str:
    """Return the lowercase hex SHA-256 digest of ``data``."""
    return hashlib.sha256(data).hexdigest()


def dhash(img: Image.Image, hash_size: int = 8) -> str:
    """Return a perceptual difference hash (dHash) as a hex string.

    The image is converted to grayscale, resized to
    ``(hash_size + 1) x hash_size``, and each pixel is compared with its
    right-hand neighbour, yielding ``hash_size * hash_size`` bits.
    With the default ``hash_size=8`` the result is 64 bits / 16 hex chars.

    Similar-looking images produce hashes with a small Hamming distance;
    the hash is stable across re-encoding and modest resizing.
    """
    if hash_size <= 0:
        raise ValueError("hash_size must be positive")
    gray = img.convert("L").resize(
        (hash_size + 1, hash_size), Image.Resampling.LANCZOS
    )
    pixels = list(gray.getdata())
    width = hash_size + 1
    bits = 0
    for row in range(hash_size):
        offset = row * width
        for col in range(hash_size):
            bits <<= 1
            if pixels[offset + col] > pixels[offset + col + 1]:
                bits |= 1
    hex_len = (hash_size * hash_size + 3) // 4
    return format(bits, f"0{hex_len}x")
