"""Video scene processing (V2, A3): keyframes -> per-frame detection.

``process_video_scene`` is the video counterpart of the coordinator's
image path and is called by ``app.processing.coordinator`` after it has
claimed the scene/job (status ``processing`` / job ``running``); it may
also be called standalone, in which case it simply finalizes the scene
(and any pending/running job) itself.  It never raises for expected
failures: it returns the final scene status string
(``"completed"`` | ``"failed"`` | ``"skipped"``) and persists the
honest error code, mirroring the image path.

File layout (see ``app.imaging.video`` module docstring for the full
upload-route proposal)::

    library/<scene_id>.mp4|.webm|.mov  original video (video_relpath)
    library/<scene_id>.jpg             poster = normalized_relpath
    thumbnails/<scene_id>.jpg          poster thumbnail
    annotated/<scene_id>.jpg           poster + that frame's boxes
    cache/frames/<scene_id>/<ts>.jpg   extracted keyframes

Semantics, mirroring the image path:

- Probe + extract keyframes + poster/thumbnail happen first, so a
  video still shows a poster even when the model is not installed.
- Provider missing / ``not_installed`` -> ``failed`` with
  ``processing_error_code="model_not_installed"``; the video, frames
  and poster are preserved for a later retry and no detections are
  fabricated or deleted.
- Detections are replaced only after *every* frame was detected
  successfully; a failed retry preserves previous results.
- Each detection row carries ``frame_timestamp_ms`` (schema v2).
  ``inference_ms`` is the summed detector time across frames.

Schema-v2 tolerance: this module codes against the A2 fields
(``scenes.media_type/duration_ms/video_relpath/frame_count``,
``detections.frame_timestamp_ms/embedding/source``) but guards every
access with a column-presence check, so it also runs against a v1
schema (fields are then simply not persisted).

Embedder hook: ``embedder`` may be ``None``, a callable
``embedder(pil_image) -> array-like``, or an object with
``embed_image(pil_image)`` (A1's SemanticEmbedder protocol).  When
given, per-detection crop embeddings are stored in
``detections.embedding`` (float32 little-endian) if that column
exists.  Embedding is best-effort: failures never fail the scene.
Whole-scene embeddings (``scene_embeddings``) are coordinator/A1
integration and are not written here.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

__all__ = ["process_video_scene", "frames_dir_relpath"]

_SCENE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_VIDEO_EXTENSIONS = (".mp4", ".webm", ".mov")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def frames_dir_relpath(scene_id: str) -> str:
    """Relative keyframe directory for a scene (API/coordinator use)."""
    return f"cache/frames/{scene_id}"


def _has_column(model: Any, name: str) -> bool:
    try:
        return name in model.__table__.columns
    except Exception:
        return hasattr(model, name)


def _set_if_column(obj: Any, model: Any, name: str, value: Any) -> None:
    if _has_column(model, name):
        setattr(obj, name, value)


def _resolve(paths: Any, relpath: str) -> Path | None:
    """Resolve a stored relpath inside the data root, or None."""
    if paths is None:
        return None
    safe_join = getattr(paths, "safe_join", None)
    if callable(safe_join):
        try:
            return Path(safe_join(relpath))
        except Exception:
            return None
    root = getattr(paths, "root", paths)
    try:
        from app.core.paths import safe_join as _safe_join

        return _safe_join(Path(root), relpath)
    except Exception:
        return None


def _session(session_factory: Any):
    if session_factory is None:
        from app.db.session import get_session_factory

        session_factory = get_session_factory()
    return session_factory()


def process_video_scene(
    session_factory: Any,
    paths: Any,
    scene_id: str,
    provider: Any,
    confidence: float = 0.35,
    inference_size: int = 416,
    embedder: Any = None,
) -> str:
    """Process one video scene end to end; returns final status.

    ``provider`` may be ``None`` (model not configured/installed) — see
    module docstring.  ``embedder`` is the optional semantic hook.
    """
    scene_id = str(scene_id)
    started = time.perf_counter()
    try:
        return _process(
            session_factory, paths, scene_id, provider,
            float(confidence), int(inference_size), embedder, started,
        )
    except Exception as exc:  # never leak into the worker loop
        code = _error_code_for(exc)
        logger.warning(
            "video_processing_failed scene_id=%s code=%s error_type=%s",
            scene_id, code, type(exc).__name__,
        )
        _save_failure(session_factory, scene_id, code,
                      (time.perf_counter() - started) * 1000.0)
        return "failed"


def _process(session_factory, paths, scene_id, provider,
             confidence, inference_size, embedder, started) -> str:
    from app.db.models import Scene
    from app.imaging.video import extract_keyframes, probe_video, select_poster_frame

    if not _SCENE_ID_RE.match(scene_id):
        raise _VideoFailed("video_invalid", "Invalid scene id.")

    # -- load scene + locate the stored video --------------------------
    with _session(session_factory) as session:
        scene = session.get(Scene, scene_id)
        if scene is None or scene.status == "skipped":
            return "skipped"
        video_relpath = getattr(scene, "video_relpath", None) \
            if _has_column(Scene, "video_relpath") else None

    video_path = _locate_video(paths, scene_id, video_relpath)
    if video_path is None:
        raise _VideoFailed("video_missing", "Scene video file is missing.")

    # -- probe + extract + poster (before provider check, see docstring)
    info = probe_video(video_path)  # ApiError codes propagate as-is
    frames_dir = _resolve(paths, frames_dir_relpath(scene_id))
    if frames_dir is None:
        raise _VideoFailed("video_invalid", "Frame cache path is not allowed.")
    frames = extract_keyframes(video_path, frames_dir)
    poster = select_poster_frame(frames, info["duration_ms"])
    if poster is None:  # extract_keyframes raises first; defensive
        raise _VideoFailed("video_invalid", "No frames could be extracted.")
    poster_ts, poster_path = poster
    poster_rel, thumb_rel = _save_poster(paths, scene_id, poster_path)

    _save_probe_results(
        session_factory, scene_id, info=info, frame_count=len(frames),
        poster_rel=poster_rel, thumb_rel=thumb_rel,
    )

    # -- provider gate (honest failure, poster/frames preserved) -------
    if provider is None or _health_state(provider) == "not_installed":
        _save_failure(
            session_factory, scene_id, "model_not_installed",
            (time.perf_counter() - started) * 1000.0,
        )
        return "failed"

    # -- detect every frame; collect before replacing anything ---------
    from PIL import Image

    per_frame: list[tuple[int, list]] = []
    poster_detections: list = []
    poster_image = None
    inference_ms = 0.0
    for ts_ms, frame_path in frames:
        with Image.open(frame_path) as img:
            image = img.convert("RGB").copy()
        detect_started = time.perf_counter()
        raw = provider.detect(image, confidence, inference_size)
        inference_ms += (time.perf_counter() - detect_started) * 1000.0
        detections = _validate(raw, confidence)
        per_frame.append((ts_ms, detections))
        if ts_ms == poster_ts:
            poster_detections = detections
            poster_image = image

    embeddings = _embed_detections(embedder, frames, per_frame) \
        if embedder is not None else {}
    annotated_rel = _render_annotated_poster(
        paths, scene_id, poster_image, poster_detections
    ) if poster_image is not None else None

    _save_success(
        session_factory, scene_id,
        provider=provider,
        per_frame=per_frame,
        embeddings=embeddings,
        annotated_rel=annotated_rel,
        inference_ms=inference_ms,
        duration_ms=(time.perf_counter() - started) * 1000.0,
    )
    return "completed"


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

def _locate_video(paths: Any, scene_id: str, video_relpath: Any) -> Path | None:
    candidates: list[str] = []
    if video_relpath:
        candidates.append(str(video_relpath))
    candidates += [f"library/{scene_id}{ext}" for ext in _VIDEO_EXTENSIONS]
    for relpath in candidates:
        resolved = _resolve(paths, relpath)
        if resolved is not None and resolved.is_file():
            return resolved
    return None


def _save_poster(paths: Any, scene_id: str, poster_path: Path) -> tuple[str | None, str | None]:
    """Write normalized poster + thumbnail from the poster keyframe."""
    from PIL import Image

    from app.imaging.thumbnails import make_thumbnail, save_jpeg

    poster_rel = f"library/{scene_id}.jpg"
    thumb_rel = f"thumbnails/{scene_id}.jpg"
    poster_dest = _resolve(paths, poster_rel)
    thumb_dest = _resolve(paths, thumb_rel)
    with Image.open(poster_path) as img:
        image = img.convert("RGB").copy()
    if poster_dest is not None:
        save_jpeg(image, poster_dest, quality=90)
    else:
        poster_rel = None
    if thumb_dest is not None:
        make_thumbnail(image, thumb_dest, max_px=480)
    else:
        thumb_rel = None
    return poster_rel, thumb_rel


def _render_annotated_poster(paths, scene_id, image, detections) -> str | None:
    """Annotated poster; failure never fails the scene (image parity)."""
    if not detections:
        return None
    try:
        from app.imaging.thumbnails import save_jpeg
        from app.vision.annotations import render_annotated

        relpath = f"annotated/{scene_id}.jpg"
        dest = _resolve(paths, relpath)
        if dest is None:
            return None
        save_jpeg(render_annotated(image, detections), dest)
        return relpath
    except Exception:
        logger.exception("video_annotated_render_failed scene_id=%s", scene_id)
        return None


# ---------------------------------------------------------------------------
# Embeddings (optional hook, best-effort)
# ---------------------------------------------------------------------------

def _embed_detections(embedder: Any, frames, per_frame) -> dict[tuple[int, int], bytes]:
    """Crop embeddings keyed by (frame_timestamp_ms, detection index).

    Returns float32-LE bytes ready for ``detections.embedding``.
    Any failure (embedder error, numpy missing, bad shape) yields a
    missing entry, never an exception.
    """
    embed = getattr(embedder, "embed_image", None)
    if not callable(embed):
        embed = embedder if callable(embedder) else None
    if embed is None:
        return {}
    try:
        import numpy as np
        from PIL import Image
    except Exception:
        return {}

    frame_paths = dict(frames)
    result: dict[tuple[int, int], bytes] = {}
    for ts_ms, detections in per_frame:
        if not detections or ts_ms not in frame_paths:
            continue
        try:
            with Image.open(frame_paths[ts_ms]) as img:
                image = img.convert("RGB").copy()
        except Exception:
            continue
        width, height = image.size
        for index, det in enumerate(detections):
            try:
                box = (
                    max(0, int(det.x1 * width)), max(0, int(det.y1 * height)),
                    min(width, int(det.x2 * width)), min(height, int(det.y2 * height)),
                )
                if box[2] <= box[0] or box[3] <= box[1]:
                    continue
                vector = np.asarray(embed(image.crop(box)), dtype="<f4").ravel()
                if vector.size == 0 or not np.all(np.isfinite(vector)):
                    continue
                result[(ts_ms, index)] = vector.tobytes()
            except Exception:
                logger.exception("video_embedding_failed ts_ms=%d", ts_ms)
    return result


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def _save_probe_results(session_factory, scene_id, *, info, frame_count,
                        poster_rel, thumb_rel) -> None:
    """Persist probe/poster facts even if detection later fails."""
    from app.db.models import Scene

    with _session(session_factory) as session:
        scene = session.get(Scene, scene_id)
        if scene is None:
            return
        _set_if_column(scene, Scene, "media_type", "video")
        _set_if_column(scene, Scene, "duration_ms", int(info["duration_ms"]))
        _set_if_column(scene, Scene, "frame_count", int(frame_count))
        scene.width = int(info["width"])
        scene.height = int(info["height"])
        if poster_rel:
            scene.normalized_relpath = poster_rel
        if thumb_rel:
            scene.thumbnail_relpath = thumb_rel
        scene.updated_at = _utcnow()
        session.commit()


def _save_success(session_factory, scene_id, *, provider, per_frame,
                  embeddings, annotated_rel, inference_ms, duration_ms) -> None:
    from app.db.models import Detection, ProcessingJob, Scene

    with _session(session_factory) as session:
        scene = session.get(Scene, scene_id)
        if scene is None:
            return  # deleted mid-processing; nothing to save into
        # Replace detections only now, after every frame succeeded.
        session.query(Detection).filter(
            Detection.scene_id == scene_id
        ).delete(synchronize_session=False)
        for ts_ms, detections in per_frame:
            for index, det in enumerate(detections):
                row = Detection(
                    id=str(uuid.uuid4()),
                    scene_id=scene_id,
                    class_id=int(getattr(det, "class_id", -1) or 0),
                    class_label=str(det.label),
                    display_label=str(det.label),
                    confidence=float(det.confidence),
                    x1=float(det.x1), y1=float(det.y1),
                    x2=float(det.x2), y2=float(det.y2),
                    is_hidden=False,
                    is_user_edited=False,
                )
                _set_if_column(row, Detection, "frame_timestamp_ms", int(ts_ms))
                _set_if_column(row, Detection, "source", "detector")
                blob = embeddings.get((ts_ms, index))
                if blob is not None:
                    _set_if_column(row, Detection, "embedding", blob)
                session.add(row)
        scene.status = "completed"
        scene.processing_error_code = None
        scene.inference_ms = float(inference_ms)
        scene.provider_id = str(getattr(provider, "provider_id", "") or "") or None
        scene.model_name = str(getattr(provider, "name", "") or "") or None
        if annotated_rel:
            scene.annotated_relpath = annotated_rel
        scene.updated_at = _utcnow()
        _finish_job(session, ProcessingJob, scene_id, "completed", None, duration_ms)
        session.commit()


def _save_failure(session_factory, scene_id, code, duration_ms) -> None:
    try:
        from app.db.models import ProcessingJob, Scene

        with _session(session_factory) as session:
            scene = session.get(Scene, scene_id)
            if scene is not None and scene.status != "skipped":
                scene.status = "failed"
                scene.processing_error_code = code
                scene.updated_at = _utcnow()
            _finish_job(session, ProcessingJob, scene_id, "failed", code, duration_ms)
            session.commit()
    except Exception:
        logger.exception("video_save_failure_failed scene_id=%s", scene_id)


def _finish_job(session, job_model, scene_id, status, code, duration_ms) -> None:
    job = (
        session.query(job_model)
        .filter(
            job_model.scene_id == scene_id,
            job_model.status.in_(("running", "pending")),
        )
        .order_by(job_model.created_at.asc())
        .first()
    )
    if job is not None:
        job.status = status
        job.stage = None
        job.error_code = code
        job.duration_ms = float(duration_ms)
        job.finished_at = _utcnow()


# ---------------------------------------------------------------------------
# Small shared helpers (mirroring coordinator patterns)
# ---------------------------------------------------------------------------

class _VideoFailed(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _health_state(provider: Any) -> str | None:
    try:
        health = provider.health()
    except Exception:
        return None
    state = getattr(health, "state", None)
    if state is None and isinstance(health, dict):
        state = health.get("state")
    return str(state) if state else None


def _validate(detections: Any, confidence: float) -> list:
    items = list(detections or [])
    try:
        from app.vision.postprocess import validate_detections

        return list(validate_detections(items, min_confidence=confidence))
    except Exception:
        cleaned = []
        for det in items:
            try:
                conf = min(1.0, max(0.0, float(det.confidence)))
                x1 = min(1.0, max(0.0, float(det.x1)))
                y1 = min(1.0, max(0.0, float(det.y1)))
                x2 = min(1.0, max(0.0, float(det.x2)))
                y2 = min(1.0, max(0.0, float(det.y2)))
            except Exception:
                continue
            if conf < confidence or x2 <= x1 or y2 <= y1:
                continue
            det.confidence, det.x1, det.y1, det.x2, det.y2 = conf, x1, y1, x2, y2
            cleaned.append(det)
        cleaned.sort(key=lambda d: d.confidence, reverse=True)
        return cleaned


def _error_code_for(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code:
        return code
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    if "notinstalled" in name or "not installed" in text or "weights not found" in text:
        return "model_not_installed"
    if "provider" in name:
        return "model_error"
    return "processing_failed"
