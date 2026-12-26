"""WHEREABOUTS service layer (BatchA-4: Agents 17/18/19/23/33/34/07).

This package ``__init__`` deliberately does *not* eagerly import the
service submodules (that would create import cycles).  It holds the
shared plumbing every service needs:

- :class:`AppState` — the runtime bundle routes/services operate on.
- :func:`build_state` — one-call construction for ``app.main``.
- Small defensive adapters (``api_error``, ``utcnow``, ``isoformat``,
  ``open_session``, category helpers) that code against the frozen
  contracts in ``docs/CONTRACTS.md`` while tolerating sibling modules
  landing in parallel.

State contract (what ``app.main`` sets on ``request.app.state`` — see
``app.api.routes.get_state`` which reads exactly these attributes):

- ``settings``        : ``app.core.config.Settings`` (process config)
- ``paths``           : ``app.core.paths.DataPaths``
- ``engine``          : SQLAlchemy engine
- ``session_factory`` : ``sessionmaker`` bound to ``engine``
- ``provider_getter`` : zero-arg callable returning the detection
  provider (lazily constructed + cached by main), *or* ``provider``
  holding the provider object directly
- ``settings_getter`` : optional zero-arg callable returning the
  persisted user-settings dict
- ``coordinator``     : ``ProcessingCoordinator`` (may be ``None``;
  scenes then stay ``pending`` in the DB and are picked up later)
- ``whereabouts``     : optional pre-built :class:`AppState`
  (``build_state(...)`` result); takes precedence when consistent.

``build_state(config)`` returns an :class:`AppState` with all of the
above wired (paths ensured, DB initialised, provider constructed,
coordinator created and — by default — started).  Main integration is
therefore either::

    state = build_state(get_settings())
    app.state.whereabouts = state          # + individual attrs if wanted

or simply including ``app.api.routes.router`` (with
``prefix="/api/v1"``) and letting ``get_state`` adapt whatever main
already put on ``app.state``.
"""

from __future__ import annotations

import os
import re
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

__version__ = "0.1.0"

__all__ = [
    "AppState",
    "build_state",
    "api_error",
    "utcnow",
    "isoformat",
    "parse_datetime",
    "new_uuid",
    "open_session",
    "get_categories",
    "resolve_category",
    "normalize_term",
    "__version__",
]


# ---------------------------------------------------------------------------
# Errors / time / ids
# ---------------------------------------------------------------------------

def api_error(status: int, code: str, message: str) -> Exception:
    """Build the structured ``ApiError`` from ``app.core.errors``.

    Imported lazily (sibling module); falls back to a compatible local
    exception class carrying ``status``/``status_code``/``code``/
    ``message`` so services never crash on import order.  Messages
    must never contain absolute paths or user content.
    """
    try:
        from app.core.errors import ApiError

        return ApiError(status, code, message)
    except Exception:
        try:
            from ..core.errors import ApiError  # type: ignore

            return ApiError(status, code, message)
        except Exception:
            pass

    class _FallbackApiError(Exception):
        def __init__(self, status_: int, code_: str, message_: str) -> None:
            super().__init__(message_)
            self.status = status_
            self.status_code = status_
            self.code = code_
            self.message = message_

    return _FallbackApiError(status, code, message)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def isoformat(value: Any) -> str | None:
    """UTC ISO-8601 string with ``Z`` suffix (contract format)."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return str(value)


def parse_datetime(value: Any) -> datetime | None:
    """Parse an ISO-8601 string / datetime into aware UTC, or ``None``.

    Raises ``ApiError(422, "validation_error", ...)`` for unparseable
    non-empty input so bad client timestamps fail loudly, not silently.
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)):
        dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00").replace("z", "+00:00"))
        except ValueError:
            raise api_error(
                422, "validation_error", "Timestamp must be ISO-8601 (UTC)."
            ) from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Categories (vision contract, with a conservative local fallback)
# ---------------------------------------------------------------------------

