"""API routes — every endpoint in docs/API.md.

Mounting: ``app.main`` includes this router with
``prefix="/api/v1"``, so route paths here are prefix-free
(``/health``, ``/scenes``, ...).  Do not add a second prefix.

State contract — ``get_state(request)`` reads, in order:

1. ``request.app.state.whereabouts`` — a pre-built
   :class:`app.services.AppState` (e.g. from ``build_state(config)``),
   refreshed from the individual attributes below when they change
   (main sets them in lifespan, after router inclusion).
2. Individual attributes set by main's lifespan:
   ``settings`` (process config), ``paths``, ``engine``,
   ``session_factory``, ``provider_getter`` (or ``provider``),
   ``settings_getter``, ``coordinator``.
3. If neither is present (router used standalone), state is built
   lazily via ``build_state()`` on first request and cached.

Handlers are thin: parse/validate transport input, delegate to the
service layer, return contract-shaped dicts.  Structured errors are
raised as ``ApiError`` and formatted by main's error handlers.
No absolute paths ever leave this module.
"""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import text

from ..services import AppState, api_error, build_state, get_categories, open_session
from ..services import backup_service, compare_service, places_service
from ..services import scene_service, search_service
from ..services import settings_service
from . import schemas

__all__ = ["router", "get_state", "build_state"]

router = APIRouter(tags=["whereabouts"])

_MAX_BACKUP_BYTES = 512 * 1024 * 1024


# ---------------------------------------------------------------------------
# State adaptation
# ---------------------------------------------------------------------------

def get_state(request: Request) -> AppState:
    """Resolve the AppState for this request (see module docstring)."""
    app_state = request.app.state
    existing = getattr(app_state, "whereabouts", None)

    config = getattr(app_state, "settings", None)
    paths = getattr(app_state, "paths", None)
    session_factory = getattr(app_state, "session_factory", None)
    coordinator = getattr(app_state, "coordinator", None)

    if existing is not None and (
        session_factory is None or existing.session_factory is session_factory
    ):
        # Keep the cached bundle in sync with lifespan-set attributes.
        if config is not None:
            existing.config = config
        if paths is not None:
            existing.paths = paths
        if coordinator is not None:
            existing.coordinator = coordinator
        getter = getattr(app_state, "provider_getter", None)
        if getter is not None and existing._provider_override is None:
            existing.provider_getter = getter
        _sync_semantic(app_state, existing)
        return existing

    if session_factory is not None and paths is not None:
        state = AppState(
            config=config,
            paths=paths,
            engine=getattr(app_state, "engine", None),
            session_factory=session_factory,
            coordinator=coordinator,
            provider_getter=getattr(app_state, "provider_getter", None),
            settings_getter=getattr(app_state, "settings_getter", None),
            version=str(getattr(config, "version", "0.2.0") or "0.2.0"),
        )
        direct_provider = getattr(app_state, "provider", None)
        if direct_provider is not None:
            state.provider = direct_provider
        _sync_semantic(app_state, state)
        app_state.whereabouts = state
        return state

    # Standalone router (no lifespan state): build lazily, cache, and
    # mirror individual attributes for any other consumer.
    state = build_state(config)
    _sync_semantic(app_state, state)
    # build_state's coordinator has no embedder hook; wire the gated
    # getter here so standalone-router ingest embeds like main's.
    if state.coordinator is not None:
        state.coordinator.embedder_getter = _gated_embedder_getter(state)
    app_state.whereabouts = state
    app_state.settings = state.config
    app_state.paths = state.paths
    app_state.engine = state.engine
    app_state.session_factory = state.session_factory
    app_state.provider_getter = state.provider_getter
    app_state.settings_getter = state.settings_getter
    app_state.coordinator = state.coordinator
    return state


