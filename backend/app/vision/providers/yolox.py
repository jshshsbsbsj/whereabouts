"""Real YOLOX ONNX detection provider (CPU, ONNX Runtime).

Weights: official Megvii-BaseDetection YOLOX release ``0.1.1rc0``
(Apache-2.0). Weights are never committed to the repo; they are
downloaded only on explicit user action via :meth:`YoloxProvider.install`
and verified before being moved into place:

- ``nano`` / ``tiny`` / ``small``: pinned SHA-256 (verified
  2026-12-26); the download must also exceed 1 MB. See
  docs/MODEL_SELECTION.md / MODEL_LICENSES.md.

Pre/post-processing follows the reference YOLOX demo exactly:
letterbox to a square ``inference_size`` canvas padded with grey 114,
BGR channel order, raw 0-255 float32 values (no mean/std
normalization), CHW layout. Outputs are decoded over strides 8/16/32
(``cx, cy`` offset by grid, ``w, h`` via ``exp``), scored as
objectness x class probability, filtered by class-aware NMS
(IoU 0.45), then mapped back through the letterbox ratio to
normalized 0..1 coordinates in the original image.
"""

from __future__ import annotations

import hashlib
import os
import threading
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from ..base import (
    DetectionResult,
    ModelNotInstalledError,
    ProviderError,
    ProviderHealth,
)
from ..categories import COCO_CATEGORIES
from ..postprocess import nms, validate_detections

_RELEASE_BASE = (
    "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0"
)
_STRIDES = (8, 16, 32)
_PAD_VALUE = 114
_NMS_IOU = 0.45
_MIN_MODEL_BYTES = 1_000_000


@dataclass(frozen=True)
class _Variant:
    filename: str
    url: str
    download_size_mb: float
    sha256: str | None  # None = not pinned; verified by size + ONNX load
    name: str = ""
    note: str = ""  # honest speed/accuracy note for /model/status


VARIANTS: dict[str, _Variant] = {
    "nano": _Variant(
        filename="yolox_nano.onnx",
        url=f"{_RELEASE_BASE}/yolox_nano.onnx",
        download_size_mb=3.5,
        sha256=(
            "c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d"
        ),
        name="YOLOX-Nano",
        note="Fastest (~25.8 mAP); best for older laptops, least accurate.",
    ),
    "tiny": _Variant(
        filename="yolox_tiny.onnx",
        url=f"{_RELEASE_BASE}/yolox_tiny.onnx",
        download_size_mb=20.1,
        sha256=(
            "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7"
        ),
        name="YOLOX-Tiny",
        note="Balanced speed and accuracy; noticeably slower than Nano.",
    ),
    "small": _Variant(
        filename="yolox_s.onnx",
        url=f"{_RELEASE_BASE}/yolox_s.onnx",
        download_size_mb=35.9,
        sha256=(
            "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"
        ),
        name="YOLOX-Small",
        note="Most accurate of the three, and the slowest on CPU.",
    ),
}


def _resolve_models_dir(paths: Any) -> Path:
    """Accept a DataPaths-like object, a data root, or a models dir."""
    if paths is None:
        return Path("data") / "models"
    # Path/str first: Path has a ``.root`` attribute ("/"), so checking
    # ``getattr(paths, "root")`` first would resolve to "/models".
    if isinstance(paths, (str, Path)):
        path = Path(paths)
        return path if path.name == "models" else path / "models"
    models = getattr(paths, "models", None)
    if models is not None:
        return Path(models)
    root = getattr(paths, "root", None)
    if root is not None:
        return Path(root) / "models"
    path = Path(paths)
    return path if path.name == "models" else path / "models"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def letterbox_bgr(
    image_bgr: np.ndarray, inference_size: int
) -> tuple[np.ndarray, float]:
    """Letterbox an HxWx3 uint8 BGR image onto a square grey canvas.

    Returns ``(canvas, ratio)`` where ``ratio`` maps original-image
    coordinates to canvas coordinates (divide canvas coords by it to
    get back to the original image).
    """
    height, width = image_bgr.shape[:2]
    ratio = min(inference_size / height, inference_size / width)
    resized_w = max(1, int(round(width * ratio)))
    resized_h = max(1, int(round(height * ratio)))
    try:
        import cv2

        resized = cv2.resize(
            image_bgr,
            (resized_w, resized_h),
            interpolation=cv2.INTER_LINEAR,
        )
    except ImportError:  # pragma: no cover - OpenCV is a pinned dep
        resized = np.asarray(
            Image.fromarray(image_bgr[:, :, ::-1]).resize(
                (resized_w, resized_h), Image.BILINEAR
            )
        )[:, :, ::-1]
    canvas = np.full(
        (inference_size, inference_size, 3), _PAD_VALUE, dtype=np.uint8
    )
    canvas[:resized_h, :resized_w] = resized
    return canvas, ratio


