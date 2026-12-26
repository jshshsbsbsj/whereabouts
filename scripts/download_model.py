#!/usr/bin/env python3
"""Explicitly download YOLOX ONNX weights for WHEREABOUTS (stdlib only).

Weights are never committed to the repo and never fetched silently — this
script (or the in-app install action) is the explicit opt-in.

  python scripts/download_model.py            # YOLOX-Nano (default, 3.5 MB)
  python scripts/download_model.py tiny       # YOLOX-Tiny (~20 MB, better mAP)
  python scripts/download_model.py --check    # verify only, download nothing
  python scripts/download_model.py --force    # re-download even if present

Source: official Megvii-BaseDetection YOLOX release 0.1.1rc0 (Apache-2.0).
Nano is verified against a pinned SHA-256. Tiny has no pinned checksum
(rather than guessing one — same policy as backend/app/vision/providers/
yolox.py); it must exceed 1 MB and its computed SHA-256 is printed.
Downloads go to a temp file in the target directory and are moved into
place atomically only after verification, so a failed download never
leaves a partial model behind.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE_BASE = (
    "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0"
)
MIN_MODEL_BYTES = 1_000_000

VARIANTS = {
    "nano": {
        "filename": "yolox_nano.onnx",
        "size_mb": 3.5,
        "sha256": "c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d",
    },
    "tiny": {
        "filename": "yolox_tiny.onnx",
        "size_mb": 20.0,
        "sha256": None,  # not pinned; size-checked, hash printed (see docstring)
    },
}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(path: Path, variant: str) -> tuple[bool, str]:
    """Return (ok, human-readable reason)."""
    spec = VARIANTS[variant]
    if not path.is_file():
        return False, "not present"
    size = path.stat().st_size
    if size <= MIN_MODEL_BYTES:
        return False, f"too small ({size} bytes) — likely a partial download"
    actual = sha256_of(path)
    if spec["sha256"] is not None:
        if actual != spec["sha256"]:
            return False, f"SHA-256 mismatch (got {actual})"
        return True, f"SHA-256 verified ({actual[:16]}…), {size / 1e6:.1f} MB"
    return True, f"size OK ({size / 1e6:.1f} MB), SHA-256 {actual} (not pinned)"


def download(url: str, dest_dir: Path) -> Path:
    """Download to a temp file in dest_dir; caller verifies + renames."""
    request = urllib.request.Request(
        url, headers={"User-Agent": "WHEREABOUTS-model-download"}
    )
    fd, tmp_name = tempfile.mkstemp(dir=dest_dir, suffix=".part")
    tmp = Path(tmp_name)
    try:
        with urllib.request.urlopen(request, timeout=120) as response, \
                os.fdopen(fd, "wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if total:
                    pct = done * 100 // total
                    print(f"\r  downloading… {done / 1e6:.1f} / "
                          f"{total / 1e6:.1f} MB ({pct}%)", end="", flush=True)
            print()
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return tmp


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download + verify YOLOX ONNX weights into data/models/.")
    parser.add_argument("variant", nargs="?", default="nano",
                        choices=sorted(VARIANTS),
                        help="model variant (default: nano)")
    parser.add_argument("--force", action="store_true",
                        help="re-download even if a valid model is present")
    parser.add_argument("--check", action="store_true",
                        help="verify the existing file only; download nothing")
    parser.add_argument("--models-dir", type=Path, default=None,
                        help="target directory (default: <repo>/data/models, "
                             "or $WHEREABOUTS_DATA_DIR/models)")
    args = parser.parse_args()

    if args.models_dir is not None:
        models_dir = args.models_dir
    elif os.environ.get("WHEREABOUTS_DATA_DIR"):
        models_dir = Path(os.environ["WHEREABOUTS_DATA_DIR"]) / "models"
    else:
        models_dir = ROOT / "data" / "models"
    spec = VARIANTS[args.variant]
    target = models_dir / spec["filename"]
    url = f"{RELEASE_BASE}/{spec['filename']}"

    ok, reason = verify(target, args.variant)
    if args.check:
        print(f"{target}: {'OK' if ok else 'NOT OK'} — {reason}")
        return 0 if ok else 1
    if ok and not args.force:
        print(f"YOLOX-{args.variant.capitalize()} already installed: {target}")
        print(f"  {reason}. Nothing to do (use --force to re-download).")
        return 0
    if target.is_file() and not ok:
        print(f"Existing file is invalid ({reason}); replacing it after a "
              "verified download.")

    models_dir.mkdir(parents=True, exist_ok=True)
    print(f"Downloading YOLOX-{args.variant.capitalize()} "
          f"(~{spec['size_mb']:.0f} MB, Apache-2.0) from:\n  {url}")
    try:
        tmp = download(url, models_dir)
    except (urllib.error.URLError, OSError) as exc:
        print(f"\nDownload failed: {exc}", file=sys.stderr)
        print("Check your internet connection and re-run: "
              f"python scripts/download_model.py {args.variant}",
              file=sys.stderr)
        return 1

    ok, reason = verify(tmp, args.variant)
    if not ok:
        tmp.unlink(missing_ok=True)
        print(f"Downloaded file failed verification ({reason}); "
              "discarded, existing model untouched.", file=sys.stderr)
        return 1
    os.replace(tmp, target)  # atomic on same filesystem
    print(f"Installed: {target}\n  {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
