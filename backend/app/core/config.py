"""Environment-driven settings for the WHEREABOUTS backend.

Configuration is intentionally small and local-first:

- ``WHEREABOUTS_DATA_DIR``: managed data directory
  (default ``<repo>/data``).
- ``WHEREABOUTS_PROVIDER``: detection provider, ``yolox`` (default,
  the real local model) or ``fake`` (deterministic, tests only).
- ``WHEREABOUTS_HOST`` / ``WHEREABOUTS_PORT``: bind address
  (default ``127.0.0.1:8000``; the server must stay on loopback).

User-facing preferences (confidence threshold, model variant, theme,
...) are *not* here: they live in the ``settings`` database table and
are managed by the settings service.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

APP_NAME = "WHEREABOUTS"
APP_VERSION = "0.1.0"

PROVIDER_YOLOX = "yolox"
PROVIDER_FAKE = "fake"
SUPPORTED_PROVIDERS = (PROVIDER_YOLOX, PROVIDER_FAKE)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

# backend/app/core/config.py -> parents[3] is the repository root.
_REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = _REPO_ROOT / "data"


@dataclass(frozen=True)
class Settings:
    """Immutable process settings, built once from the environment."""

    data_dir: Path = DEFAULT_DATA_DIR
    provider: str = PROVIDER_YOLOX
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    app_name: str = APP_NAME
    version: str = APP_VERSION

    def __post_init__(self) -> None:
        provider = self.provider.strip().lower()
        if provider not in SUPPORTED_PROVIDERS:
            raise ValueError(
                f"WHEREABOUTS_PROVIDER must be one of {SUPPORTED_PROVIDERS}, "
                f"got {self.provider!r}"
            )
        object.__setattr__(self, "provider", provider)
        object.__setattr__(self, "data_dir", Path(self.data_dir).expanduser())
        if not (1 <= self.port <= 65535):
            raise ValueError(f"port out of range: {self.port}")

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        """Build settings from ``env`` (defaults to ``os.environ``)."""
        source = os.environ if env is None else env

        data_dir_raw = source.get("WHEREABOUTS_DATA_DIR", "").strip()
        data_dir = Path(data_dir_raw).expanduser() if data_dir_raw else DEFAULT_DATA_DIR
        if not data_dir.is_absolute():
            data_dir = (Path.cwd() / data_dir).resolve()

        port_raw = source.get("WHEREABOUTS_PORT", "").strip()
        try:
            port = int(port_raw) if port_raw else DEFAULT_PORT
        except ValueError as exc:
            raise ValueError(f"WHEREABOUTS_PORT is not an integer: {port_raw!r}") from exc

        return cls(
            data_dir=data_dir,
            provider=source.get("WHEREABOUTS_PROVIDER", PROVIDER_YOLOX),
            host=source.get("WHEREABOUTS_HOST", DEFAULT_HOST).strip() or DEFAULT_HOST,
            port=port,
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings (cached).

    Tests that change the environment should call
    ``get_settings.cache_clear()`` or construct ``Settings`` directly.
    """
    return Settings.from_env()
