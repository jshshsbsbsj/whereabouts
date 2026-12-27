"""Scene lifecycle service.

Owns: create (validate → staged write → DB pending + job → enqueue),
list/get/patch/delete/retry, detection patch, image file resolution,
insights summary, cache cleanup and delete-all-data.

File policy: normalized image at ``library/<uuid>.jpg``, thumbnail at
``thumbnails/<uuid>.jpg``, annotated at ``annotated/<uuid>.jpg``;
DB rows store only those relative paths.  Writes are staged in
``cache/`` and atomically moved into place; if the DB transaction
fails the staged/moved files are removed.  Queue-full on create is
not an error — the scene stays ``pending`` and the coordinator's DB
poll picks it up (see ``app.processing.coordinator``).
"""

from __future__ import annotations

import os
import re
import shutil
import uuid
from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import Any

from . import api_error, isoformat, normalize_term, open_session, parse_datetime, utcnow
from .settings_service import get_settings_dict

__all__ = [
    "create_scene",
    "create_video_scene",
    "scene_video_path",
    "scene_frame_path",
    "backfill_embeddings",
    "list_scenes",
    "get_scene",
    "get_scene_detail",
    "patch_scene",
    "delete_scene",
    "retry_scene",
    "patch_detection",
    "scene_file_path",
    "insights_summary",
    "cleanup_cache",
    "delete_all_data",
    "serialize_scene_summary",
    "serialize_scene_detail",
    "serialize_detection",
    "parse_tags",
]

_MAX_TITLE = 200
_MAX_NOTE = 5000
_MAX_TAG_LEN = 64
_MAX_TAGS = 32


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------

def _tags_of(scene: Any) -> list[str]:
    tags: list[str] = []
    try:
        for tag in list(getattr(scene, "tags", []) or []):
            label = getattr(tag, "display", None) or getattr(tag, "name", None) or str(tag)
            if label and label not in tags:
                tags.append(str(label))
    except Exception:
        pass
    return sorted(tags, key=str.lower)


def serialize_detection(det: Any) -> dict[str, Any]:
    return {
        "id": str(det.id),
        "scene_id": str(det.scene_id),
        "class_label": str(det.class_label),
        "display_label": str(det.display_label),
        "confidence": float(det.confidence),
        "x1": float(det.x1),
        "y1": float(det.y1),
        "x2": float(det.x2),
        "y2": float(det.y2),
        "is_hidden": bool(det.is_hidden),
        "is_user_edited": bool(det.is_user_edited),
        "frame_timestamp_ms": (
            int(det.frame_timestamp_ms)
            if getattr(det, "frame_timestamp_ms", None) is not None else None
        ),
        "source": str(getattr(det, "source", None) or "detector"),
    }


def _visible_detections(scene: Any) -> list[Any]:
    dets = [d for d in list(getattr(scene, "detections", []) or []) if not d.is_hidden]
    dets.sort(key=lambda d: float(d.confidence), reverse=True)
    return dets


def serialize_scene_summary(scene: Any) -> dict[str, Any]:
    visible = _visible_detections(scene)
    counts = Counter(str(d.display_label) for d in visible)
    top_labels = [
        label for label, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))
    ][:3]
    return {
        "id": str(scene.id),
        "title": scene.title or "",
        "note": scene.note or "",
        "tags": _tags_of(scene),
        "captured_at": isoformat(scene.captured_at or scene.created_at),
        "created_at": isoformat(scene.created_at),
        "status": str(scene.status),
        "detection_count": len(visible),
        "top_labels": top_labels,
        "width": int(scene.width) if scene.width else None,
        "height": int(scene.height) if scene.height else None,
        "provider_id": scene.provider_id,
        "model_name": scene.model_name,
        "is_demo": bool(scene.is_demo),
        "media_type": str(getattr(scene, "media_type", None) or "image"),
        "place_id": (
            str(scene.place_id) if getattr(scene, "place_id", None) else None
        ),
        "place_name": _place_name(scene),
        "duration_ms": (
            int(scene.duration_ms)
            if getattr(scene, "duration_ms", None) is not None else None
        ),
        "frame_count": int(getattr(scene, "frame_count", 0) or 0),
    }


def _place_name(scene: Any) -> str | None:
    """Place display name; None when unassigned or session detached."""
    if not getattr(scene, "place_id", None):
        return None
    try:
        place = scene.place
    except Exception:  # detached instance / relationship unavailable
        return None
    return str(place.name) if place is not None else None