def decode_outputs(
    output: np.ndarray,
    inference_size: int,
    ratio: float,
    orig_width: int,
    orig_height: int,
    confidence: float,
) -> list[DetectionResult]:
    """Decode raw YOLOX output ``(1, N, 85)``/``(N, 85)`` to detections."""
    preds = np.asarray(output, dtype=np.float64)
    if preds.ndim == 3:
        preds = preds[0]
    if preds.ndim != 2 or preds.shape[1] < 5 + len(COCO_CATEGORIES):
        raise ProviderError(
            f"Unexpected YOLOX output shape {preds.shape}; "
            f"expected (N, {5 + len(COCO_CATEGORIES)})"
        )

    grids: list[np.ndarray] = []
    strides: list[np.ndarray] = []
    for stride in _STRIDES:
        grid_size = inference_size // stride
        ys, xs = np.meshgrid(
            np.arange(grid_size), np.arange(grid_size), indexing="ij"
        )
        grid = np.stack((xs, ys), axis=-1).reshape(-1, 2)
        grids.append(grid)
        strides.append(np.full((grid.shape[0], 1), stride, dtype=np.float64))
    grids_arr = np.concatenate(grids, axis=0)
    strides_arr = np.concatenate(strides, axis=0)
    if grids_arr.shape[0] != preds.shape[0]:
        raise ProviderError(
            f"YOLOX output has {preds.shape[0]} rows but strides "
            f"{_STRIDES} at size {inference_size} imply "
            f"{grids_arr.shape[0]}; inference_size must match the model run"
        )

    # Reference YOLOX decode: centre offset by grid, size via exp.
    centres = (preds[:, :2] + grids_arr) * strides_arr
    sizes = np.exp(preds[:, 2:4]) * strides_arr
    boxes = np.concatenate(
        [centres - sizes / 2.0, centres + sizes / 2.0], axis=1
    ) / ratio  # back to original-image pixel coordinates

    objectness = preds[:, 4]
    class_scores = preds[:, 5 : 5 + len(COCO_CATEGORIES)]
    class_ids = np.argmax(class_scores, axis=1)
    scores = objectness * class_scores[np.arange(preds.shape[0]), class_ids]

    keep_mask = scores >= confidence
    if not np.any(keep_mask):
        return []
    boxes = boxes[keep_mask]
    scores = scores[keep_mask]
    class_ids = class_ids[keep_mask]

    # Class-aware NMS: offset each class's boxes far apart so a single
    # NMS pass never suppresses a different category.
    offsets = class_ids.astype(np.float64)[:, None] * 4096.0
    kept = nms(boxes + offsets, scores, iou_threshold=_NMS_IOU)

    detections = [
        DetectionResult(
            label=COCO_CATEGORIES[int(class_ids[i])],
            class_id=int(class_ids[i]),
            confidence=float(scores[i]),
            x1=float(boxes[i, 0] / orig_width),
            y1=float(boxes[i, 1] / orig_height),
            x2=float(boxes[i, 2] / orig_width),
            y2=float(boxes[i, 3] / orig_height),
        )
        for i in kept
    ]
    return validate_detections(detections, min_confidence=confidence)


