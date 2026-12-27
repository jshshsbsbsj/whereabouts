"""Processing coordinator (bounded queue + capture processing).

Design (frozen contract + task decision):

- Bounded in-memory queue (max 8 pending scene ids) feeding a single
  inference worker thread; the model is loaded once by the provider
  and reused.
- ``enqueue`` returning ``False`` (queue full) is *not* an error for
  the caller: the scene + job rows are already persisted as
  ``pending`` and the worker polls the DB for pending jobs whenever
  the in-memory queue drains, so overflow work is never lost and
  uploads are never rejected just because inference is busy.
- On ``start()``, scenes/jobs left in ``processing``/``running`` by a
  previous crash are reset to ``pending`` and re-run.
- A scene's detections are replaced only after a successful detect
  (+ annotation) — a failed retry preserves the previous results.
- If the model is not installed the scene becomes ``failed`` with
  ``processing_error_code="model_not_installed"`` and the image is
  preserved for a later retry; no detections are fabricated.
- Cancellation applies to not-yet-started jobs (``cancel()`` marks
  the job/scene ``skipped``; the worker skips it when dequeued).
- Video scenes (schema v2 ``media_type='video'``, or a stored
  ``video_relpath``) route to
  ``app.services.video_service.process_video_scene`` after the same
  claim; it extracts keyframes, detects per frame and finalizes the
  scene/job itself.  Image scenes keep the path below unchanged.
  Queue bounds and DB-poll overflow behaviour are identical for both.
- Semantic embeddings (V2): when ``embedder_getter`` returns an
  embedder (main gates it on ``semantic_enabled`` + model ready),
  image scenes store a whole-scene embedding plus per-detection
  crop embeddings, and video scenes get a poster scene embedding
  (per-frame crops are video_service's hook).  Embedding is
  best-effort: any failure leaves the scene completed without
  embeddings, never failed.

Constructor contract (used by ``app.main`` and
``app.services.build_state``)::

    ProcessingCoordinator(session_factory, paths, provider_getter,
                          settings_getter)

``provider_getter`` / ``settings_getter`` are zero-arg callables so
provider swaps and persisted-setting changes apply to the next job
without restarting the worker.  An optional ``embedder_getter``
(zero-arg, may return ``None``) supplies the semantic embedder hook
for video scenes; it is not required by the constructor contract.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)

MAX_QUEUE_DEPTH = 8
_POLL_SECONDS = 0.5

__all__ = ["ProcessingCoordinator", "MAX_QUEUE_DEPTH"]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ProcessingCoordinator:
    """Bounded queue + single worker thread for scene detection."""

    def __init__(
        self,
        session_factory: Any = None,
        paths: Any = None,
        provider_getter: Callable[[], Any] | None = None,
        settings_getter: Callable[[], Any] | None = None,
        *,
        max_queue: int = MAX_QUEUE_DEPTH,
        embedder_getter: Callable[[], Any] | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.paths = paths
        self.provider_getter = provider_getter or (lambda: None)
        self.settings_getter = settings_getter or (lambda: {})
        self.embedder_getter = embedder_getter or (lambda: None)
        self._queue: "queue.Queue[str]" = queue.Queue(maxsize=max(1, int(max_queue)))
        self._queued: set[str] = set()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._processing_id: str | None = None

    # -- lifecycle -----------------------------------------------------
    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Start the worker (idempotent) and recover interrupted jobs."""
        if self.is_running:
            return
        self._stop.clear()
        self._recover_interrupted()
        self._thread = threading.Thread(
            target=self._worker_loop, name="whereabouts-worker", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Signal the worker to stop; safe to call when not running."""
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=timeout)
        if thread is None or not thread.is_alive():
            self._thread = None

    # -- queue API -----------------------------------------------------
    def enqueue(self, scene_id: str) -> bool:
        """Queue ``scene_id``; ``False`` means the bounded queue is full.

        A full queue is not data loss: the persisted pending job is
        picked up by the worker's DB poll.  Duplicate enqueues of an
        already-queued/processing scene are coalesced (``True``).
        """
        scene_id = str(scene_id)
        with self._lock:
            if scene_id in self._queued or scene_id == self._processing_id:
                return True
            try:
                self._queue.put_nowait(scene_id)
            except queue.Full:
                return False
            self._queued.add(scene_id)
            return True

    def queue_depth(self) -> int:
        return self._queue.qsize()

    def cancel(self, scene_id: str) -> bool:
        """Cancel a not-yet-started job. Returns True if it was pending."""
        scene_id = str(scene_id)
        with self._lock:
            if scene_id == self._processing_id:
                return False
            self._queued.discard(scene_id)
        try:
            from app.db.models import ProcessingJob, Scene

            with self._session() as session:
                scene = session.get(Scene, scene_id)
                if scene is None or scene.status not in ("pending",):
                    return False
                scene.status = "skipped"
                for job in session.query(ProcessingJob).filter(
                    ProcessingJob.scene_id == scene_id,
                    ProcessingJob.status == "pending",
                ):
                    job.status = "cancelled"
                    job.cancel_requested = True
                    job.finished_at = _utcnow()
                session.commit()
            return True
        except Exception:
            logger.exception("cancel_failed scene_id=%s", scene_id)
            return False

    # -- internals -----------------------------------------------------
    def _session(self):
        factory = self.session_factory
        if factory is None:
            from app.db.session import get_session_factory

            factory = get_session_factory()
        return factory()

    def _recover_interrupted(self) -> None:
        try:
            from app.db.models import ProcessingJob, Scene

            with self._session() as session:
                for scene in session.query(Scene).filter(Scene.status == "processing"):
                    scene.status = "pending"
                for job in session.query(ProcessingJob).filter(
                    ProcessingJob.status == "running"
                ):
                    job.status = "pending"
                    job.started_at = None
                session.commit()
        except Exception:
            logger.exception("recover_interrupted_failed")

    def _next_pending_from_db(self) -> str | None:
        """Oldest persisted pending scene not already queued (overflow)."""
        try:
            from app.db.models import ProcessingJob, Scene

            with self._session() as session:
                rows = (
                    session.query(Scene.id)
                    .join(ProcessingJob, ProcessingJob.scene_id == Scene.id)
                    .filter(
                        Scene.status == "pending",
                        ProcessingJob.status == "pending",
                    )
                    .order_by(ProcessingJob.created_at.asc())
                    .limit(16)
                    .all()
                )
                with self._lock:
                    for (scene_id,) in rows:
                        if scene_id not in self._queued and scene_id != self._processing_id:
                            return str(scene_id)
        except Exception:
            logger.exception("pending_poll_failed")
        return None

    def _worker_loop(self) -> None:
        while not self._stop.is_set():
            scene_id: str | None = None
            from_queue = False
            try:
                scene_id = self._queue.get(timeout=_POLL_SECONDS)
                from_queue = True
                with self._lock:
                    self._queued.discard(scene_id)
            except queue.Empty:
                scene_id = self._next_pending_from_db()
                if scene_id is None:
                    continue
            if self._stop.is_set():
                break
            with self._lock:
                self._processing_id = scene_id
            try:
                self.process_scene(scene_id)
            except Exception:  # process_scene handles its own errors
                logger.exception("worker_scene_failed scene_id=%s", scene_id)
            finally:
                with self._lock:
                    self._processing_id = None
                if from_queue:
                    try:
                        self._queue.task_done()
                    except ValueError:
                        pass

    # -- one scene -----------------------------------------------------
    def process_scene(self, scene_id: str) -> str:
        """Run detection for one scene synchronously; returns final status.

        Public so tests / a synchronous fallback can drive processing
        without the worker thread.
        """
        scene_id = str(scene_id)
        claim = self._claim(scene_id)
        if claim is None:
            return "skipped"
        media_type, image_relpath = claim

        started = time.perf_counter()
        if media_type == "video":
            return self._process_video(scene_id, started)
        try:
            provider = self.provider_getter()
            if provider is None:
                raise _ModelNotInstalled("No detection provider is configured.")
            health_state = _health_state(provider)
            if health_state == "not_installed":
                raise _ModelNotInstalled("Model weights are not installed yet.")

            confidence, inference_size = self._settings_values()

            image = self._load_image(image_relpath, scene_id)
            detect_started = time.perf_counter()
            raw_detections = provider.detect(image, confidence, inference_size)
            inference_ms = (time.perf_counter() - detect_started) * 1000.0
            detections = _validate(raw_detections, confidence)

            annotated_relpath = self._render_annotated(image, detections, scene_id)
            scene_embedding, crop_embeddings = self._embed_image_scene(
                image, detections
            )
            self._save_success(
                scene_id=scene_id,
                provider=provider,
                detections=detections,
                annotated_relpath=annotated_relpath,
                inference_ms=inference_ms,
                duration_ms=(time.perf_counter() - started) * 1000.0,
                scene_embedding=scene_embedding,
                crop_embeddings=crop_embeddings,
            )
            return "completed"
        except _ModelNotInstalled:
            self._save_failure(scene_id, "model_not_installed",
                               (time.perf_counter() - started) * 1000.0)
            return "failed"
        except Exception as exc:
            code = _error_code_for(exc)
            logger.warning(
                "scene_processing_failed scene_id=%s code=%s error_type=%s",
                scene_id, code, type(exc).__name__,
            )
            self._save_failure(scene_id, code,
                               (time.perf_counter() - started) * 1000.0)
            return "failed"

    def _settings_values(self) -> tuple[float, int]:
        settings = self.settings_getter() or {}
        if hasattr(settings, "model_dump"):
            settings = settings.model_dump()
        if not isinstance(settings, dict):
            settings = {}
        return (
            float(settings.get("confidence_threshold", 0.35)),
            int(settings.get("inference_size", 416)),
        )

    def _process_video(self, scene_id: str, started: float) -> str:
        """Route a claimed video scene to video_service (owns finalize).

        ``process_video_scene`` persists the final scene/job state
        itself (including honest ``model_not_installed`` failure with
        poster/frames preserved), so its return value is passed
        through untouched; only an unexpected raise lands here.
        """
        try:
            from app.services.video_service import process_video_scene

            confidence, inference_size = self._settings_values()
            try:
                embedder = self.embedder_getter()
            except Exception:
                embedder = None
            session_factory = self.session_factory
            if session_factory is None:
                from app.db.session import get_session_factory

                session_factory = get_session_factory()
            status = process_video_scene(
                session_factory,
                self.paths,
                scene_id,
                self.provider_getter(),
                confidence,
                inference_size,
                embedder=embedder,
            )
            if status == "completed" and embedder is not None:
                # video_service embeds detection crops; the whole-scene
                # (poster) embedding is wired here.
                self._embed_video_poster(scene_id, embedder)
            return status
        except Exception as exc:
            code = _error_code_for(exc)
            logger.warning(
                "video_scene_processing_failed scene_id=%s code=%s error_type=%s",
                scene_id, code, type(exc).__name__,
            )
            self._save_failure(scene_id, code,
                               (time.perf_counter() - started) * 1000.0)
            return "failed"

    def _claim(self, scene_id: str) -> tuple[str, str] | None:
        """Mark scene/job processing; return (media_type, relpath).

        ``media_type`` is ``"video"`` when schema v2 says so (or a
        ``video_relpath`` is stored, for rows written before the
        column existed); ``None`` return means skip this scene.
        """
        from app.db.models import ProcessingJob, Scene

        with self._session() as session:
            scene = session.get(Scene, scene_id)
            if scene is None:
                return None
            if scene.status in ("skipped",):
                return None
            if scene.status == "completed":
                # Only re-run when a fresh pending job exists (retry).
                pending = (
                    session.query(ProcessingJob)
                    .filter(
                        ProcessingJob.scene_id == scene_id,
                        ProcessingJob.status == "pending",
                    )
                    .first()
                )
                if pending is None:
                    return None
            job = (
                session.query(ProcessingJob)
                .filter(
                    ProcessingJob.scene_id == scene_id,
                    ProcessingJob.status.in_(("pending", "running")),
                )
                .order_by(ProcessingJob.created_at.asc())
                .first()
            )
            if job is None:
                job = ProcessingJob(id=str(uuid.uuid4()), scene_id=scene_id,
                                    status="pending")
                session.add(job)
            if job.cancel_requested:
                job.status = "cancelled"
                scene.status = "skipped"
                session.commit()
                return None
            job.status = "running"
            job.stage = "detecting"
            job.attempt_count = int(job.attempt_count or 0) + 1
            job.started_at = _utcnow()
            job.finished_at = None
            job.error_code = None
            scene.status = "processing"
            scene.processing_error_code = None
            # Schema-v2 fields are read defensively: A2's migration
            # may not have landed yet, in which case every scene is
            # an image exactly as before.
            media_type = getattr(scene, "media_type", None)
            video_relpath = getattr(scene, "video_relpath", None)
            if media_type == "video" or video_relpath:
                media_type = "video"
                relpath = video_relpath or f"library/{scene_id}.mp4"
            else:
                media_type = "image"
                relpath = scene.normalized_relpath or f"library/{scene_id}.jpg"
            session.commit()
            return media_type, relpath

    def _load_image(self, relpath: str, scene_id: str):
        from PIL import Image

        path = self._resolve(relpath) or self._resolve(f"library/{scene_id}.jpg")
        if path is None or not path.is_file():
            raise _ProcessingFailed("image_missing", "Scene image file is missing.")
        with Image.open(path) as img:
            return img.convert("RGB").copy()

    def _resolve(self, relpath: str) -> Path | None:
        if self.paths is None:
            return Path(relpath)
        try:
            return self.paths.safe_join(relpath)
        except Exception:
            return None

    def _render_annotated(self, image, detections, scene_id: str) -> str | None:
        """Render + save the annotated copy; failure never fails the scene."""
        try:
            from app.imaging.thumbnails import save_jpeg
            from app.vision.annotations import render_annotated

            annotated = render_annotated(image, detections)
            relpath = f"annotated/{scene_id}.jpg"
            dest = self._resolve(relpath)
            if dest is None:
                return None
            save_jpeg(annotated, dest)
            return relpath
        except Exception:
            logger.exception("annotated_render_failed scene_id=%s", scene_id)
            return None

    def _save_success(self, *, scene_id, provider, detections,
                      annotated_relpath, inference_ms, duration_ms,
                      scene_embedding=None, crop_embeddings=None) -> None:
        from app.db.models import Detection, ProcessingJob, Scene

        with self._session() as session:
            scene = session.get(Scene, scene_id)
            if scene is None:
                return  # deleted mid-processing; nothing to save into
            # Replace detections only now, after successful inference:
            # a failed retry above leaves the previous results intact.
            session.query(Detection).filter(
                Detection.scene_id == scene_id
            ).delete(synchronize_session=False)
            crop_embeddings = crop_embeddings or {}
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
                if crop_embeddings.get(index) is not None:
                    row.embedding = crop_embeddings[index]
                session.add(row)
            if scene_embedding is not None:
                blob, model_id = scene_embedding
                from app.db.models import SceneEmbedding

                existing = session.get(SceneEmbedding, scene_id)
                if existing is None:
                    session.add(SceneEmbedding(
                        scene_id=scene_id, embedding=blob,
                        model_id=model_id, created_at=_utcnow(),
                    ))
                else:
                    existing.embedding = blob
                    existing.model_id = model_id
                    existing.created_at = _utcnow()
            scene.status = "completed"
            scene.processing_error_code = None
            scene.inference_ms = float(inference_ms)
            scene.provider_id = str(getattr(provider, "provider_id", "") or "") or None
            scene.model_name = str(getattr(provider, "name", "") or "") or None
            if annotated_relpath:
                scene.annotated_relpath = annotated_relpath
            scene.updated_at = _utcnow()
            self._finish_job(session, ProcessingJob, scene_id,
                             "completed", None, duration_ms)
            session.commit()

    # -- semantic embeddings (best-effort, never fail the scene) -----
    def _active_embedder(self) -> Any:
        try:
            return self.embedder_getter()
        except Exception:
            return None

    @staticmethod
    def _embed_blob(embedder: Any, image: Any) -> bytes | None:
        try:
            import numpy as np

            vector = np.asarray(
                embedder.embed_image(image), dtype="<f4"
            ).ravel()
            if vector.size == 0 or not np.all(np.isfinite(vector)):
                return None
            return vector.tobytes()
        except Exception:
            logger.exception("semantic_embedding_failed")
            return None

    def _embed_image_scene(self, image, detections):
        """(scene_embedding, {index: crop_blob}) or (None, {})."""
        embedder = self._active_embedder()
        if embedder is None:
            return None, {}
        scene_blob = self._embed_blob(embedder, image)
        scene_embedding = None
        if scene_blob is not None:
            scene_embedding = (
                scene_blob,
                str(getattr(embedder, "model_id", "semantic") or "semantic"),
            )
        crops: dict[int, bytes] = {}
        width, height = image.size
        for index, det in enumerate(detections):
            box = (
                max(0, int(det.x1 * width)), max(0, int(det.y1 * height)),
                min(width, int(det.x2 * width)), min(height, int(det.y2 * height)),
            )
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            blob = self._embed_blob(embedder, image.crop(box))
            if blob is not None:
                crops[index] = blob
        return scene_embedding, crops

    def _embed_video_poster(self, scene_id: str, embedder: Any) -> None:
        """Store the poster whole-scene embedding for a video scene."""
        try:
            from app.db.models import Scene, SceneEmbedding

            with self._session() as session:
                scene = session.get(Scene, scene_id)
                relpath = (
                    scene.normalized_relpath if scene is not None else None
                ) or f"library/{scene_id}.jpg"
            image = self._load_image(relpath, scene_id)
            blob = self._embed_blob(embedder, image)
            if blob is None:
                return
            model_id = str(
                getattr(embedder, "model_id", "semantic") or "semantic"
            )
            with self._session() as session:
                existing = session.get(SceneEmbedding, scene_id)
                if existing is None:
                    session.add(SceneEmbedding(
                        scene_id=scene_id, embedding=blob,
                        model_id=model_id, created_at=_utcnow(),
                    ))
                else:
                    existing.embedding = blob
                    existing.model_id = model_id
                    existing.created_at = _utcnow()
                session.commit()
        except Exception:
            logger.exception(
                "video_poster_embedding_failed scene_id=%s", scene_id
            )

    def _save_failure(self, scene_id: str, code: str, duration_ms: float) -> None:
        try:
            from app.db.models import ProcessingJob, Scene

            with self._session() as session:
                scene = session.get(Scene, scene_id)
                if scene is not None and scene.status != "skipped":
                    scene.status = "failed"
                    scene.processing_error_code = code
                    scene.updated_at = _utcnow()
                self._finish_job(session, ProcessingJob, scene_id,
                                 "failed", code, duration_ms)
                session.commit()
        except Exception:
            logger.exception("save_failure_failed scene_id=%s", scene_id)

    @staticmethod
    def _finish_job(session, job_model, scene_id, status, code, duration_ms):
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


class _ModelNotInstalled(Exception):
    pass


class _ProcessingFailed(Exception):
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