def serialize_scene_detail(
    scene: Any, paths: Any = None
) -> dict[str, Any]:
    detail = serialize_scene_summary(scene)
    detections = sorted(
        list(getattr(scene, "detections", []) or []),
        key=lambda d: float(d.confidence),
        reverse=True,
    )
    detail["detections"] = [serialize_detection(d) for d in detections]
    detail["processing_error_code"] = scene.processing_error_code
    detail["inference_ms"] = (
        float(scene.inference_ms) if scene.inference_ms is not None else None
    )
    detail["frames"] = _scene_frames(scene, detections, paths)
    return detail


def _scene_frames(
    scene: Any, detections: list[Any], paths: Any = None
) -> list[dict[str, Any]]:
    """Keyframe list for a video scene ([] for photos).

    Union of detection frame timestamps (with visible detection
    counts) and frame files present under ``cache/frames/<id>/``
    (``<ts:06d>.jpg``), so frames with no detections still appear
    for scrubbing while their files survive cache cleanup.
    """
    if str(getattr(scene, "media_type", None) or "image") != "video":
        return []
    counts: Counter = Counter()
    for det in detections:
        ts = getattr(det, "frame_timestamp_ms", None)
        if ts is not None and not det.is_hidden:
            counts[int(ts)] += 1
    timestamps = set(counts)
    if paths is not None:
        frames_dir = Path(paths.root) / "cache" / "frames" / str(scene.id)
        try:
            if frames_dir.is_dir():
                for entry in frames_dir.iterdir():
                    if entry.is_file() and re.fullmatch(r"\d+\.jpg", entry.name):
                        timestamps.add(int(entry.stem))
        except OSError:
            pass
    return [
        {"timestamp_ms": ts, "detection_count": int(counts.get(ts, 0))}
        for ts in sorted(timestamps)
    ]


# ---------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------

def parse_tags(raw: Any) -> list[str]:
    """Normalize tags from a comma string or list; dedupe, cap, trim."""
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = raw.split(",")
    elif isinstance(raw, (list, tuple)):
        parts = []
        for item in raw:
            parts.extend(str(item).split(","))
    else:
        parts = [str(raw)]
    seen: dict[str, str] = {}
    for part in parts:
        display = " ".join(str(part).strip().split())[:_MAX_TAG_LEN].strip()
        if not display:
            continue
        key = display.lower()
        if key not in seen:
            seen[key] = display
        if len(seen) >= _MAX_TAGS:
            break
    return list(seen.values())


def _set_scene_tags(session: Any, scene: Any, displays: list[str]) -> None:
    from app.db.models import SceneTag, Tag, normalize_tag_name

    session.query(SceneTag).filter(SceneTag.scene_id == scene.id).delete(
        synchronize_session=False
    )
    session.flush()
    for display in displays:
        name = normalize_tag_name(display)
        if not name:
            continue
        tag = session.query(Tag).filter(Tag.name == name).first()
        if tag is None:
            tag = Tag(id=str(uuid.uuid4()), name=name, display=display)
            session.add(tag)
            session.flush()
        session.add(SceneTag(scene_id=scene.id, tag_id=tag.id))
    session.flush()
    session.expire(scene, ["tags", "scene_tags"])


# ---------------------------------------------------------------------------
# Create / capture
# ---------------------------------------------------------------------------

def _clean_text(value: Any, limit: int, field_name: str) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if len(text) > limit:
        raise api_error(
            422, "validation_error", f"{field_name} must be at most {limit} characters."
        )
    return text or None


def _validate_place_id(session: Any, place_id: Any) -> str | None:
    """Return a verified place id (or None); 422 for an unknown id."""
    if place_id is None or (isinstance(place_id, str) and not place_id.strip()):
        return None
    from app.db.models import Place

    if session.get(Place, str(place_id)) is None:
        raise api_error(
            422, "validation_error",
            "place_id does not refer to an existing place.",
        )
    return str(place_id)


