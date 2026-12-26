"""Post-processing: validation/clamping of detections and NMS."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

from .base import DetectionResult

# Boxes thinner than this (in normalized units) after clamping are
# degenerate slivers, not usable evidence, and are dropped.
_MIN_BOX_SIZE = 1e-4


def validate_detections(
    detections: list[DetectionResult],
    min_confidence: float = 0.0,
) -> list[DetectionResult]:
    """Clamp boxes/confidence into range and drop degenerate results.

    - Non-finite coordinates or confidence: dropped.
    - Confidence outside 0..1: clamped into range.
    - Coordinates: clamped to 0..1; boxes that end up degenerate
      (``x2 <= x1`` or ``y2 <= y1``, within a small epsilon): dropped.
    - Below ``min_confidence`` (after clamping): dropped.
    - Result is sorted by descending confidence.

    Input objects are not mutated; clamped copies are returned.
    """
    cleaned: list[DetectionResult] = []
    for det in detections:
        values = (det.confidence, det.x1, det.y1, det.x2, det.y2)
        if not all(math.isfinite(v) for v in values):
            continue
        confidence = min(1.0, max(0.0, float(det.confidence)))
        if confidence < min_confidence:
            continue
        x1 = min(1.0, max(0.0, float(det.x1)))
        y1 = min(1.0, max(0.0, float(det.y1)))
        x2 = min(1.0, max(0.0, float(det.x2)))
        y2 = min(1.0, max(0.0, float(det.y2)))
        if x2 - x1 <= _MIN_BOX_SIZE or y2 - y1 <= _MIN_BOX_SIZE:
            continue
        cleaned.append(
            replace(det, confidence=confidence, x1=x1, y1=y1, x2=x2, y2=y2)
        )
    cleaned.sort(key=lambda d: d.confidence, reverse=True)
    return cleaned


def nms(
    boxes: np.ndarray,
    scores: np.ndarray,
    iou_threshold: float = 0.45,
) -> list[int]:
    """Greedy non-maximum suppression.

    ``boxes`` is an ``(N, 4)`` array of ``x1, y1, x2, y2`` (any consistent
    coordinate space), ``scores`` an ``(N,)`` array. Returns kept indices
    in descending-score order. Class-aware suppression is the caller's
    job (run per class, or offset boxes per class before calling).
    """
    if boxes.size == 0:
        return []
    boxes = np.asarray(boxes, dtype=np.float64)
    scores = np.asarray(scores, dtype=np.float64)
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size > 0:
        idx = int(order[0])
        keep.append(idx)
        if order.size == 1:
            break
        rest = order[1:]
        inter_x1 = np.maximum(x1[idx], x1[rest])
        inter_y1 = np.maximum(y1[idx], y1[rest])
        inter_x2 = np.minimum(x2[idx], x2[rest])
        inter_y2 = np.minimum(y2[idx], y2[rest])
        inter_w = np.maximum(0.0, inter_x2 - inter_x1)
        inter_h = np.maximum(0.0, inter_y2 - inter_y1)
        inter = inter_w * inter_h
        union = areas[idx] + areas[rest] - inter
        iou = np.where(union > 0, inter / np.maximum(union, 1e-9), 0.0)
        order = rest[iou <= iou_threshold]
    return keep