_FALLBACK_CATEGORIES: list[str] = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train",
    "truck", "boat", "traffic light", "fire hydrant", "stop sign",
    "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep",
    "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard",
    "sports ball", "kite", "baseball bat", "baseball glove", "skateboard",
    "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork",
    "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair",
    "couch", "potted plant", "bed", "dining table", "toilet", "tv",
    "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave",
    "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase",
    "scissors", "teddy bear", "hair drier", "toothbrush",
]

_FALLBACK_ALIASES: dict[str, str] = {
    "phone": "cell phone", "smartphone": "cell phone",
    "mobile phone": "cell phone", "sofa": "couch", "mug": "cup",
    "television": "tv", "bike": "bicycle", "fridge": "refrigerator",
    "plant": "potted plant", "table": "dining table", "notebook": "book",
}


def normalize_term(value: Any) -> str:
    """Lowercase, punctuation-light, single-spaced search term."""
    text = str(value or "").strip().lower()
    text = text.replace("-", " ").replace("_", " ")
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def get_categories() -> list[str]:
    try:
        from app.vision.categories import COCO_CATEGORIES

        return list(COCO_CATEGORIES)
    except Exception:
        return list(_FALLBACK_CATEGORIES)


def resolve_category(query: Any) -> str | None:
    """Resolve a user term to a supported category label, or ``None``.

    Prefers ``app.vision.categories.resolve_category`` (aliases +
    plurals); the fallback mirrors that behaviour conservatively —
    unsupported terms return ``None`` rather than guessing.
    """
    term = normalize_term(query)
    if not term:
        return None
    try:
        from app.vision.categories import resolve_category as _resolve

        resolved = _resolve(term)
        if resolved:
            return str(resolved)
        # Their resolver already handled aliases/plurals; trust a miss.
        return None
    except Exception:
        pass
    categories = _FALLBACK_CATEGORIES
    if term in categories:
        return term
    if term in _FALLBACK_ALIASES:
        return _FALLBACK_ALIASES[term]
    candidates: list[str] = []
    if term.endswith("ies") and len(term) > 3:
        candidates.append(term[:-3] + "y")
    if term.endswith("es") and len(term) > 2:
        candidates.append(term[:-2])
    if term.endswith("s") and len(term) > 1:
        candidates.append(term[:-1])
    for candidate in candidates:
        if candidate in categories:
            return candidate
        if candidate in _FALLBACK_ALIASES:
            return _FALLBACK_ALIASES[candidate]
    return None


# ---------------------------------------------------------------------------
# App state
# ---------------------------------------------------------------------------

@dataclass
class AppState:
    """Runtime bundle shared by routes, services and the coordinator."""

    config: Any = None                      # app.core.config.Settings
    paths: Any = None                       # app.core.paths.DataPaths
    engine: Any = None                      # SQLAlchemy engine
    session_factory: Any = None             # sessionmaker
    coordinator: Any = None                 # ProcessingCoordinator | None
    provider_getter: Any = None             # Callable[[], provider] | None
    settings_getter: Any = None             # Callable[[], dict] | None
    version: str = __version__
    _provider: Any = field(default=None, repr=False)
    _provider_override: Any = field(default=None, repr=False)

    @property
    def settings(self) -> Any:
        """Alias matching ``app.state.settings`` in main (process config)."""
        return self.config

    @settings.setter
    def settings(self, value: Any) -> None:
        self.config = value

    @property
    def provider(self) -> Any:
        """Current detection provider (override > getter > stored)."""
        if self._provider_override is not None:
            return self._provider_override
        if callable(self.provider_getter):
            try:
                provider = self.provider_getter()
            except Exception:
                provider = None
            if provider is not None:
                self._provider = provider
                return provider
        return self._provider

    @provider.setter
    def provider(self, value: Any) -> None:
        self._provider_override = value
        self._provider = value

    def data_dir(self) -> Path:
        root = getattr(self.paths, "root", None)
        if root is not None:
            return Path(root)
        data_dir = getattr(self.config, "data_dir", None)
        if data_dir is not None:
            return Path(data_dir)
        env = os.environ.get("WHEREABOUTS_DATA_DIR", "").strip()
        return Path(env) if env else Path.cwd() / "data"