def create_scene(
    state: Any,
    data: bytes,
    *,
    title: Any = None,
    note: Any = None,
    tags: Any = None,
    captured_at: Any = None,
    filename: str | None = None,
    place_id: Any = None,
) -> dict[str, Any]:
    """Validate + store an uploaded image as a pending scene; enqueue it.

    Returns the SceneDetail dict (superset of SceneSummary).  Raises
    structured ApiErrors from imaging (413/415/422) unchanged.
    """
    from app.db.models import ProcessingJob, Scene
    from app.imaging.decode import validate_and_normalize
    from app.imaging.thumbnails import make_thumbnail, save_jpeg

    with open_session(state) as session:
        settings = get_settings_dict(session)
        verified_place_id = _validate_place_id(session, place_id)
    max_mb = int(settings.get("max_upload_mb", 25))
    normalized = validate_and_normalize(data, max_mb=max_mb)

    clean_title = _clean_text(title, _MAX_TITLE, "title")
    clean_note = _clean_text(note, _MAX_NOTE, "note")
    tag_displays = parse_tags(tags)
    captured = parse_datetime(captured_at) or utcnow()

    scene_id = str(uuid.uuid4())
    paths = state.paths
    paths.ensure()
    library_rel = f"library/{scene_id}.jpg"
    thumbnail_rel = f"thumbnails/{scene_id}.jpg"
    staged_library = paths.cache / f"staging-{scene_id}.jpg"
    staged_thumb = paths.cache / f"staging-{scene_id}-thumb.jpg"
    final_library = paths.library / f"{scene_id}.jpg"
    final_thumb = paths.thumbnails / f"{scene_id}.jpg"

    provider = None
    try:
        provider = state.provider
    except Exception:
        provider = None

    try:
        # Staged writes first, then atomic moves, then the DB row.
        save_jpeg(normalized.pil_image, staged_library, quality=90)
        make_thumbnail(normalized.pil_image, staged_thumb, max_px=480)
        os.replace(staged_library, final_library)
        os.replace(staged_thumb, final_thumb)

        with open_session(state) as session:
            scene = Scene(
                id=scene_id,
                title=clean_title,
                note=clean_note,
                captured_at=captured,
                created_at=utcnow(),
                updated_at=utcnow(),
                normalized_relpath=library_rel,
                thumbnail_relpath=thumbnail_rel,
                annotated_relpath=None,
                width=int(normalized.width),
                height=int(normalized.height),
                content_sha256=getattr(normalized, "sha256", None),
                status="pending",
                processing_error_code=None,
                provider_id=(str(getattr(provider, "provider_id", "") or "") or None),
                model_name=(str(getattr(provider, "name", "") or "") or None),
                inference_ms=None,
                is_demo=False,
                media_type="image",
                place_id=verified_place_id,
            )
            session.add(scene)
            session.flush()
            if tag_displays:
                _set_scene_tags(session, scene, tag_displays)
            session.add(ProcessingJob(
                id=str(uuid.uuid4()), scene_id=scene_id, status="pending",
            ))
            session.flush()
            detail = serialize_scene_detail(scene)
    except Exception:
        for leftover in (staged_library, staged_thumb, final_library, final_thumb):
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass
        raise

    coordinator = getattr(state, "coordinator", None)
    if coordinator is not None:
        try:
            coordinator.enqueue(scene_id)  # False (full) is fine: DB poll
        except Exception:
            pass  # scene is safely pending; worker poll / retry recovers
    return detail


# ---------------------------------------------------------------------------
# Read / list
# ---------------------------------------------------------------------------

def _get_scene_or_404(session: Any, scene_id: str) -> Any:
    from app.db.models import Scene

    scene = session.get(Scene, str(scene_id))
    if scene is None:
        raise api_error(404, "scene_not_found", "Scene not found.")
    return scene


def get_scene(state: Any, scene_id: str) -> dict[str, Any]:
    with open_session(state) as session:
        scene = _get_scene_or_404(session, scene_id)
        return serialize_scene_detail(scene, paths=getattr(state, "paths", None))


get_scene_detail = get_scene


def list_scenes(
    state: Any,
    *,
    limit: int = 50,
    offset: int = 0,
    q: str | None = None,
    tag: str | None = None,
    status: str | None = None,
    sort: str = "recent",
    place_id: str | None = None,
) -> dict[str, Any]:
    from app.db.models import Scene

    limit = max(1, min(100, int(limit or 50)))
    offset = max(0, int(offset or 0))
    if sort not in ("recent", "oldest"):
        raise api_error(422, "validation_error", "sort must be 'recent' or 'oldest'.")
    if status and status not in ("pending", "processing", "completed", "failed", "skipped"):
        raise api_error(422, "validation_error", f"Unknown scene status: {status}.")

    with open_session(state) as session:
        scenes = session.query(Scene).all()
        items = []
        needle = normalize_term(q) if q else ""
        wanted_tag = normalize_term(tag) if tag else ""
        for scene in scenes:
            if status and scene.status != status:
                continue
            if place_id and str(getattr(scene, "place_id", "") or "") != str(place_id):
                continue
            tags = _tags_of(scene)
            if wanted_tag and wanted_tag not in [normalize_term(t) for t in tags]:
                continue
            if needle:
                haystacks = [normalize_term(scene.title), normalize_term(scene.note)]
                haystacks += [normalize_term(t) for t in tags]
                haystacks += [
                    normalize_term(d.display_label) for d in _visible_detections(scene)
                ]
                haystacks += [
                    normalize_term(d.class_label) for d in _visible_detections(scene)
                ]
                if not any(needle in h for h in haystacks if h):
                    continue
            items.append(scene)

        def sort_key(scene: Any):
            when = scene.captured_at or scene.created_at
            return (when, scene.created_at)

        items.sort(key=sort_key, reverse=(sort == "recent"))
        total = len(items)
        page = items[offset:offset + limit]
        return {
            "items": [serialize_scene_summary(s) for s in page],
            "total": total,
        }


