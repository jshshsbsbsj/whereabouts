#!/usr/bin/env python3
"""Explicitly download CLIP semantic-search weights for WHEREABOUTS.

Stdlib only. Weights are never committed to the repo and never fetched
silently — this script (or the in-app install action) is the explicit
opt-in.

  python scripts/download_semantic_model.py           # download + verify
  python scripts/download_semantic_model.py --check   # verify only
  python scripts/download_semantic_model.py --force   # re-download all

Model: OpenAI CLIP ViT-B/32, dynamically quantized ONNX dual encoder
(vision + text) plus BPE tokenizer files, ~155 MB total, MIT license
(code and weights). Source is a pinned revision of the
Xenova/clip-vit-base-patch32 ONNX conversion of
openai/clip-vit-base-patch32; every file is verified against a pinned
SHA-256 before being moved into place atomically, so a failed or
tampered download never leaves a partial model behind. See
docs/SEMANTIC_MODEL.md.

The file specs below mirror backend/app/vision/semantic.py
(MODEL_FILES); backend/tests/test_semantic.py asserts they stay in
sync. They are duplicated here so this script stays stdlib-only and
runnable before the backend venv exists.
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
HF_BASE = (
    "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/"
    "6b7c523703ae26e39be4b03774966f8571c7f523"
)

# (local filename, url, sha256, size_bytes) — keep in sync with
# backend/app/vision/semantic.py MODEL_FILES.
FILES = [
    (
        "clip_vit_b32_vision_quantized.onnx",
        f"{HF_BASE}/onnx/vision_model_quantized.onnx",
        "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
        89_117_001,
    ),
    (
        "clip_vit_b32_text_quantized.onnx",
        f"{HF_BASE}/onnx/text_model_quantized.onnx",
        "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
        64_504_507,
    ),
    (
        "clip_vocab.json",
        f"{HF_BASE}/vocab.json",
        "5047b556ce86ccaf6aa22b3ffccfc52d391ea4accdab9c2f2407da5b742d4363",
        862_328,
    ),
    (
        "clip_merges.txt",
        f"{HF_BASE}/merges.txt",
        "9fd691f7c8039210e0fced15865466c65820d09b63988b0174bfe25de299051a",
        524_619,
    ),
]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(path: Path, sha256: str, size_bytes: int) -> tuple[bool, str]:
    """Return (ok, human-readable reason)."""
    if not path.is_file():
        return False, "not present"
    size = path.stat().st_size
    if size != size_bytes:
        return False, f"wrong size ({size} bytes, expected {size_bytes})"
    actual = sha256_of(path)
    if actual != sha256:
        return False, f"SHA-256 mismatch (got {actual})"
    return True, f"SHA-256 verified ({actual[:16]}…), {size / 1e6:.1f} MB"


def download(url: str, dest_dir: Path) -> Path:
    """Download to a temp file in dest_dir; caller verifies + renames."""
    request = urllib.request.Request(
        url, headers={"User-Agent": "WHEREABOUTS-model-download"}
    )
    fd, tmp_name = tempfile.mkstemp(dir=dest_dir, suffix=".part")
    tmp = Path(tmp_name)
    try:
        with urllib.request.urlopen(request, timeout=300) as response, \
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
        description="Download + verify CLIP ViT-B/32 semantic model "
                    "files into data/models/.")
    parser.add_argument("--force", action="store_true",
                        help="re-download even if valid files are present")
    parser.add_argument("--check", action="store_true",
                        help="verify existing files only; download nothing")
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

    total_mb = sum(size for *_x, size in FILES) / 1e6
    if args.check:
        all_ok = True
        for filename, _url, sha256, size in FILES:
            ok, reason = verify(models_dir / filename, sha256, size)
            all_ok = all_ok and ok
            print(f"{filename}: {'OK' if ok else 'NOT OK'} — {reason}")
        return 0 if all_ok else 1

    models_dir.mkdir(parents=True, exist_ok=True)
    print(f"CLIP ViT-B/32 semantic model (~{total_mb:.0f} MB total, MIT) "
          f"-> {models_dir}")
    for filename, url, sha256, size in FILES:
        target = models_dir / filename
        ok, reason = verify(target, sha256, size)
        if ok and not args.force:
            print(f"{filename}: already installed ({reason})")
            continue
        if target.is_file() and not ok:
            print(f"{filename}: existing file invalid ({reason}); "
                  "replacing after verified download.")
        print(f"{filename}: downloading from\n  {url}")
        try:
            tmp = download(url, models_dir)
        except (urllib.error.URLError, OSError) as exc:
            print(f"\nDownload failed: {exc}", file=sys.stderr)
            print("Check your internet connection and re-run: "
                  "python scripts/download_semantic_model.py",
                  file=sys.stderr)
            return 1
        ok, reason = verify(tmp, sha256, size)
        if not ok:
            tmp.unlink(missing_ok=True)
            print(f"Downloaded {filename} failed verification ({reason}); "
                  "discarded, existing files untouched.", file=sys.stderr)
            return 1
        os.replace(tmp, target)  # atomic on same filesystem
        print(f"{filename}: installed ({reason})")
    print("Semantic model ready. Natural-language search can be enabled "
          "in Settings.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