def _sync_semantic(app_state: Any, state: AppState) -> None:
    """Mirror the semantic embedder from app.state onto AppState.

    Main constructs ``SemanticEmbedder`` in lifespan; when the router
    runs standalone (no lifespan), construct one lazily here —
    construction never downloads or loads weights.  An embedder set
    directly on app.state (install flow, tests) always wins.
    """
    embedder = getattr(app_state, "semantic_embedder", None)
    if embedder is None and not hasattr(app_state, "semantic_embedder"):
        try:
            from ..vision.semantic import SemanticEmbedder

            embedder = SemanticEmbedder(state.paths)
            app_state.semantic_embedder = embedder
        except Exception:
            embedder = None
    state.semantic_embedder = embedder  # type: ignore[attr-defined]


def _gated_embedder_getter(state: AppState):
    """Embedder for ingest: only when enabled in settings + ready."""
    def getter() -> Any:
        return settings_service.semantic_active(state)

    return getter


def _sync_app_state(request: Request, state: AppState) -> None:
    """Mirror mutable state (provider/coordinator) back onto app.state."""
    try:
        request.app.state.whereabouts = state
        if state.coordinator is not None:
            request.app.state.coordinator = state.coordinator
        provider = state._provider_override or state._provider
        if provider is not None:
            request.app.state.provider = provider
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Provider helpers
# ---------------------------------------------------------------------------

def _provider_status(state: AppState) -> dict[str, Any]:
    provider = None
    try:
        provider = state.provider
    except Exception:
        provider = None
    if provider is None:
        return {
            "provider_id": str(getattr(state.config, "provider", "yolox") or "yolox"),
            "name": "YOLOX",
            "state": "error",
            "detail": "Detection provider is unavailable.",
            "download_size_mb": None,
            "license": None,
        }
    health = None
    try:
        health = provider.health()
    except Exception:
        health = None
    if health is None:
        return {
            "provider_id": str(getattr(provider, "provider_id", "yolox")),
            "name": str(getattr(provider, "name", "YOLOX")),
            "state": "error",
            "detail": "Model status could not be determined.",
            "download_size_mb": None,
            "license": getattr(provider, "license", None),
        }
    if isinstance(health, dict):
        data = dict(health)
    elif hasattr(health, "to_dict"):
        data = dict(health.to_dict())
    else:
        data = {
            "provider_id": getattr(health, "provider_id", None),
            "name": getattr(health, "name", None),
            "state": getattr(health, "state", None),
            "detail": getattr(health, "detail", ""),
            "download_size_mb": getattr(health, "download_size_mb", None),
            "license": getattr(health, "license", None),
        }
    state_value = str(data.get("state") or "error")
    if state_value not in ("ready", "not_installed", "loading", "error"):
        state_value = "error"
    return {
        "provider_id": str(data.get("provider_id")
                           or getattr(provider, "provider_id", "yolox")),
        "name": str(data.get("name") or getattr(provider, "name", "YOLOX")),
        "state": state_value,
        "detail": str(data.get("detail") or ""),
        "download_size_mb": data.get("download_size_mb"),
        "license": data.get("license") or getattr(provider, "license", None),
        "variant": _selected_variant(state, provider),
        "variants": _variant_options(state),
    }