# ---------------------------------------------------------------------------
# Patch / delete / retry / detection patch
# ---------------------------------------------------------------------------

def patch_scene(state: Any, scene_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(patch, dict):
        raise api_error(422, "validation_error", "Scene update must be an object.")
    unknown = set(patch) - {"title", "note", "tags", "place_id"}
    if unknown:
        raise api_error(
            422, "validation_error",
            f"Unknown scene fields: {', '.join(sorted(unknown))}.",
        )
    with open_session(state) as session:
        scene = _get_scene_or_404(session, scene_id)
        if "title" in patch:
            scene.title = _clean_text(patch["title"], _MAX_TITLE, "title")
        if "note" in patch:
            scene.note = _clean_text(patch["note"], _MAX_NOTE, "note")
        if "tags" in patch and patch["tags"] is not None:
            _set_scene_tags(session, scene, parse_tags(patch["tags"]))
        if "place_id" in patch:
            # Explicit null (or empty) unassigns; a string must exist.
            scene.place_id = _validate_place_id(session, patch["place_id"])
            session.expire(scene, ["place"])
        scene.updated_at = utcnow()
        session.flush()
        session.expire(scene, ["tags"])
        return serialize_scene_detail(scene, paths=getattr(state, "paths", None))


def _managed_file(paths: Any, relpath: str | None, fallback_rel: str) -> Path | None:
    for candidate in (relpath, fallback_rel):
        if not candidate:
            continue
        try:
            resolved = paths.safe_join(candidate)
        except Exception:
            continue
        # Only ever delete inside the three managed image dirs.
        for sub in ("library", "thumbnails", "annotated"):
            if resolved.parent == (paths.root / sub).resolve() or str(
                resolved
            ).startswith(str((paths.root / sub).resolve()) + os.sep):
                return resolved
    return None


def _remove_scene_files(state: Any, scene: Any) -> None:
    paths = state.paths
    targets = [
        _managed_file(paths, scene.normalized_relpath, f"library/{scene.id}.jpg"),
        _managed_file(paths, scene.thumbnail_relpath, f"thumbnails/{scene.id}.jpg"),
        _managed_file(paths, scene.annotated_relpath, f"annotated/{scene.id}.jpg"),
        # V2: original video file in library/ (poster is normalized).
        _managed_file(paths, getattr(scene, "video_relpath", None),
                      f"library/{scene.id}.mp4"),
    ]
    for target in targets:
        if target is not None:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
    # V2: extracted keyframes cache/frames/<scene_id>/ (id is a UUID
    # we generated; still refuse anything path-like).
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", str(scene.id)):
        frames_dir = Path(paths.root) / "cache" / "frames" / str(scene.id)
        try:
            if frames_dir.is_dir() and not frames_dir.is_symlink():
                shutil.rmtree(frames_dir, ignore_errors=True)
        except OSError:
            pass


def delete_scene(state: Any, scene_id: str) -> dict[str, Any]:
    from app.db.models import Detection, ProcessingJob, SceneEmbedding, SceneTag

    with open_session(state) as session:
        scene = _get_scene_or_404(session, scene_id)
        snapshot = type("S", (), {
            "id": scene.id,
            "normalized_relpath": scene.normalized_relpath,
            "thumbnail_relpath": scene.thumbnail_relpath,
            "annotated_relpath": scene.annotated_relpath,
            "video_relpath": getattr(scene, "video_relpath", None),
        })()
        session.query(SceneEmbedding).filter(
            SceneEmbedding.scene_id == scene.id
        ).delete(synchronize_session=False)
        session.query(Detection).filter(Detection.scene_id == scene.id).delete(
            synchronize_session=False
        )
        session.query(ProcessingJob).filter(ProcessingJob.scene_id == scene.id).delete(
            synchronize_session=False
        )
        session.query(SceneTag).filter(SceneTag.scene_id == scene.id).delete(
            synchronize_session=False
        )
        session.delete(scene)
        session.flush()
    _remove_scene_files(state, snapshot)
    return {"deleted": True}


def retry_scene(state: Any, scene_id: str) -> dict[str, Any]:
    """Re-enqueue a scene; detections are replaced only on success."""
    from app.db.models import ProcessingJob

    with open_session(state) as session:
        scene = _get_scene_or_404(session, scene_id)
        if scene.status == "processing":
            raise api_error(
                409, "already_processing", "Scene is already being processed."
            )
        pending = (
            session.query(ProcessingJob)
            .filter(
                ProcessingJob.scene_id == scene.id,
                ProcessingJob.status == "pending",
            )
            .first()
        )
        if pending is None:
            session.add(ProcessingJob(
                id=str(uuid.uuid4()), scene_id=scene.id, status="pending",
            ))
        scene.status = "pending"
        scene.processing_error_code = None
        scene.updated_at = utcnow()
        session.flush()
        detail = serialize_scene_detail(scene)

    coordinator = getattr(state, "coordinator", None)
    if coordinator is not None:
        try:
            coordinator.enqueue(str(scene_id))
        except Exception:
            pass
    return detail


def patch_detection(state: Any, detection_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    from app.db.models import Detection

    if not isinstance(patch, dict):
        raise api_error(422, "validation_error", "Detection update must be an object.")
    unknown = set(patch) - {"display_label", "is_hidden"}
    if unknown:
        raise api_error(
            422, "validation_error",
            f"Unknown detection fields: {', '.join(sorted(unknown))}.",
        )
    with open_session(state) as session:
        det = session.get(Detection, str(detection_id))
        if det is None:
            raise api_error(404, "detection_not_found", "Detection not found.")
        if "display_label" in patch and patch["display_label"] is not None:
            label = " ".join(str(patch["display_label"]).strip().split())
            if not label or len(label) > 128:
                raise api_error(
                    422, "validation_error",
                    "display_label must be 1-128 characters.",
                )
            det.display_label = label
            det.is_user_edited = True
        if "is_hidden" in patch and patch["is_hidden"] is not None:
            if not isinstance(patch["is_hidden"], bool):
                raise api_error(
                    422, "validation_error", "is_hidden must be true or false."
                )
            det.is_hidden = patch["is_hidden"]
        session.flush()
        return serialize_detection(det)


# ---------------------------------------------------------------------------
# Image files
# ---------------------------------------------------------------------------

def scene_file_path(state: Any, scene_id: str, variant: str = "normalized") -> Path:
    """Resolve a scene image/thumbnail to a managed file path (404-safe)."""
    if variant not in ("normalized", "annotated", "thumbnail"):
        raise api_error(
            422, "validation_error",
            "variant must be 'normalized' or 'annotated'.",
        )
    with open_session(state) as session:
        scene = _get_scene_or_404(session, scene_id)
        relpaths = {
            "normalized": (scene.normalized_relpath, f"library/{scene.id}.jpg"),
            "annotated": (scene.annotated_relpath, f"annotated/{scene.id}.jpg"),
            "thumbnail": (scene.thumbnail_relpath, f"thumbnails/{scene.id}.jpg"),
        }
        stored, fallback = relpaths[variant]
    path = _managed_file(state.paths, stored, fallback)
    if path is None or not path.is_file():
        code = "annotated_not_available" if variant == "annotated" else "image_not_found"
        raise api_error(404, code, "Requested image is not available.")
    return path


# ---------------------------------------------------------------------------
# Insights / cleanup / delete-all
# ---------------------------------------------------------------------------

def insights_summary(state: Any) -> dict[str, Any]:
    from app.db.models import Detection, ProcessingJob, Scene

    now = utcnow()
    week_ago = now - timedelta(days=7)
    with open_session(state) as session:
        scenes = session.query(Scene).all()
        detections = session.query(Detection).filter(
            Detection.is_hidden.is_(False)
        ).all()
        pending_jobs = (
            session.query(ProcessingJob)
            .filter(ProcessingJob.status.in_(("pending", "running")))
            .count()
        )
        scene_by_id = {s.id: s for s in scenes}
        scenes_this_week = sum(
            1 for s in scenes
            if (s.captured_at or s.created_at) and _aware(s.captured_at or s.created_at) >= week_ago
        )
        counts = Counter(str(d.display_label) for d in detections)
        top_categories = [
            {"label": label, "count": count}
            for label, count in sorted(
                counts.items(), key=lambda kv: (-kv[1], kv[0].lower())
            )[:10]
        ]
        last_seen: dict[str, Any] = {}
        for det in detections:
            scene = scene_by_id.get(det.scene_id)
            when = (scene.captured_at or scene.created_at) if scene else det.created_at
            label = str(det.display_label)
            if label not in last_seen or _aware(when) > _aware(last_seen[label]):
                last_seen[label] = when
        recent_categories = [
            {"label": label, "last_seen_at": isoformat(when)}
            for label, when in sorted(
                last_seen.items(), key=lambda kv: _aware(kv[1]), reverse=True
            )[:10]
        ]
        result = {
            "total_scenes": len(scenes),
            "total_detections": len(detections),
            "scenes_this_week": scenes_this_week,
            "top_categories": top_categories,
            "recent_categories": recent_categories,
            "pending_jobs": int(pending_jobs),
        }

    usage: dict[str, Any] = {}
    try:
        usage = dict(state.paths.storage_usage())
    except Exception:
        usage = {}
    result["storage"] = {
        "total_bytes": int(usage.get("total_bytes", 0)),
        "library_bytes": int(usage.get("library_bytes", 0)),
        "thumbnails_bytes": int(usage.get("thumbnails_bytes", 0)),
        "annotated_bytes": int(usage.get("annotated_bytes", 0)),
        "models_bytes": int(usage.get("models_bytes", 0)),
        "backups_bytes": int(usage.get("backups_bytes", 0)),
    }
    return result


def _aware(value: Any):
    from datetime import timezone

    if value is None:
        return utcnow()
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _dir_bytes(path: Path) -> int:
    total = 0
    if path.is_dir():
        for entry in path.rglob("*"):
            try:
                if entry.is_file() and not entry.is_symlink():
                    total += entry.stat().st_size
            except OSError:
                continue
    return total


def cleanup_cache(state: Any) -> dict[str, Any]:
    """Remove cache contents + orphan thumbnails. Never touches library."""
    from app.db.models import Scene

    paths = state.paths
    paths.ensure()
    removed = 0

    cache_dir = paths.cache
    for entry in list(cache_dir.iterdir()) if cache_dir.is_dir() else []:
        try:
            if entry.is_dir() and not entry.is_symlink():
                removed += _dir_bytes(entry)
                shutil.rmtree(entry, ignore_errors=True)
            else:
                removed += entry.stat().st_size if entry.is_file() else 0
                entry.unlink(missing_ok=True)
        except OSError:
            continue

    with open_session(state) as session:
        known_ids = {str(row[0]) for row in session.query(Scene.id).all()}
    thumb_dir = paths.thumbnails
    for entry in list(thumb_dir.iterdir()) if thumb_dir.is_dir() else []:
        if entry.is_file() and entry.stem not in known_ids:
            try:
                removed += entry.stat().st_size
                entry.unlink(missing_ok=True)
            except OSError:
                continue
    return {"removed_bytes": int(removed)}


def delete_all_data(state: Any) -> dict[str, Any]:
    """Wipe scenes/detections/tags/jobs + managed image files.

    Settings, model weights and backup archives are kept.
    """
    from app.db.models import (
        Detection, ProcessingJob, Scene, SceneEmbedding, SceneTag, Tag,
    )

    with open_session(state) as session:
        session.query(SceneEmbedding).delete(synchronize_session=False)
        session.query(Detection).delete(synchronize_session=False)
        session.query(ProcessingJob).delete(synchronize_session=False)
        session.query(SceneTag).delete(synchronize_session=False)
        session.query(Scene).delete(synchronize_session=False)
        session.query(Tag).delete(synchronize_session=False)
        session.flush()

    paths = state.paths
    for sub in ("library", "thumbnails", "annotated", "cache"):
        directory = paths.root / sub
        if not directory.is_dir():
            continue
        for entry in list(directory.iterdir()):
            try:
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
            except OSError:
                continue
    return {"deleted": True}


# ---------------------------------------------------------------------------
# Video scenes (V2)
# ---------------------------------------------------------------------------

_VIDEO_MEDIA_TYPES = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
}


def create_video_scene(
    state: Any,
    staged_path: Path,
    ext: str,
    *,
    title: Any = None,
    note: Any = None,
    tags: Any = None,
    captured_at: Any = None,
    place_id: Any = None,
    content_sha256: str | None = None,
) -> dict[str, Any]:
    """Validate a staged video upload and store it as a pending scene.

    The route streams the upload to ``cache/staging-<id>.<ext>``
    enforcing the 200 MB cap while writing; this function owns the
    rest: place validation, ``validate_video`` (container/codec/
    duration caps, structured errors), atomic move to
    ``library/<id>.<ext>``, DB row (``media_type='video'``,
    ``video_relpath``, probed duration/dimensions; poster/thumbnail
    are produced later by video processing) and enqueue.  The staged
    file is removed on every failure path.
    """
    from app.db.models import ProcessingJob, Scene
    from app.imaging.video import validate_video

    ext = ext.lower()
    if ext not in _VIDEO_MEDIA_TYPES:
        Path(staged_path).unlink(missing_ok=True)
        raise api_error(
            415, "unsupported_media_type",
            "Video must be an mp4, webm or mov file.",
        )
    scene_id = str(uuid.uuid4())
    paths = state.paths
    paths.ensure()
    video_rel = f"library/{scene_id}{ext}"
    final_video = paths.library / f"{scene_id}{ext}"
    provider = None
    try:
        provider = state.provider
    except Exception:
        provider = None
    try:
        with open_session(state) as session:
            verified_place_id = _validate_place_id(session, place_id)
        info = validate_video(staged_path)  # raises structured ApiErrors
        clean_title = _clean_text(title, _MAX_TITLE, "title")
        clean_note = _clean_text(note, _MAX_NOTE, "note")
        tag_displays = parse_tags(tags)
        captured = parse_datetime(captured_at) or utcnow()
        os.replace(staged_path, final_video)
        with open_session(state) as session:
            scene = Scene(
                id=scene_id,
                title=clean_title,
                note=clean_note,
                captured_at=captured,
                created_at=utcnow(),
                updated_at=utcnow(),
                normalized_relpath=None,  # poster, set by video processing
                thumbnail_relpath=None,
                annotated_relpath=None,
                width=int(info["width"]) if info.get("width") else None,
                height=int(info["height"]) if info.get("height") else None,
                content_sha256=content_sha256,
                status="pending",
                processing_error_code=None,
                provider_id=(str(getattr(provider, "provider_id", "") or "") or None),
                model_name=(str(getattr(provider, "name", "") or "") or None),
                inference_ms=None,
                is_demo=False,
                media_type="video",
                place_id=verified_place_id,
                duration_ms=int(info["duration_ms"]),
                video_relpath=video_rel,
                frame_count=0,
            )
            session.add(scene)
            session.flush()
            if tag_displays:
                _set_scene_tags(session, scene, tag_displays)
            session.add(ProcessingJob(
                id=str(uuid.uuid4()), scene_id=scene_id, status="pending",
            ))
            session.flush()
            detail = serialize_scene_detail(scene, paths=paths)
    except Exception:
        for leftover in (Path(staged_path), final_video):
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass
        raise

    coordinator = getattr(state, "coordinator", None)
    if coordinator is not None:
        try:
            coordinator.enqueue(scene_id)
        except Exception:
            pass  # pending in DB; worker poll recovers
    return detail


def scene_video_path(state: Any, scene_id: str) -> tuple[Path, str]:
    """Resolve a video scene's original file + media type (404-safe)."""
    with open_session(state) as session:
        scene = _get_scene_or_404(session, scene_id)
        media_type = str(getattr(scene, "media_type", None) or "image")
        video_relpath = getattr(scene, "video_relpath", None)
    if media_type != "video" or not video_relpath:
        raise api_error(404, "video_not_found", "This scene has no video.")
    path = _managed_file(state.paths, video_relpath, f"library/{scene_id}.mp4")
    if path is None or not path.is_file():
        raise api_error(404, "video_not_found", "Video file is not available.")
    return path, _VIDEO_MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")


def scene_frame_path(state: Any, scene_id: str, timestamp_ms: int) -> Path:
    """Nearest extracted keyframe file for ``timestamp_ms`` (404-safe)."""
    with open_session(state) as session:
        scene = _get_scene_or_404(session, scene_id)
        media_type = str(getattr(scene, "media_type", None) or "image")
    if media_type != "video":
        raise api_error(404, "frame_not_found", "This scene has no video frames.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", str(scene_id)):
        raise api_error(404, "frame_not_found", "Frame is not available.")
    frames_dir = Path(state.paths.root) / "cache" / "frames" / str(scene_id)
    candidates: list[tuple[int, Path]] = []
    try:
        if frames_dir.is_dir():
            for entry in frames_dir.iterdir():
                if entry.is_file() and re.fullmatch(r"\d+\.jpg", entry.name):
                    candidates.append((int(entry.stem), entry))
    except OSError:
        candidates = []
    if not candidates:
        raise api_error(
            404, "frame_not_found",
            "No extracted frames are available for this scene.",
        )
    wanted = max(0, int(timestamp_ms))
    return min(candidates, key=lambda c: (abs(c[0] - wanted), c[0]))[1]


# ---------------------------------------------------------------------------
# Semantic backfill (V2)
# ---------------------------------------------------------------------------

_BACKFILL_MAX_SCENES = 200
_BACKFILL_MAX_CROPS_PER_SCENE = 50


def backfill_embeddings(state: Any, *, cap: int = _BACKFILL_MAX_SCENES) -> dict[str, Any]:
    """Embed existing completed scenes that lack a scene embedding.

    Synchronous and bounded (<=200 scenes per call) so it can run in
    a request; call again to continue.  Whole-scene embedding uses
    the normalized image (poster for video); detection crops use the
    normalized image for photos and the matching keyframe file for
    video (skipped when that frame file is gone — never cropped
    from the wrong frame).  Per-scene failures are counted as
    skipped, never fatal.  503 when semantic is disabled or the
    model is not installed/ready.
    """
    from .settings_service import semantic_active

    embedder = semantic_active(state)
    if embedder is None:
        raise api_error(
            503, "semantic_unavailable",
            "Semantic search is disabled or its model is not installed yet.",
        )
    cap = max(1, min(_BACKFILL_MAX_SCENES, int(cap or _BACKFILL_MAX_SCENES)))

    from app.db.models import Detection, Scene, SceneEmbedding

    counts = {"scenes_considered": 0, "scenes_embedded": 0,
              "detections_embedded": 0, "skipped": 0}
    with open_session(state) as session:
        embedded_ids = {
            str(row[0]) for row in session.query(SceneEmbedding.scene_id).all()
        }
        scenes = [
            s for s in session.query(Scene)
            .filter(Scene.status == "completed")
            .order_by(Scene.created_at.asc())
            .all()
            if str(s.id) not in embedded_ids
        ][:cap]
        counts["scenes_considered"] = len(scenes)
        for scene in scenes:
            try:
                counts["detections_embedded"] += _embed_one_scene(
                    state, session, embedder, scene, Detection, SceneEmbedding
                )
                counts["scenes_embedded"] += 1
            except Exception:
                counts["skipped"] += 1
        session.flush()
    return counts


def _embed_one_scene(state, session, embedder, scene, Detection, SceneEmbedding) -> int:
    """Store scene + missing crop embeddings for one scene; returns crops."""
    import numpy as np
    from PIL import Image

    image_path = _managed_file(
        state.paths, scene.normalized_relpath, f"library/{scene.id}.jpg"
    )
    if image_path is None or not image_path.is_file():
        raise FileNotFoundError("scene image missing")
    with Image.open(image_path) as img:
        image = img.convert("RGB").copy()
    vector = np.asarray(embedder.embed_image(image), dtype="<f4").ravel()
    if vector.size == 0 or not np.all(np.isfinite(vector)):
        raise ValueError("bad scene embedding")
    session.add(SceneEmbedding(
        scene_id=str(scene.id),
        embedding=vector.tobytes(),
        model_id=str(getattr(embedder, "model_id", "semantic") or "semantic"),
        created_at=utcnow(),
    ))

    crops = 0
    detections = (
        session.query(Detection)
        .filter(Detection.scene_id == scene.id, Detection.embedding.is_(None))
        .limit(_BACKFILL_MAX_CROPS_PER_SCENE)
        .all()
    )
    frame_cache: dict[int, Any] = {}
    for det in detections:
        try:
            source = image
            ts = getattr(det, "frame_timestamp_ms", None)
            if ts is not None:
                if int(ts) not in frame_cache:
                    frame_path = (
                        Path(state.paths.root) / "cache" / "frames"
                        / str(scene.id) / f"{int(ts):06d}.jpg"
                    )
                    if not frame_path.is_file():
                        frame_cache[int(ts)] = None
                    else:
                        with Image.open(frame_path) as fimg:
                            frame_cache[int(ts)] = fimg.convert("RGB").copy()
                source = frame_cache[int(ts)]
                if source is None:
                    continue  # never crop a video detection from the poster
            width, height = source.size
            box = (
                max(0, int(det.x1 * width)), max(0, int(det.y1 * height)),
                min(width, int(det.x2 * width)), min(height, int(det.y2 * height)),
            )
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            crop_vector = np.asarray(
                embedder.embed_image(source.crop(box)), dtype="<f4"
            ).ravel()
            if crop_vector.size == 0 or not np.all(np.isfinite(crop_vector)):
                continue
            det.embedding = crop_vector.tobytes()
            crops += 1
        except Exception:
            continue  # crop embedding is best-effort
    session.flush()
    return crops
