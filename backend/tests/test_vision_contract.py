"""Vision contract tests (PRD 36/48): COCO categories + aliases, fake
provider determinism, postprocess/NMS, annotation rendering, YOLOX
decode math, missing-model honesty, and — when the real weights are
present — a structural-only run of the real YOLOX-Nano model on a
synthetic image (no label assertions: synthetic shapes have no ground
truth, and fabricated expectations would be dishonest).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.core.paths import DataPaths
from app.vision.annotations import color_for_label, render_annotated
from app.vision.base import (
    DetectionProvider,
    DetectionResult,
    ModelNotInstalledError,
)
from app.vision.categories import ALIASES, COCO_CATEGORIES, resolve_category
from app.vision.postprocess import nms, validate_detections
from app.vision.providers.fake import FakeProvider
from app.vision.providers.yolox import YoloxProvider, decode_outputs, letterbox_bgr
from app.vision.registry import create_provider
from conftest import MODEL_PATH


def det(label="book", confidence=0.9, box=(0.1, 0.1, 0.5, 0.5), class_id=73):
    return DetectionResult(
        label=label, class_id=class_id, confidence=confidence,
        x1=box[0], y1=box[1], x2=box[2], y2=box[3],
    )


# ---------------------------------------------------------------------------
# Categories & aliases
# ---------------------------------------------------------------------------

def test_coco_categories_exactly_80_unique_in_model_order():
    assert len(COCO_CATEGORIES) == 80
    assert len(set(COCO_CATEGORIES)) == 80
    # Spot-check the YOLOX/COCO output order — reordering would silently
    # mislabel every real detection.
    assert COCO_CATEGORIES[0] == "person"
    assert COCO_CATEGORIES[39] == "bottle"
    assert COCO_CATEGORIES[41] == "cup"
    assert COCO_CATEGORIES[67] == "cell phone"
    assert COCO_CATEGORIES[73] == "book"
    assert COCO_CATEGORIES[79] == "toothbrush"
    assert all(label == label.lower() and label.strip() == label
               for label in COCO_CATEGORIES)


def test_aliases_only_point_at_real_categories():
    assert ALIASES
    for alias, target in ALIASES.items():
        assert target in COCO_CATEGORIES, (alias, target)
        assert alias not in COCO_CATEGORIES


@pytest.mark.parametrize(
    "query,expected",
    [
        ("book", "book"),
        ("BOOK", "book"),
        ("  cup  ", "cup"),
        ("cell phone", "cell phone"),
        ("cell-phone", "cell phone"),
        ("cell_phone", "cell phone"),
        ("mug", "cup"),
        ("phone", "cell phone"),
        ("smartphone", "cell phone"),
        ("sofa", "couch"),
        ("fridge", "refrigerator"),
        ("notebook", "book"),
        ("tv", "tv"),
        ("television", "tv"),
        ("hair dryer", "hair drier"),  # COCO's spelling, via alias
        ("books", "book"),             # simple plurals
        ("cups", "cup"),
        ("buses", "bus"),
        ("phones", "cell phone"),
        ("mugs", "cup"),
    ],
)
def test_resolve_category_known_terms(query, expected):
    assert resolve_category(query) == expected


@pytest.mark.parametrize(
    "query",
    ["keys", "wallet", "bag", "glasses", "charger", "remote control batteries",
     "", "   ", None, "xyzzy"],
)
def test_resolve_category_unsupported_terms_return_none(query):
    # Honest search: unsupported everyday objects are never guessed into
    # a category (e.g. "bag" could be backpack/handbag/suitcase).
    assert resolve_category(query) is None


# ---------------------------------------------------------------------------
# Fake provider (tests only) + registry
# ---------------------------------------------------------------------------

def test_fake_provider_is_deterministic_and_thresholded():
    provider = FakeProvider()
    image = Image.new("RGB", (320, 240), (200, 180, 160))
    first = provider.detect(image, confidence=0.35)
    second = provider.detect(image, confidence=0.35)
    assert [(d.label, d.confidence) for d in first] == [
        ("book", 0.92), ("cup", 0.88),
    ]
    assert first == second  # deterministic across calls
    assert [d.label for d in provider.detect(image, confidence=0.90)] == ["book"]
    assert provider.detect(image, confidence=0.95) == []
    for detection in first:
        assert COCO_CATEGORIES[detection.class_id] == detection.label
        assert 0.0 <= detection.x1 < detection.x2 <= 1.0
        assert 0.0 <= detection.y1 < detection.y2 <= 1.0


def test_fake_provider_health_and_categories():
    provider = FakeProvider()
    health = provider.health()
    assert health.provider_id == "fake"
    assert health.state == "ready"
    assert "not a real model" in health.detail
    assert provider.supported_categories() == COCO_CATEGORIES
    assert isinstance(provider, DetectionProvider)  # protocol shape


def test_registry_defaults_to_real_provider_never_fake(monkeypatch, tmp_path):
    monkeypatch.delenv("WHEREABOUTS_PROVIDER", raising=False)
    provider = create_provider(None, DataPaths(tmp_path))
    assert isinstance(provider, YoloxProvider)
    assert isinstance(create_provider("fake", DataPaths(tmp_path)), FakeProvider)
    with pytest.raises(ValueError):
        create_provider("cloud-magic", DataPaths(tmp_path))


# ---------------------------------------------------------------------------
# Postprocess / NMS
# ---------------------------------------------------------------------------

def test_validate_detections_clamps_and_sorts_without_mutating():
    original = det(confidence=1.7, box=(-0.5, -1.0, 1.4, 2.0))
    weaker = det(label="cup", confidence=0.5, box=(0.2, 0.2, 0.4, 0.4), class_id=41)
    cleaned = validate_detections([weaker, original])
    assert [d.label for d in cleaned] == ["book", "cup"]  # confidence desc
    clamped = cleaned[0]
    assert clamped.confidence == 1.0
    assert (clamped.x1, clamped.y1, clamped.x2, clamped.y2) == (0.0, 0.0, 1.0, 1.0)
    # Input objects are not mutated.
    assert original.confidence == 1.7 and original.x1 == -0.5


@pytest.mark.parametrize(
    "bad",
    [
        det(confidence=float("nan")),
        det(confidence=float("inf")),
        det(box=(float("nan"), 0.1, 0.5, 0.5)),
        det(box=(0.5, 0.1, 0.5, 0.5)),    # degenerate: x2 == x1
        det(box=(0.6, 0.1, 0.4, 0.5)),    # inverted
        det(box=(0.1, 0.9, 0.5, 0.2)),    # inverted y
        det(box=(2.0, 2.0, 3.0, 3.0)),    # fully outside -> degenerate
        det(confidence=0.2),              # below min_confidence below
    ],
)
def test_validate_detections_drops_garbage(bad):
    assert validate_detections([bad], min_confidence=0.35) == []


def test_validate_detections_empty_input():
    assert validate_detections([]) == []


def test_nms_suppresses_overlaps_keeps_distinct():
    boxes = np.array([
        [0.0, 0.0, 10.0, 10.0],
        [0.5, 0.5, 10.5, 10.5],    # heavy overlap with #0, lower score
        [50.0, 50.0, 60.0, 60.0],  # disjoint
    ])
    scores = np.array([0.9, 0.8, 0.7])
    assert nms(boxes, scores, iou_threshold=0.45) == [0, 2]
    assert nms(np.empty((0, 4)), np.empty((0,))) == []
    single = np.array([[0.0, 0.0, 1.0, 1.0]])
    assert nms(single, np.array([0.5])) == [0]


# ---------------------------------------------------------------------------
# Annotations
# ---------------------------------------------------------------------------

def test_render_annotated_draws_without_mutating_source():
    source = Image.new("RGB", (320, 240), (240, 240, 240))
    before = source.copy()
    rendered = render_annotated(source, [det(), det(label="cup", class_id=41)])
    assert rendered.size == source.size
    assert rendered.mode == "RGB"
    assert source.tobytes() == before.tobytes()  # untouched
    assert rendered.tobytes() != before.tobytes()  # boxes drawn
    # No detections -> clean copy, still a new image.
    clean = render_annotated(source, [])
    assert clean is not source
    assert clean.tobytes() == before.tobytes()


def test_color_for_label_deterministic():
    assert color_for_label("book") == color_for_label("book")
    assert all(0 <= channel <= 255 for channel in color_for_label("cup"))


# ---------------------------------------------------------------------------
# YOLOX provider: missing model, decode math, letterbox
# ---------------------------------------------------------------------------

def test_yolox_missing_model_is_honest_not_fabricated(tmp_path: Path):
    provider = YoloxProvider(DataPaths(tmp_path), variant="nano")
    health = provider.health()
    assert health.provider_id == "yolox"
    assert health.name == "YOLOX-Nano"
    assert health.state == "not_installed"
    assert health.license == "Apache-2.0"
    assert health.download_size_mb == pytest.approx(3.5)
    with pytest.raises(ModelNotInstalledError):
        provider.detect(Image.new("RGB", (64, 64)))
    assert provider.supported_categories() == COCO_CATEGORIES


def test_yolox_unknown_variant_and_bad_confidence(tmp_path: Path):
    with pytest.raises(ValueError):
        YoloxProvider(DataPaths(tmp_path), variant="huge")
    provider = YoloxProvider(DataPaths(tmp_path), variant="tiny")
    assert provider.name == "YOLOX-Tiny"
    with pytest.raises(ValueError):
        provider.detect(Image.new("RGB", (64, 64)), confidence=1.5)


def test_letterbox_bgr_shape_ratio_and_padding():
    image = np.zeros((100, 200, 3), dtype=np.uint8)  # H=100, W=200
    canvas, ratio = letterbox_bgr(image, 416)
    assert canvas.shape == (416, 416, 3)
    assert ratio == pytest.approx(416 / 200)
    # Below the resized image (height 208) the canvas is grey padding.
    assert (canvas[300, 10] == 114).all()
    assert (canvas[10, 10] == 0).all()


def _raw_yolox_output(inference_size: int = 416) -> np.ndarray:
    rows = sum((inference_size // s) ** 2 for s in (8, 16, 32))
    return np.zeros((1, rows, 85), dtype=np.float64)


def test_decode_outputs_recovers_a_planted_detection():
    output = _raw_yolox_output()
    # Plant one strong "book" (class 73) at a stride-8 grid cell.
    # Grid layout: stride 8 first, 52x52 cells, row-major (y, x).
    gx, gy = 10, 12
    row = gy * 52 + gx
    output[0, row, 0] = 0.5    # cx offset within cell
    output[0, row, 1] = 0.5    # cy offset
    output[0, row, 2] = math.log(4.0)   # w = exp(..) * stride = 32px canvas
    output[0, row, 3] = math.log(6.0)   # h = 48px canvas
    output[0, row, 4] = 0.95   # objectness
    output[0, row, 5 + 73] = 0.9  # book class score

    detections = decode_outputs(
        output, inference_size=416, ratio=1.0,
        orig_width=416, orig_height=416, confidence=0.35,
    )
    assert len(detections) == 1
    found = detections[0]
    assert found.label == "book"
    assert found.class_id == 73
    assert found.confidence == pytest.approx(0.95 * 0.9)
    # Centre at ((10.5)*8, (12.5)*8) = (84, 100) canvas px.
    assert (found.x1 + found.x2) / 2 == pytest.approx(84 / 416, abs=1e-6)
    assert (found.y1 + found.y2) / 2 == pytest.approx(100 / 416, abs=1e-6)
    assert found.x2 - found.x1 == pytest.approx(32 / 416, abs=1e-6)
    assert found.y2 - found.y1 == pytest.approx(48 / 416, abs=1e-6)


def test_decode_outputs_empty_and_shape_guard():
    assert decode_outputs(
        _raw_yolox_output(), 416, 1.0, 416, 416, confidence=0.35
    ) == []
    with pytest.raises(Exception):
        decode_outputs(np.zeros((1, 10, 85)), 416, 1.0, 416, 416, 0.35)
    with pytest.raises(Exception):
        decode_outputs(np.zeros((1, 3549, 10)), 416, 1.0, 416, 416, 0.35)


# ---------------------------------------------------------------------------
# Real YOLOX-Nano (structural validity only; skipped without weights)
# ---------------------------------------------------------------------------

@pytest.mark.skipif(
    not MODEL_PATH.is_file(),
    reason=f"real YOLOX weights absent at {MODEL_PATH} (explicit install step)",
)
def test_real_yolox_nano_structural_validity_on_synthetic_image():
    provider = YoloxProvider(DataPaths(MODEL_PATH.parents[1]), variant="nano")
    assert provider.health().state == "ready"

    # Synthetic scene: shapes/colours only — no ground-truth labels are
    # asserted, only that whatever the real model returns is well-formed.
    image = Image.new("RGB", (640, 480), (240, 240, 240))
    draw = ImageDraw.Draw(image)
    draw.rectangle([50, 50, 300, 400], fill=(30, 30, 200))
    draw.ellipse([350, 100, 550, 300], fill=(200, 30, 30))
    draw.rectangle([100, 420, 500, 460], fill=(30, 160, 30))

    detections = provider.detect(image, confidence=0.35, inference_size=416)
    assert isinstance(detections, list)
    assert provider.health().state == "ready"  # loaded once, reused
    confidences = [d.confidence for d in detections]
    assert confidences == sorted(confidences, reverse=True)
    for detection in detections:
        assert detection.label in COCO_CATEGORIES
        assert COCO_CATEGORIES[detection.class_id] == detection.label
        assert 0.35 <= detection.confidence <= 1.0
        assert 0.0 <= detection.x1 < detection.x2 <= 1.0
        assert 0.0 <= detection.y1 < detection.y2 <= 1.0

    # A blank frame must also run cleanly and return a list (usually
    # empty; we assert structure, not a fabricated count).
    blank = provider.detect(
        Image.new("RGB", (416, 416), (114, 114, 114)),
        confidence=0.35, inference_size=416,
    )
    assert isinstance(blank, list)
    assert all(d.label in COCO_CATEGORIES for d in blank)
