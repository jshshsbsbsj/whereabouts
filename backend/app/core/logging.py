"""Structured, privacy-safe logging.

Log lines are single-line JSON objects::

    {"ts": "...Z", "level": "INFO", "logger": "app.main",
     "event": "startup", "provider": "yolox"}

Privacy rules enforced here (defense in depth — callers should still
be careful):

- Fields named like user content (``note``, ``title``, ``image``,
  ``*_bytes`` payloads, ...) are dropped entirely.
- ``bytes`` values are never rendered.
- Absolute filesystem paths are reduced to their final component,
  so the user's home directory layout never reaches a log file.
- Long strings are truncated.

Use :func:`log_event` for structured events, or pass
``extra={"event_fields": {...}}`` to a standard logger call.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Field names that must never be logged (user content / payloads).
_DROPPED_KEYS = {
    "note",
    "notes",
    "title",
    "image",
    "image_bytes",
    "file_bytes",
    "data",
    "content",
    "query",
    "q",
    "password",
    "token",
}

_MAX_STRING = 200
# Windows (C:\...) and POSIX (/home/user/...) absolute paths inside
# strings. The lookbehind keeps URLs (http://host/path) untouched.
_ABS_PATH_RE = re.compile(r"(?:[A-Za-z]:\\[^\s\"']*|(?<![\w:/])/(?:[^\s\"'/]+/)+[^\s\"']*)")


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "<redacted:bytes>"
    if isinstance(value, Path):
        return value.name
    if isinstance(value, str):
        cleaned = _ABS_PATH_RE.sub(
            lambda m: re.split(r"[\\/]", m.group(0))[-1] or "<path>", value
        )
        if len(cleaned) > _MAX_STRING:
            cleaned = cleaned[:_MAX_STRING] + "…"
        return cleaned
    if isinstance(value, dict):
        return sanitize_fields(value)
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item) for item in value[:20]]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return _sanitize_value(str(value))


def sanitize_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Return a log-safe copy of ``fields`` (see module privacy rules)."""
    safe: dict[str, Any] = {}
    for key, value in fields.items():
        lowered = key.lower()
        if lowered in _DROPPED_KEYS or lowered.endswith("_bytes_payload"):
            continue
        if lowered.endswith("_path") or lowered.endswith("_dir"):
            # Paths: keep only the final component, whatever the type.
            safe[key] = re.split(r"[\\/]", str(value))[-1] if value else value
            continue
        safe[key] = _sanitize_value(value)
    return safe


class StructuredFormatter(logging.Formatter):
    """Render log records as one JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "event": _sanitize_value(record.getMessage()),
        }
        fields = getattr(record, "event_fields", None)
        if isinstance(fields, dict) and fields:
            payload.update(sanitize_fields(fields))
        if record.exc_info and record.exc_info[0] is not None:
            # Exception type only — messages can embed paths/user data.
            payload["error_type"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False, default=str)


_configured = False


def configure_logging(level: int | str = logging.INFO) -> None:
    """Install the structured formatter on the root logger (idempotent)."""
    global _configured
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(StructuredFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # Uvicorn's own loggers propagate to root once their handlers are off.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
    _configured = True


def get_logger(name: str) -> logging.Logger:
    """Return a logger; configures structured logging on first use."""
    if not _configured:
        configure_logging()
    return logging.getLogger(name)


def log_event(logger: logging.Logger, level: int, event: str, **fields: Any) -> None:
    """Emit a structured event with sanitized fields."""
    logger.log(level, event, extra={"event_fields": fields})