async def _read_upload(file: UploadFile, max_bytes: int, code: str) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise api_error(
                413, code,
                f"Uploaded file exceeds the {max_bytes // (1024 * 1024)} MB limit.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _selected_variant(state: AppState, provider: Any = None) -> str:
    variant = getattr(provider, "variant", None)
    if variant in ("nano", "tiny", "small"):
        return str(variant)
    try:
        variant = settings_service.get_settings_dict(state).get("model_variant")
    except Exception:
        variant = None
    return str(variant) if variant in ("nano", "tiny", "small") else "nano"


def _variant_options(state: AppState) -> list[dict[str, Any]]:
    try:
        from ..vision.registry import variant_options

        return variant_options(state.paths)
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Health / system / model
# ---------------------------------------------------------------------------

@router.get("/health", response_model=schemas.HealthResponse)
def health(request: Request) -> dict[str, Any]:
    state = get_state(request)
    try:
        with open_session(state) as session:
            session.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "error"
    try:
        root = Path(state.paths.root)
        storage = "ok" if root.is_dir() and (root / "library").is_dir() else "error"
    except Exception:
        storage = "error"
    model = _provider_status(state)
    return {
        "status": "ok",  # process is up; db/storage fields carry degradation
        "version": state.version,
        "database": database,
        "storage": storage,
        "model": {
            "provider": model["provider_id"],
            "state": model["state"],
            "name": model["name"],
        },
    }


@router.get("/system/info", response_model=schemas.SystemInfoResponse)
def system_info(request: Request) -> dict[str, Any]:
    state = get_state(request)
    categories: list[str] = []
    try:
        provider = state.provider
        if provider is not None and hasattr(provider, "supported_categories"):
            categories = [str(c) for c in provider.supported_categories()]
    except Exception:
        categories = []
    if not categories:
        categories = get_categories()
    try:
        data_dir_name = Path(state.paths.root).name or "data"
    except Exception:
        data_dir_name = "data"
    return {
        "version": state.version,
        "supported_formats": ["jpeg", "png", "webp"],
        "local_only": True,
        "data_dir_name": data_dir_name,
        "categories": categories,
    }


@router.get("/model/status", response_model=schemas.ModelStatusResponse)
def model_status(request: Request) -> dict[str, Any]:
    return _provider_status(get_state(request))


@router.post("/model/install", response_model=schemas.ModelStatusResponse)
def model_install(request: Request) -> dict[str, Any]:
    """Explicit user action: download + verify model weights."""
    state = get_state(request)
    provider = None
    try:
        provider = state.provider
    except Exception:
        provider = None
    if provider is None:
        raise api_error(503, "model_download_failed",
                        "Detection provider is unavailable.")
    install = None
    for name in ("install", "download", "download_model", "ensure_model"):
        candidate = getattr(provider, name, None)
        if callable(candidate):
            install = candidate
            break
    if install is None:
        status = _provider_status(state)
        if status["state"] == "ready":
            return status
        raise api_error(
            503, "model_download_failed",
            "This provider does not support model installation.",
        )
    try:
        # Install the persisted variant when the provider accepts one.
        variant = settings_service.get_settings_dict(state).get("model_variant")
        try:
            install(variant)
        except TypeError:
            install()
    except Exception as exc:
        if getattr(exc, "code", None) == "model_download_failed":
            raise
        raise api_error(
            503, "model_download_failed",
            "Model download failed. Check your connection and try again.",
        ) from None
    _sync_app_state(request, state)
    return _provider_status(state)


# ---------------------------------------------------------------------------
# Scenes
# ---------------------------------------------------------------------------

_VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov"}
_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
_MAX_VIDEO_BYTES = 200 * 1024 * 1024


def _sniff_video_ext(head: bytes) -> str | None:
    """Container sniff for extension-less uploads (ftyp / EBML)."""
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return ".mp4"
    if head[:4] == b"\x1a\x45\xdf\xa3":  # EBML (webm/matroska)
        return ".webm"
    return None


@router.post("/scenes", status_code=202, response_model=schemas.SceneDetail)
async def create_scene(
    request: Request,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    note: str | None = Form(default=None),
    tags: str | None = Form(default=None),
    captured_at: str | None = Form(default=None),
    place_id: str | None = Form(default=None),
) -> dict[str, Any]:
    """Create a scene from an image or video upload (V2).

    Routing is by extension, confirmed by content validation: video
    extensions stream to ``cache/staging-<id>.<ext>`` (200 MB cap
    enforced while writing, SHA-256 computed on the fly) and must
    pass ``validate_video``; image extensions go through the image
    decoder.  A mismatched file (e.g. a JPEG named .mp4) is rejected
    by the validator for its claimed type.  Unknown/missing
    extensions are sniffed for video containers, else treated as
    images (and rejected by the decoder if they are neither).
    """
    state = get_state(request)
    ext = Path(file.filename or "").suffix.lower()
    first = await file.read(1024 * 1024)
    if ext not in _VIDEO_EXTENSIONS and ext not in _IMAGE_EXTENSIONS:
        ext = _sniff_video_ext(first) or ext

    if ext in _VIDEO_EXTENSIONS:
        state.paths.ensure()
        staged = state.paths.cache / f"staging-{uuid.uuid4()}{ext}"
        digest = hashlib.sha256()
        total = 0
        try:
            with staged.open("wb") as out:
                chunk = first
                while chunk:
                    total += len(chunk)
                    if total > _MAX_VIDEO_BYTES:
                        raise api_error(
                            413, "video_too_large",
                            "Video exceeds the 200 MB limit.",
                        )
                    digest.update(chunk)
                    out.write(chunk)
                    chunk = await file.read(1024 * 1024)
        except Exception:
            staged.unlink(missing_ok=True)
            raise
        return scene_service.create_video_scene(
            state, staged, ext, title=title, note=note, tags=tags,
            captured_at=captured_at, place_id=place_id,
            content_sha256=digest.hexdigest(),
        )

    max_mb = int(settings_service.get_settings_dict(state).get("max_upload_mb", 25))
    max_bytes = max_mb * 1024 * 1024
    chunks = [first]
    total = len(first)
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise api_error(
                413, "image_too_large",
                f"Uploaded file exceeds the {max_mb} MB limit.",
            )
        chunks.append(chunk)
    return scene_service.create_scene(
        state, b"".join(chunks), title=title, note=note, tags=tags,
        captured_at=captured_at, filename=file.filename, place_id=place_id,
    )


@router.get("/scenes", response_model=schemas.SceneListResponse)
def list_scenes(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    q: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    status: str | None = Query(default=None),
    sort: str = Query(default="recent"),
    place_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return scene_service.list_scenes(
        get_state(request), limit=limit, offset=offset, q=q, tag=tag,
        status=status, sort=sort, place_id=place_id,
    )


@router.get("/scenes/{scene_id}", response_model=schemas.SceneDetail)
def get_scene(request: Request, scene_id: str) -> dict[str, Any]:
    return scene_service.get_scene(get_state(request), scene_id)


@router.patch("/scenes/{scene_id}", response_model=schemas.SceneDetail)
def patch_scene(
    request: Request, scene_id: str, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    return scene_service.patch_scene(get_state(request), scene_id, payload)


@router.delete("/scenes/{scene_id}", response_model=schemas.DeletedResponse)
def delete_scene(request: Request, scene_id: str) -> dict[str, Any]:
    return scene_service.delete_scene(get_state(request), scene_id)


@router.post(
    "/scenes/{scene_id}/retry", status_code=202,
    response_model=schemas.SceneDetail,
)
def retry_scene(request: Request, scene_id: str) -> dict[str, Any]:
    return scene_service.retry_scene(get_state(request), scene_id)


@router.get("/scenes/{scene_id}/image")
def scene_image(
    request: Request,
    scene_id: str,
    variant: str = Query(default="normalized"),
) -> FileResponse:
    path = scene_service.scene_file_path(get_state(request), scene_id, variant)
    return FileResponse(path, media_type="image/jpeg",
                        filename=f"{scene_id}-{variant}.jpg")


@router.get("/scenes/{scene_id}/thumbnail")
def scene_thumbnail(request: Request, scene_id: str) -> FileResponse:
    path = scene_service.scene_file_path(get_state(request), scene_id, "thumbnail")
    return FileResponse(path, media_type="image/jpeg",
                        filename=f"{scene_id}-thumbnail.jpg")


@router.get("/scenes/{scene_id}/video")
def scene_video(request: Request, scene_id: str) -> FileResponse:
    path, media_type = scene_service.scene_video_path(
        get_state(request), scene_id
    )
    # Starlette FileResponse honours Range requests, so the browser
    # video player can seek without downloading the whole file.
    return FileResponse(path, media_type=media_type, filename=path.name)


@router.get("/scenes/{scene_id}/frame")
def scene_frame(
    request: Request,
    scene_id: str,
    timestamp_ms: int = Query(default=0, ge=0),
) -> FileResponse:
    path = scene_service.scene_frame_path(
        get_state(request), scene_id, timestamp_ms
    )
    return FileResponse(path, media_type="image/jpeg", filename=path.name)


@router.patch("/detections/{detection_id}", response_model=schemas.DetectionOut)
def patch_detection(
    request: Request, detection_id: str, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    return scene_service.patch_detection(get_state(request), detection_id, payload)


# ---------------------------------------------------------------------------
# Search / compare / insights
# ---------------------------------------------------------------------------

@router.get("/search", response_model=schemas.SearchResponse)
def search(
    request: Request,
    q: str = Query(...),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    min_confidence: float | None = Query(default=None, ge=0.0, le=1.0),
    tag: str | None = Query(default=None),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
) -> dict[str, Any]:
    return search_service.search(
        get_state(request), q, limit=limit, offset=offset,
        min_confidence=min_confidence, tag=tag,
        date_from=date_from, date_to=date_to,
    )


@router.post("/compare", response_model=schemas.CompareResponse)
def compare(request: Request, payload: schemas.CompareRequest) -> dict[str, Any]:
    return compare_service.compare_scenes(
        get_state(request), payload.scene_a_id, payload.scene_b_id
    )


@router.get("/insights/summary", response_model=schemas.InsightsResponse)
def insights(request: Request) -> dict[str, Any]:
    return scene_service.insights_summary(get_state(request))


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

@router.get("/settings", response_model=schemas.SettingsOut)
def get_settings(request: Request) -> dict[str, Any]:
    return settings_service.get_settings_dict(get_state(request))


@router.patch("/settings", response_model=schemas.SettingsOut)
def patch_settings(
    request: Request, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    state = get_state(request)
    result = settings_service.update_settings(state, payload)
    _sync_app_state(request, state)
    return result


# ---------------------------------------------------------------------------
# Backup / storage / data lifecycle
# ---------------------------------------------------------------------------

@router.post("/backup/export", response_model=schemas.BackupExportResponse)
def backup_export(request: Request) -> dict[str, Any]:
    return backup_service.export_backup(get_state(request))


@router.get("/backup/download/{filename}")
def backup_download(request: Request, filename: str) -> FileResponse:
    path = backup_service.backup_file_path(get_state(request), filename)
    return FileResponse(path, media_type="application/zip", filename=path.name)


@router.post("/backup/restore", response_model=schemas.BackupRestoreResponse)
async def backup_restore(
    request: Request, file: UploadFile = File(...)
) -> dict[str, Any]:
    state = get_state(request)
    data = await _read_upload(file, _MAX_BACKUP_BYTES, "backup_too_large")
    result = backup_service.restore_backup(state, data)
    _sync_app_state(request, state)
    return result


@router.post("/storage/cleanup-cache", response_model=schemas.CleanupResponse)
def cleanup_cache(request: Request) -> dict[str, Any]:
    return scene_service.cleanup_cache(get_state(request))


@router.delete("/data/all", response_model=schemas.DeletedResponse)
def delete_all_data(
    request: Request, payload: schemas.DeleteAllRequest = Body(...)
) -> dict[str, Any]:
    if payload.confirm != "DELETE":
        raise api_error(
            422, "confirmation_required",
            "Send {\"confirm\": \"DELETE\"} to delete all data.",
        )
    return scene_service.delete_all_data(get_state(request))


# ---------------------------------------------------------------------------
# Places (V2)
# ---------------------------------------------------------------------------

def _place_error(exc: ValueError) -> Exception:
    """Map places_service ValueErrors: duplicate -> 409, else 422."""
    message = str(exc) or "Invalid place."
    if "already exists" in message:
        return api_error(409, "place_already_exists", message)
    return api_error(422, "validation_error", message)


def _place_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise api_error(422, "validation_error", "Place must be an object.")
    unknown = set(payload) - {"name", "icon", "color"}
    if unknown:
        raise api_error(
            422, "validation_error",
            f"Unknown place fields: {', '.join(sorted(unknown))}.",
        )
    return payload


@router.get("/places", response_model=schemas.PlaceListResponse)
def list_places(request: Request) -> dict[str, Any]:
    state = get_state(request)
    with open_session(state) as session:
        return {"items": places_service.list_places(session)}


@router.post("/places", status_code=201, response_model=schemas.PlaceOut)
def create_place(
    request: Request, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    state = get_state(request)
    data = _place_payload(payload)
    try:
        with open_session(state) as session:
            return places_service.create_place(
                session, data.get("name"),
                icon=data.get("icon"), color=data.get("color"),
            )
    except ValueError as exc:
        raise _place_error(exc) from None


@router.get("/places/{place_id}", response_model=schemas.PlaceDetailResponse)
def get_place(request: Request, place_id: str) -> dict[str, Any]:
    state = get_state(request)
    with open_session(state) as session:
        detail = places_service.place_detail(session, place_id)
    if detail is None:
        raise api_error(404, "place_not_found", "Place not found.")
    return detail


@router.patch("/places/{place_id}", response_model=schemas.PlaceOut)
def patch_place(
    request: Request, place_id: str, payload: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    state = get_state(request)
    data = _place_payload(payload)
    kwargs = {k: data[k] for k in ("name", "icon", "color") if k in data}
    try:
        with open_session(state) as session:
            updated = places_service.update_place(session, place_id, **kwargs)
    except ValueError as exc:
        raise _place_error(exc) from None
    if updated is None:
        raise api_error(404, "place_not_found", "Place not found.")
    return updated


@router.delete("/places/{place_id}", response_model=schemas.DeletedResponse)
def delete_place(request: Request, place_id: str) -> dict[str, Any]:
    state = get_state(request)
    with open_session(state) as session:
        deleted = places_service.delete_place(session, place_id)
    if not deleted:
        raise api_error(404, "place_not_found", "Place not found.")
    return {"deleted": True}


# ---------------------------------------------------------------------------
# Semantic model (V2)
# ---------------------------------------------------------------------------

def _semantic_status(state: AppState) -> dict[str, Any]:
    embedder = settings_service.resolve_embedder(state)
    if embedder is None:
        return {
            "state": "error",
            "model_id": "clip-vit-base-patch32-quantized",
            "name": "CLIP ViT-B/32 (quantized ONNX)",
            "license": "MIT",
            "download_size_mb": 155.0,
            "detail": "Semantic embedder is unavailable.",
        }
    try:
        health = embedder.health()
    except Exception:
        health = None
    if not isinstance(health, dict):
        health = {
            "state": getattr(health, "state", "error"),
            "model_id": getattr(embedder, "model_id", "semantic"),
            "name": getattr(embedder, "name", "Semantic model"),
            "license": getattr(embedder, "license", None) or "MIT",
            "download_size_mb": getattr(embedder, "download_size_mb", 155.0),
            "detail": getattr(health, "detail", "") or "",
        }
    state_value = str(health.get("state") or "error")
    if state_value not in ("ready", "not_installed", "error"):
        state_value = "error"
    return {
        "state": state_value,
        "model_id": str(health.get("model_id") or "semantic"),
        "name": str(health.get("name") or "Semantic model"),
        "license": str(health.get("license") or "MIT"),
        "download_size_mb": float(health.get("download_size_mb") or 155.0),
        "detail": str(health.get("detail") or ""),
    }


@router.get("/semantic/status", response_model=schemas.SemanticStatusResponse)
def semantic_status(request: Request) -> dict[str, Any]:
    return _semantic_status(get_state(request))


@router.post("/semantic/install", response_model=schemas.SemanticStatusResponse)
def semantic_install(request: Request) -> dict[str, Any]:
    """Explicit user action: download + checksum-verify CLIP weights."""
    state = get_state(request)
    embedder = settings_service.resolve_embedder(state)
    if embedder is None or not callable(getattr(embedder, "install", None)):
        raise api_error(
            503, "semantic_download_failed",
            "Semantic model installation is unavailable.",
        )
    try:
        embedder.install()
    except Exception:
        raise api_error(
            503, "semantic_download_failed",
            "Semantic model download failed. Check your connection "
            "and try again.",
        ) from None
    return _semantic_status(state)


@router.post(
    "/semantic/backfill", response_model=schemas.SemanticBackfillResponse
)
def semantic_backfill(request: Request) -> dict[str, Any]:
    """Embed existing completed scenes missing embeddings (bounded)."""
    return scene_service.backfill_embeddings(get_state(request))
