"""Scene lifecycle service (PRD Agents 18 capture / 34 lifecycle).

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
    }


def serialize_scene_detail(scene: Any) -> dict[str, Any]:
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
    return detail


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


def create_scene(
    state: Any,
    data: bytes,
    *,
    title: Any = None,
    note: Any = None,
    tags: Any = None,
    captured_at: Any = None,
    filename: str | None = None,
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
        return serialize_scene_detail(_get_scene_or_404(session, scene_id))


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
    unknown = set(patch) - {"title", "note", "tags"}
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
        scene.updated_at = utcnow()
        session.flush()
        session.expire(scene, ["tags"])
        return serialize_scene_detail(scene)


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
    ]
    for target in targets:
        if target is not None:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass


def delete_scene(state: Any, scene_id: str) -> dict[str, Any]:
    from app.db.models import Detection, ProcessingJob, SceneTag

    with open_session(state) as session:
        scene = _get_scene_or_404(session, scene_id)
        snapshot = type("S", (), {
            "id": scene.id,
            "normalized_relpath": scene.normalized_relpath,
            "thumbnail_relpath": scene.thumbnail_relpath,
            "annotated_relpath": scene.annotated_relpath,
        })()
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
    from app.db.models import Detection, ProcessingJob, Scene, SceneTag, Tag

    with open_session(state) as session:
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
