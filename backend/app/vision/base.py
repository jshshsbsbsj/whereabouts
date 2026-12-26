"""Detection provider contracts (frozen in docs/CONTRACTS.md).

Boxes are normalized to 0..1 relative to the (EXIF-corrected) image:
``x1, y1`` is the top-left corner, ``x2, y2`` the bottom-right corner.
A detection is a *category observation* in one saved scene; it never
asserts that two observations are the same physical object.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

if TYPE_CHECKING:  # pragma: no cover - typing only
    from PIL import Image

ProviderState = Literal["ready", "not_installed", "loading", "error"]


class ProviderError(RuntimeError):
    """A detection provider failed to load or run."""


class ModelNotInstalledError(ProviderError):
    """The model weights are not present locally yet.

    The app must surface this as an explicit setup step (download on
    user action), never as fabricated detections.
    """


@dataclass
class DetectionResult:
    label: str
    class_id: int
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "class_id": self.class_id,
            "confidence": self.confidence,
            "x1": self.x1,
            "y1": self.y1,
            "x2": self.x2,
            "y2": self.y2,
        }


@dataclass
class ProviderHealth:
    provider_id: str
    name: str
    state: ProviderState
    detail: str = ""
    download_size_mb: float | None = None
    license: str | None = None

    def to_dict(self) -> dict:
        return {
            "provider_id": self.provider_id,
            "name": self.name,
            "state": self.state,
            "detail": self.detail,
            "download_size_mb": self.download_size_mb,
            "license": self.license,
        }


@runtime_checkable
class DetectionProvider(Protocol):
    """Interface every detection provider must implement."""

    provider_id: str
    name: str

    def health(self) -> ProviderHealth:
        """Report readiness without performing inference."""
        ...

    def load(self) -> None:
        """Load model weights (idempotent; loaded once, then reused)."""
        ...

    def detect(
        self,
        pil_image: "Image.Image",
        confidence: float = 0.35,
        inference_size: int = 416,
    ) -> list[DetectionResult]:
        """Detect objects in ``pil_image``.

        Returns detections at or above ``confidence``, sorted by
        descending confidence, with normalized 0..1 boxes.
        """
        ...

    def supported_categories(self) -> list[str]:
        """Category labels this provider can report."""
        ...
