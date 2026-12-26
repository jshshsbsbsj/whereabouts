"""Vision layer: provider abstraction, categories, annotation.

Real detection is YOLOX (ONNX, CPU) via
:mod:`app.vision.providers.yolox`; the fake provider exists for tests
only and is never a silent fallback.
"""

from .annotations import color_for_label, render_annotated
from .base import (
    DetectionProvider,
    DetectionResult,
    ModelNotInstalledError,
    ProviderError,
    ProviderHealth,
)
from .categories import ALIASES, COCO_CATEGORIES, resolve_category
from .postprocess import nms, validate_detections
from .registry import PROVIDER_IDS, create_provider, get_provider

__all__ = [
    "ALIASES",
    "COCO_CATEGORIES",
    "PROVIDER_IDS",
    "DetectionProvider",
    "DetectionResult",
    "ModelNotInstalledError",
    "ProviderError",
    "ProviderHealth",
    "color_for_label",
    "create_provider",
    "get_provider",
    "nms",
    "render_annotated",
    "resolve_category",
    "validate_detections",
]