@contextmanager
def open_session(state: Any) -> Iterator[Any]:
    """Yield a DB session from an AppState / session_factory / session.

    Commits on success, rolls back on error (mirrors
    ``app.db.session.session_scope`` semantics).  If handed an existing
    session it is yielded as-is and *not* committed/closed here.
    """
    # Existing session?
    if hasattr(state, "query") or hasattr(state, "execute") and hasattr(state, "commit"):
        # Distinguish a Session from an Engine: sessions have ``add``.
        if hasattr(state, "add"):
            yield state
            return
    factory = getattr(state, "session_factory", None) or state
    if factory is None:
        raise api_error(503, "database_unavailable", "Database is not initialized.")
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        try:
            session.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            session.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------

def _read_persisted_variant(session_factory: Any) -> str:
    """Best-effort read of the persisted ``model_variant`` setting."""
    try:
        import json

        from app.db.models import Setting

        with open_session(session_factory) as session:
            row = session.get(Setting, "model_variant")
            if row is not None:
                value = json.loads(row.value)
                if value in ("nano", "tiny"):
                    return str(value)
    except Exception:
        pass
    return "nano"


def build_provider(config: Any, paths: Any, variant: str = "nano") -> Any:
    """Construct the configured provider via the vision registry."""
    provider_id = str(getattr(config, "provider", "") or "").strip().lower()
    if not provider_id:
        provider_id = os.environ.get("WHEREABOUTS_PROVIDER", "yolox").strip().lower()
    try:
        from app.vision.registry import create_provider

        return create_provider(provider_id, paths, variant=variant)
    except Exception:
        pass
    # Direct construction fallback (registry shape changed / missing).
    if provider_id == "fake":
        from app.vision.providers.fake import FakeProvider

        return FakeProvider()
    from app.vision.providers.yolox import YoloxProvider

    return YoloxProvider(paths, variant)


def build_state(config: Any = None, *, start_worker: bool = True) -> AppState:
    """Build a fully-wired :class:`AppState` (trivial main integration).

    Steps: resolve config (``get_settings()`` when omitted) → ensure
    data dirs → ``init_db(paths)`` → session factory → provider (with
    the persisted model variant) → processing coordinator (started
    unless ``start_worker=False``; ``start()`` is idempotent, so main
    may also call it in lifespan).
    """
    if config is None:
        from app.core.config import get_settings

        config = get_settings()

    from app.core.paths import DataPaths
    from app.db.session import init_db, make_session_factory

    data_dir = getattr(config, "data_dir", None) or (
        os.environ.get("WHEREABOUTS_DATA_DIR", "").strip() or Path.cwd() / "data"
    )
    paths = DataPaths(Path(data_dir))
    paths.ensure()
    engine = init_db(paths)
    session_factory = make_session_factory(engine)

    variant = _read_persisted_variant(session_factory)
    provider = build_provider(config, paths, variant=variant)

    state = AppState(
        config=config,
        paths=paths,
        engine=engine,
        session_factory=session_factory,
        version=str(getattr(config, "version", __version__) or __version__),
    )
    state.provider = provider

    def _settings_getter() -> dict[str, Any]:
        from .settings_service import get_settings_dict

        with open_session(state) as session:
            return get_settings_dict(session)

    state.settings_getter = _settings_getter
    state.provider_getter = lambda: state.provider  # noqa: E731

    from ..processing.coordinator import ProcessingCoordinator

    coordinator = ProcessingCoordinator(
        session_factory=session_factory,
        paths=paths,
        provider_getter=lambda: state.provider,
        settings_getter=_settings_getter,
    )
    state.coordinator = coordinator
    if start_worker:
        coordinator.start()
    return state
