"""Deterministic fake provider — TESTS ONLY.

Never used in production paths: it is reachable only when explicitly
requested (``WHEREABOUTS_PROVIDER=fake`` or ``create_provider("fake")``),
which the test suite uses so API/queue tests don't need real weights.
Its fixed output must never be presented to a user as a real detection.
"""

from __future__ import annotations

from PIL import Image

from ..base import DetectionResult, ProviderHealth
from ..categories import COCO_CATEGORIES
from ..postprocess import validate_detections

_FIXED: tuple[tuple[str, float, float, float, float, float], ...] = (
    # label, confidence, x1, y1, x2, y2
    ("book", 0.92, 0.10, 0.15, 0.45, 0.60),
    ("cup", 0.88, 0.55, 0.35, 0.75, 0.70),
)


class FakeProvider:
    provider_id = "fake"
    name = "Fake (tests only)"

    def health(self) -> ProviderHealth:
        return ProviderHealth(
            provider_id=self.provider_id,
            name=self.name,
            state="ready",
            detail="Deterministic test provider; not a real model.",
            download_size_mb=0.0,
            license=None,
        )

    def load(self) -> None:
        return None

    def detect(
        self,
        pil_image: Image.Image,
        confidence: float = 0.35,
        inference_size: int = 416,
    ) -> list[DetectionResult]:
        detections = [
            DetectionResult(
                label=label,
                class_id=COCO_CATEGORIES.index(label),
                confidence=conf,
                x1=x1,
                y1=y1,
                x2=x2,
                y2=y2,
            )
            for label, conf, x1, y1, x2, y2 in _FIXED
        ]
        return validate_detections(detections, min_confidence=confidence)

    def supported_categories(self) -> list[str]:
        return list(COCO_CATEGORIES)
