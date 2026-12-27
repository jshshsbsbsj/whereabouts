"""FastAPI application factory for WHEREABOUTS.

Wiring is deliberately defensive so the app always starts (and the
root endpoint always answers) even while sibling modules are still
being built:

- the API router (``app.api.routes``) is imported lazily; if it is
  missing or fails to import, the failure is logged and the app
  serves without it instead of crashing;
- the processing coordinator is started only if importable and
  constructible, and stopped on shutdown;
- the detection provider is created lazily on first use, so a
  missing model file never blocks startup (the model-status
  endpoint reports that state honestly instead).

The server is local-only: CORS allows just the Vite dev origins on
loopback, and the process binds ``127.0.0.1`` by default.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import APP_NAME, APP_VERSION, Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging, get_logger, log_event
from app.core.paths import DataPaths
from app.db.session import get_session_factory, init_db, session_scope

logger = get_logger(__name__)

CORS_ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"]
API_PREFIX = "/api/v1"

# Defaults mirrored from the settings contract; the persisted values
# (settings table via the settings service) override these at runtime.
_DEFAULT_USER_SETTINGS: dict[str, Any] = {
    "confidence_threshold": 0.35,
    "inference_size": 416,
    "model_variant": "nano",
    # On by default, but only active once the semantic model is
    # installed and ready (see _make_embedder_getter).
    "semantic_enabled": True,
    "theme": "light",
    "reduced_motion": False,
    "max_upload_mb": 25,
}


def _make_provider_getter(settings: Settings, paths: DataPaths) -> Callable[[], Any]:
    """Return a cached, lazily-constructing detection-provider getter."""
    cache: dict[str, Any] = {}

    def provider_getter() -> Any:
        if "provider" not in cache:
            if settings.provider == "fake":
                from app.vision.providers.fake import FakeProvider

                try:
                    cache["provider"] = FakeProvider()
                except TypeError:
                    cache["provider"] = FakeProvider(paths)
            else:
                from app.vision.providers.yolox import YoloxProvider

                variant = str(_make_settings_getter()().get("model_variant", "nano"))
                cache["provider"] = YoloxProvider(paths, variant)
        return cache["provider"]

    return provider_getter


def _make_settings_getter() -> Callable[[], dict[str, Any]]:
    """Return persisted user settings as a dict, with contract defaults.

    Uses the settings service when available; any failure falls back
    to defaults rather than breaking request handling.
    """

    def settings_getter() -> dict[str, Any]:
        merged = dict(_DEFAULT_USER_SETTINGS)
        try:
            from app.services import settings_service

            for name in ("get_settings_dict", "get_all_settings", "load_settings", "get_settings"):
                fn = getattr(settings_service, name, None)
                if not callable(fn):
                    continue
                try:
                    with session_scope() as session:
                        result = fn(session)
                except TypeError:
                    result = fn()
                if isinstance(result, dict):
                    merged.update(result)
                    break
                if result is not None and hasattr(result, "model_dump"):
                    merged.update(result.model_dump())
                    break
        except Exception as exc:  # service not built yet / DB not ready
            log_event(
                logger,
                logging.DEBUG,
                "settings_service_unavailable",
                error_type=type(exc).__name__,
            )
        return merged

    return settings_getter


def _make_embedder_getter(app: FastAPI) -> Callable[[], Any]:
    """Semantic embedder for ingest, gated on settings + model ready.

    Reads ``app.state.semantic_embedder`` on every call (so install /
    replacement takes effect without restart) and returns ``None``
    when ``semantic_enabled`` is off or the model is not installed —
    embedding then simply does not happen, exactly like v1.
    """

    def embedder_getter() -> Any:
        embedder = getattr(app.state, "semantic_embedder", None)
        if embedder is None:
            return None
        try:
            settings = app.state.settings_getter() or {}
        except Exception:
            settings = {}
        if isinstance(settings, dict) and not settings.get(
            "semantic_enabled", True
        ):
            return None
        health = getattr(embedder, "health", None)
        if callable(health):
            try:
                result = health()
            except Exception:
                return None
            state_value = (
                result.get("state") if isinstance(result, dict)
                else getattr(result, "state", None)
            )
            if state_value != "ready":
                return None
        return embedder

    return embedder_getter


def _start_coordinator(app: FastAPI) -> Any | None:
    """Construct and start the processing coordinator if available."""
    try:
        from app.processing.coordinator import ProcessingCoordinator
    except Exception as exc:
        log_event(
            logger,
            logging.WARNING,
            "coordinator_unavailable",
            error_type=type(exc).__name__,
        )
        return None
    try:
        coordinator = ProcessingCoordinator(
            session_factory=app.state.session_factory,
            paths=app.state.paths,
            provider_getter=app.state.provider_getter,
            settings_getter=app.state.settings_getter,
            embedder_getter=_make_embedder_getter(app),
        )
        coordinator.start()
    except Exception as exc:
        log_event(
            logger,
            logging.WARNING,
            "coordinator_start_failed",
            error_type=type(exc).__name__,
        )
        return None
    log_event(logger, logging.INFO, "coordinator_started")
    return coordinator


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app. Database/coordinator init runs in lifespan."""
    configure_logging()
    resolved = settings or get_settings()
    paths = DataPaths(resolved.data_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        paths.ensure()
        engine = init_db(paths)
        app.state.settings = resolved
        app.state.paths = paths
        app.state.engine = engine
        app.state.session_factory = get_session_factory()
        app.state.provider_getter = _make_provider_getter(resolved, paths)
        app.state.settings_getter = _make_settings_getter()
        # Semantic embedder (V2): construction never downloads or
        # loads weights; health() reports not_installed until the
        # explicit POST /semantic/install.
        try:
            from app.vision.semantic import SemanticEmbedder

            app.state.semantic_embedder = SemanticEmbedder(paths)
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "semantic_embedder_unavailable",
                error_type=type(exc).__name__,
            )
            app.state.semantic_embedder = None
        app.state.coordinator = _start_coordinator(app)
        log_event(
            logger,
            logging.INFO,
            "startup",
            provider=resolved.provider,
            host=resolved.host,
            port=resolved.port,
            coordinator=app.state.coordinator is not None,
        )
        try:
            yield
        finally:
            coordinator = getattr(app.state, "coordinator", None)
            if coordinator is not None:
                try:
                    coordinator.stop()
                except Exception as exc:
                    log_event(
                        logger,
                        logging.WARNING,
                        "coordinator_stop_failed",
                        error_type=type(exc).__name__,
                    )
            log_event(logger, logging.INFO, "shutdown")

    app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=lifespan)
    # Available pre-lifespan too, for tooling/tests that inspect state.
    app.state.settings = resolved
    app.state.paths = paths
    app.state.coordinator = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)

    @app.get("/")
    async def root() -> dict[str, Any]:
        return {
            "name": APP_NAME,
            "version": APP_VERSION,
            "api": API_PREFIX,
            "local_only": True,
            "docs": "/docs",
        }

    try:
        from app.api.routes import router

        app.include_router(router, prefix=API_PREFIX)
        log_event(logger, logging.INFO, "api_router_mounted", prefix=API_PREFIX)
    except Exception as exc:
        # Routes are built by a sibling batch; never block startup.
        log_event(
            logger,
            logging.WARNING,
            "api_router_unavailable",
            error_type=type(exc).__name__,
        )

    return app


app = create_app()


if __name__ == "__main__":  # pragma: no cover - manual run helper
    import uvicorn

    _settings = get_settings()
    uvicorn.run(app, host=_settings.host, port=_settings.port)