class YoloxProvider:
    """YOLOX-Nano/Tiny/Small via ONNX Runtime on CPU. Loads once, lazily."""

    provider_id = "yolox"
    license = "Apache-2.0"

    def __init__(self, paths: Any = None, variant: str = "nano") -> None:
        if variant not in VARIANTS:
            raise ValueError(
                f"Unknown YOLOX variant {variant!r}; expected one of "
                f"{sorted(VARIANTS)}"
            )
        self._models_dir = _resolve_models_dir(paths)
        self._variant = variant
        self._session: Any = None
        self._input_name: str | None = None
        self._load_error: str | None = None
        self._lock = threading.Lock()

    # -- identity -----------------------------------------------------
    @property
    def variant(self) -> str:
        return self._variant

    @property
    def name(self) -> str:
        return f"YOLOX-{self._variant.capitalize()}"

    @property
    def model_path(self) -> Path:
        return self._models_dir / VARIANTS[self._variant].filename

    def supported_categories(self) -> list[str]:
        return list(COCO_CATEGORIES)

    # -- health / loading ---------------------------------------------
    def health(self) -> ProviderHealth:
        meta = VARIANTS[self._variant]
        base = dict(
            provider_id=self.provider_id,
            name=self.name,
            download_size_mb=meta.download_size_mb,
            license=self.license,
        )
        if self._session is not None:
            return ProviderHealth(
                state="ready", detail="Model loaded and ready.", **base
            )
        if self._load_error:
            return ProviderHealth(state="error", detail=self._load_error, **base)
        path = self.model_path
        if not path.is_file():
            return ProviderHealth(
                state="not_installed",
                detail=(
                    f"{self.name} weights are not downloaded yet "
                    f"(~{meta.download_size_mb:.1f} MB, {self.license}). "
                    "Install the model to enable detection."
                ),
                **base,
            )
        if path.stat().st_size < _MIN_MODEL_BYTES:
            return ProviderHealth(
                state="error",
                detail=(
                    f"Model file {path.name} is suspiciously small "
                    f"({path.stat().st_size} bytes); reinstall the model."
                ),
                **base,
            )
        return ProviderHealth(
            state="ready",
            detail="Model file present; it loads on first use.",
            **base,
        )

    def _make_session(self, path: Path) -> Any:
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = min(4, os.cpu_count() or 1)
        options.inter_op_num_threads = 1
        return ort.InferenceSession(
            str(path),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )

    def load(self) -> None:
        if self._session is not None:
            return
        with self._lock:
            if self._session is not None:
                return
            path = self.model_path
            if not path.is_file():
                raise ModelNotInstalledError(
                    f"{self.name} weights not found at {path.name}; "
                    "install the model first."
                )
            try:
                session = self._make_session(path)
            except Exception as exc:  # ORT raises several error types
                self._load_error = (
                    f"Failed to load {self.name} weights: {exc}"
                )
                raise ProviderError(self._load_error) from exc
            self._input_name = session.get_inputs()[0].name
            self._session = session
            self._load_error = None

    # -- install --------------------------------------------------------
    def install(self, variant: str | None = None) -> ProviderHealth:
        """Download + verify weights for ``variant`` (default: current).

        Explicit user action only. The download lands in a temp file in
        the models directory, is verified (pinned SHA-256 + size; ONNX
        load for any unpinned variant), then atomically moved into place.
        On any failure the temp file is removed and existing weights
        are left untouched.
        """
        target_variant = variant or self._variant
        if target_variant not in VARIANTS:
            raise ValueError(
                f"Unknown YOLOX variant {target_variant!r}; expected "
                f"one of {sorted(VARIANTS)}"
            )
        meta = VARIANTS[target_variant]
        self._models_dir.mkdir(parents=True, exist_ok=True)
        destination = self._models_dir / meta.filename

        if destination.is_file() and self._is_valid_file(destination, meta):
            self._switch_variant(target_variant)
            return self.health()

        tmp_path = self._models_dir / f".{meta.filename}.{uuid.uuid4().hex}.tmp"
        try:
            request = urllib.request.Request(
                meta.url, headers={"User-Agent": "WHEREABOUTS/0.1"}
            )
            with urllib.request.urlopen(request, timeout=120) as response, \
                    tmp_path.open("wb") as out:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            if not self._is_valid_file(tmp_path, meta):
                raise ProviderError(
                    f"Downloaded {meta.filename} failed verification "
                    + (
                        "(SHA-256 mismatch)."
                        if meta.sha256
                        else "(too small or not a loadable ONNX model)."
                    )
                )
            os.replace(tmp_path, destination)  # atomic on same filesystem
        except ProviderError:
            tmp_path.unlink(missing_ok=True)
            raise
        except Exception as exc:
            tmp_path.unlink(missing_ok=True)
            raise ProviderError(
                f"Failed to download {self.name} weights: {exc}"
            ) from exc

        self._switch_variant(target_variant)
        return self.health()

    def _is_valid_file(self, path: Path, meta: _Variant) -> bool:
        if not path.is_file() or path.stat().st_size < _MIN_MODEL_BYTES:
            return False
        if meta.sha256 is not None:
            return _sha256_file(path) == meta.sha256
        # No pinned checksum for this variant (never guess one):
        # accept only if ONNX Runtime can actually load it. (All three
        # shipped variants are pinned; this is a defensive fallback.)
        try:
            self._make_session(path)
        except Exception:
            return False
        return True

    def _switch_variant(self, variant: str) -> None:
        with self._lock:
            if variant != self._variant:
                self._variant = variant
                self._session = None
                self._input_name = None
            self._load_error = None

    # -- inference ------------------------------------------------------
    def detect(
        self,
        pil_image: Image.Image,
        confidence: float = 0.35,
        inference_size: int = 416,
    ) -> list[DetectionResult]:
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        # YOLOX grids require a multiple of the largest stride (32).
        size = max(32, int(round(inference_size / 32.0)) * 32)
        self.load()

        rgb = np.asarray(pil_image.convert("RGB"))
        orig_height, orig_width = rgb.shape[:2]
        if orig_width == 0 or orig_height == 0:
            raise ValueError("Cannot run detection on an empty image")
        bgr = np.ascontiguousarray(rgb[:, :, ::-1])
        canvas, ratio = letterbox_bgr(bgr, size)
        # CHW, float32, raw 0-255 BGR: no mean/std normalization.
        tensor = canvas.transpose(2, 0, 1)[None].astype(np.float32)
        tensor = np.ascontiguousarray(tensor)

        outputs = self._session.run(None, {self._input_name: tensor})
        return decode_outputs(
            outputs[0], size, ratio, orig_width, orig_height, confidence
        )
