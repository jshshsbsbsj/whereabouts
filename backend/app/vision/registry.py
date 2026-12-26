"""Provider registry: construct the configured detection provider.

The real provider (YOLOX) is the default. The fake provider is used
only when explicitly requested by name or via
``WHEREABOUTS_PROVIDER=fake`` (tests); there is no silent fallback to
fake detections if the real model is missing — that state surfaces as
``not_installed`` so the UI can offer the explicit install step.
"""

from __future__ import annotations

import os
from typing import Any

from .base import DetectionProvider
from .providers.fake import FakeProvider
from .providers.yolox import YoloxProvider

PROVIDER_IDS = ("yolox", "fake")


def create_provider(
    provider_id: str | None = None,
    paths: Any = None,
    variant: str = "nano",
) -> DetectionProvider:
    """Create a provider by id.

    ``provider_id=None`` reads ``WHEREABOUTS_PROVIDER`` (default
    ``"yolox"``). ``paths`` is the app's DataPaths (or a data root /
    models directory) used to locate downloaded weights.
    """
    resolved = (
        provider_id or os.environ.get("WHEREABOUTS_PROVIDER") or "yolox"
    ).strip().lower()
    if resolved == "yolox":
        return YoloxProvider(paths, variant=variant)
    if resolved == "fake":
        return FakeProvider()
    raise ValueError(
        f"Unknown detection provider {resolved!r}; expected one of "
        f"{PROVIDER_IDS}"
    )


# Alias for callers that prefer get_* naming.
get_provider = create_provider
