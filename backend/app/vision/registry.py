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


def variant_options(paths: Any = None) -> list[dict[str, Any]]:
    """YOLOX variant options for ``GET /model/status`` (V2 contract).

    ``installed`` is a plain file-exists check in the models directory
    (no loading, no checksum re-verification on a status read).
    """
    from pathlib import Path

    from .providers.yolox import VARIANTS, _resolve_models_dir

    models_dir = _resolve_models_dir(paths)
    options: list[dict[str, Any]] = []
    for variant, meta in VARIANTS.items():
        try:
            installed = (Path(models_dir) / meta.filename).is_file()
        except OSError:
            installed = False
        options.append({
            "variant": variant,
            "name": meta.name or f"YOLOX-{variant.capitalize()}",
            "download_size_mb": meta.download_size_mb,
            "note": meta.note,
            "installed": installed,
        })
    return options
