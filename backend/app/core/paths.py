"""Managed on-disk layout for WHEREABOUTS data.

Everything the app persists lives under one data directory::

    <data_dir>/
        whereabouts.sqlite3
        library/      normalized archival images
        thumbnails/   small previews
        annotated/    images with detection boxes rendered
        cache/        disposable derived files
        backups/      exported backup archives
        models/       downloaded model weights

Database rows and API responses only ever carry paths *relative* to
this root; :func:`safe_join` is the single guard used to turn a
relative path back into a filesystem path, and it refuses anything
that would escape the root.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DB_FILENAME = "whereabouts.sqlite3"

#: Subdirectories managed under the data root, in creation order.
SUBDIRECTORIES = ("library", "thumbnails", "annotated", "cache", "backups", "models")


def safe_join(root: Path | str, relative: str | Path) -> Path:
    """Join ``relative`` onto ``root``, refusing any escape.

    Raises:
        ValueError: if ``relative`` is empty, absolute, or resolves
            (after ``..`` segments and symlinks) outside ``root``.
    """
    rel = Path(relative)
    if not str(relative).strip() or rel.is_absolute():
        raise ValueError(f"unsafe relative path: {relative!r}")
    root_resolved = Path(root).resolve()
    candidate = (root_resolved / rel).resolve()
    if candidate != root_resolved and not candidate.is_relative_to(root_resolved):
        raise ValueError(f"path escapes data directory: {relative!r}")
    return candidate


def _dir_size_bytes(path: Path) -> int:
    """Total size of regular files under ``path`` (0 if missing)."""
    total = 0
    if not path.is_dir():
        return 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for name in filenames:
            try:
                total += (Path(dirpath) / name).stat().st_size
            except OSError:
                continue  # vanished mid-walk; usage is best-effort
    return total


@dataclass(frozen=True)
class DataPaths:
    """Resolved locations inside one WHEREABOUTS data directory."""

    root: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", Path(self.root).expanduser())

    # -- directories ---------------------------------------------------
    @property
    def library(self) -> Path:
        return self.root / "library"

    @property
    def thumbnails(self) -> Path:
        return self.root / "thumbnails"

    @property
    def annotated(self) -> Path:
        return self.root / "annotated"

    @property
    def cache(self) -> Path:
        return self.root / "cache"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def models(self) -> Path:
        return self.root / "models"

    # ``*_dir`` aliases for callers that prefer explicit names.
    library_dir = library
    thumbnails_dir = thumbnails
    annotated_dir = annotated
    cache_dir = cache
    backups_dir = backups
    models_dir = models

    @property
    def db_path(self) -> Path:
        return self.root / DB_FILENAME

    # -- operations ----------------------------------------------------
    def ensure(self) -> "DataPaths":
        """Create the root and all managed subdirectories."""
        self.root.mkdir(parents=True, exist_ok=True)
        for name in SUBDIRECTORIES:
            (self.root / name).mkdir(parents=True, exist_ok=True)
        return self

    def safe_join(self, relative: str | Path) -> Path:
        """Resolve a stored relative path inside this data root."""
        return safe_join(self.root, relative)

    def relative(self, path: Path | str) -> str:
        """Return ``path`` as a POSIX path relative to the root.

        Raises:
            ValueError: if ``path`` is outside the root.
        """
        resolved = Path(path).resolve()
        root_resolved = self.root.resolve()
        if not resolved.is_relative_to(root_resolved):
            raise ValueError(f"path is outside data directory: {path!r}")
        return resolved.relative_to(root_resolved).as_posix()

    def storage_usage(self) -> dict[str, int]:
        """Byte counts per storage category (best-effort, never raises).

        Keys match the insights API contract, plus ``cache_bytes``
        and ``database_bytes`` for internal callers.
        """
        usage = {
            "library_bytes": _dir_size_bytes(self.library),
            "thumbnails_bytes": _dir_size_bytes(self.thumbnails),
            "annotated_bytes": _dir_size_bytes(self.annotated),
            "cache_bytes": _dir_size_bytes(self.cache),
            "backups_bytes": _dir_size_bytes(self.backups),
            "models_bytes": _dir_size_bytes(self.models),
            "database_bytes": self.db_path.stat().st_size if self.db_path.is_file() else 0,
        }
        usage["total_bytes"] = sum(usage.values())
        return usage
