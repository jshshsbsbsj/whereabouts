"""Places service (WHEREABOUTS V2, specialist A2).

Pure service functions over a SQLAlchemy ``Session``: every function
takes the session as its first argument, flushes (so ids/defaults are
materialized and constraint errors surface), but never commits — the
caller owns the transaction (e.g. ``session_scope`` in the API layer).

All return values are plain JSON-ready dicts matching the frozen V2
contract shapes (``docs/API.md``):

- Place: ``{id, name, icon, color, scene_count, last_scene_at,
  created_at}`` (timestamps UTC ISO-8601 with ``Z``, or ``None``).
- ``place_detail`` adds ``latest_scene`` (SceneSummary-shaped dict or
  ``None``), ``presence``, ``changes`` and ``suggestions``.

Honesty rules (contract): presence/changes/suggestions are
*category-level evidence only*. A label appearing/disappearing means
the category was/was not detected in scenes the user assigned to this
place — never that a specific physical object moved, arrived, or left.
"Not detected" can mean occluded, out of frame, or missed by the
detector, and the wording says so.

Validation errors raise ``ValueError`` with a user-readable message;
the coordinator maps duplicate-name ``ValueError``\\ s to HTTP 409 and
other validation ``ValueError``\\ s to 422. ``get_place`` /
``update_place`` / ``place_detail`` return ``None`` for an unknown id
(coordinator maps to 404); ``delete_place`` returns ``False``.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Detection, Place, Scene, normalize_place_name, utcnow

__all__ = [
    "create_place",
    "list_places",
    "get_place",
    "update_place",
    "delete_place",
    "place_detail",
    "serialize_place",
    "CHANGE_CAVEAT",
    "NOT_SEEN_SUGGESTION_DAYS",
    "STALE_PLACE_DAYS",
]

MAX_NAME_LEN = 80
MAX_ICON_LEN = 64
MAX_COLOR_LEN = 32

#: A tracked category not detected for at least this long earns a
#: "check this place again" suggestion.
NOT_SEEN_SUGGESTION_DAYS = 7
#: A place with no scene for at least this long earns a stale-place
#: suggestion.
STALE_PLACE_DAYS = 14

#: Most recent change events returned by ``place_detail``.
_MAX_CHANGES = 50

CHANGE_CAVEAT = (
    "Category-level evidence only: this tracks whether the category was "
    "detected in scenes of this place, not a specific physical object. "
    "Not detected in recent scenes of this place can mean occluded, "
    "out of frame, or missed by the detector."
)

# Sentinel distinguishing "field not provided" from "set to None"
# (clear icon/color) in update_place.
_UNSET: Any = object()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _aware(value: datetime | None) -> datetime | None:
    """Naive datetimes from SQLite are UTC by convention."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    aware = _aware(value)
    if aware is None:
        return None
    return aware.isoformat().replace("+00:00", "Z")


def _scene_time(scene: Scene) -> datetime:
    """Effective scene time: when captured, else when imported."""
    return _aware(scene.captured_at or scene.created_at) or utcnow()


def _validate_name(raw: Any) -> tuple[str, str]:
    """Return ``(display_name, normalized_name)`` or raise ValueError."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Place name is required.")
    name = " ".join(raw.split())
    if len(name) > MAX_NAME_LEN:
        raise ValueError(f"Place name must be at most {MAX_NAME_LEN} characters.")
    return name, normalize_place_name(name)


def _validate_optional(raw: Any, field: str, max_len: int) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError(f"Place {field} must be a string.")
    value = raw.strip()
    if not value:
        return None
    if len(value) > max_len:
        raise ValueError(f"Place {field} must be at most {max_len} characters.")
    return value


def _check_duplicate(session: Session, normalized: str, *, exclude_id: str | None = None) -> None:
    stmt = select(Place).where(Place.normalized_name == normalized)
    if exclude_id is not None:
        stmt = stmt.where(Place.id != exclude_id)
    existing = session.scalar(stmt)
    if existing is not None:
        raise ValueError(f"A place named '{existing.name}' already exists.")


def _flush_or_duplicate(session: Session, name: str) -> None:
    """Flush, translating a unique-name race into the duplicate error."""
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise ValueError(f"A place named '{name}' already exists.") from None


def _place_stats(session: Session, place_ids: list[str]) -> dict[str, tuple[int, datetime | None]]:
    """``{place_id: (scene_count, last_scene_at)}`` in one query."""
    stats: dict[str, tuple[int, datetime | None]] = {pid: (0, None) for pid in place_ids}
    if not place_ids:
        return stats
    rows = session.execute(
        select(Scene.place_id, Scene.captured_at, Scene.created_at).where(
            Scene.place_id.in_(place_ids)
        )
    ).all()
    for place_id, captured_at, created_at in rows:
        count, last = stats[place_id]
        when = _aware(captured_at or created_at)
        if when is not None and (last is None or when > last):
            last = when
        stats[place_id] = (count + 1, last)
    return stats


def serialize_place(
    place: Place, scene_count: int = 0, last_scene_at: datetime | None = None
) -> dict[str, Any]:
    """Contract Place dict."""
    return {
        "id": str(place.id),
        "name": place.name,
        "icon": place.icon,
        "color": place.color,
        "scene_count": int(scene_count),
        "last_scene_at": _iso(last_scene_at),
        "created_at": _iso(place.created_at),
    }


def _serialize_with_stats(session: Session, place: Place) -> dict[str, Any]:
    count, last = _place_stats(session, [place.id])[place.id]
    return serialize_place(place, count, last)


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


def create_place(
    session: Session,
    name: str,
    icon: str | None = None,
    color: str | None = None,
) -> dict[str, Any]:
    """Create a place; returns the Place dict (scene_count 0).

    Raises ``ValueError`` for a missing/over-long name, an over-long
    icon/color, or a duplicate name (case-insensitive).
    """
    display, normalized = _validate_name(name)
    _check_duplicate(session, normalized)
    place = Place(
        name=display,
        normalized_name=normalized,
        icon=_validate_optional(icon, "icon", MAX_ICON_LEN),
        color=_validate_optional(color, "color", MAX_COLOR_LEN),
    )
    session.add(place)
    _flush_or_duplicate(session, display)
    return serialize_place(place)


def list_places(session: Session) -> list[dict[str, Any]]:
    """All places (name order) with scene_count / last_scene_at."""
    places = list(session.scalars(select(Place).order_by(Place.normalized_name)))
    stats = _place_stats(session, [p.id for p in places])
    return [serialize_place(p, *stats[p.id]) for p in places]


def get_place(session: Session, place_id: str) -> dict[str, Any] | None:
    """One Place dict, or ``None`` if the id is unknown."""
    place = session.get(Place, place_id)
    if place is None:
        return None
    return _serialize_with_stats(session, place)


def update_place(
    session: Session,
    place_id: str,
    *,
    name: Any = _UNSET,
    icon: Any = _UNSET,
    color: Any = _UNSET,
) -> dict[str, Any] | None:
    """Patch a place; omitted fields are untouched, ``icon=None`` /
    ``color=None`` clears them. Returns the Place dict, or ``None``
    for an unknown id. Raises ``ValueError`` on invalid/duplicate name.
    """
    place = session.get(Place, place_id)
    if place is None:
        return None
    if name is not _UNSET:
        display, normalized = _validate_name(name)
        _check_duplicate(session, normalized, exclude_id=place.id)
        place.name = display
        place.normalized_name = normalized
    if icon is not _UNSET:
        place.icon = _validate_optional(icon, "icon", MAX_ICON_LEN)
    if color is not _UNSET:
        place.color = _validate_optional(color, "color", MAX_COLOR_LEN)
    place.updated_at = utcnow()
    _flush_or_duplicate(session, place.name)
    return _serialize_with_stats(session, place)


def delete_place(session: Session, place_id: str) -> bool:
    """Delete a place, keeping its scenes with ``place_id`` NULL.

    The nulling is done explicitly (not left to the FK's
    ``ON DELETE SET NULL``) so it holds even if foreign-key pragmas
    are off. Returns ``False`` for an unknown id.
    """
    place = session.get(Place, place_id)
    if place is None:
        return False
    session.execute(
        update(Scene).where(Scene.place_id == place_id).values(place_id=None)
    )
    session.delete(place)
    session.flush()
    return True


# ---------------------------------------------------------------------------
# Detail: latest scene, presence, changes, suggestions
# ---------------------------------------------------------------------------


def _scene_summary(scene: Scene, place: Place) -> dict[str, Any]:
    """Minimal SceneSummary dict built from Scene fields.

    Mirrors ``scene_service.serialize_scene_summary`` plus the V2
    fields, without importing scene_service (coordinator owns it).
    """
    visible = [d for d in scene.detections if not d.is_hidden]
    counts = Counter(str(d.display_label) for d in visible)
    top_labels = [
        label
        for label, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))
    ][:3]
    return {
        "id": str(scene.id),
        "title": scene.title or "",
        "note": scene.note or "",
        "tags": sorted(
            {t.display for t in scene.tags}, key=str.lower
        ),
        "captured_at": _iso(_scene_time(scene)),
        "created_at": _iso(scene.created_at),
        "status": str(scene.status),
        "detection_count": len(visible),
        "top_labels": top_labels,
        "width": int(scene.width) if scene.width else None,
        "height": int(scene.height) if scene.height else None,
        "provider_id": scene.provider_id,
        "model_name": scene.model_name,
        "is_demo": bool(scene.is_demo),
        # V2 fields
        "media_type": scene.media_type or "image",
        "place_id": str(place.id),
        "place_name": place.name,
        "duration_ms": scene.duration_ms,
        "frame_count": int(scene.frame_count or 0),
    }


def _labels_by_scene(
    session: Session, scene_ids: list[str]
) -> dict[str, Counter]:
    """Visible detection label counts per scene id, one query."""
    by_scene: dict[str, Counter] = {sid: Counter() for sid in scene_ids}
    if not scene_ids:
        return by_scene
    rows = session.execute(
        select(Detection.scene_id, Detection.display_label).where(
            Detection.scene_id.in_(scene_ids),
            Detection.is_hidden.is_(False),
        )
    ).all()
    for scene_id, label in rows:
        by_scene[scene_id][str(label)] += 1
    return by_scene


def place_detail(
    session: Session,
    place_id: str,
    *,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Place dict + latest_scene / presence / changes / suggestions.

    Returns ``None`` for an unknown id. ``now`` is injectable for
    deterministic suggestion thresholds (defaults to UTC now).

    Presence/changes/suggestion evidence uses *completed* scenes only:
    a pending/failed scene is not evidence a category was absent.
    ``latest_scene`` is the most recent scene regardless of status.
    """
    place = session.get(Place, place_id)
    if place is None:
        return None
    now = _aware(now) or utcnow()

    scenes = list(session.scalars(select(Scene).where(Scene.place_id == place_id)))
    scenes.sort(key=lambda s: (_scene_time(s), _aware(s.created_at) or _scene_time(s), s.id))

    detail = _serialize_with_stats(session, place)
    detail["latest_scene"] = _scene_summary(scenes[-1], place) if scenes else None

    completed = [s for s in scenes if s.status == "completed"]
    labels_by_scene = _labels_by_scene(session, [s.id for s in completed])

    # -- presence ------------------------------------------------------
    presence: dict[str, dict[str, Any]] = {}
    for scene in completed:
        when = _scene_time(scene)
        for label, count in labels_by_scene[scene.id].items():
            entry = presence.setdefault(
                label,
                {"label": label, "last_seen_at": None, "scene_count": 0,
                 "total_detections": 0, "_last_seen_dt": None},
            )
            entry["scene_count"] += 1
            entry["total_detections"] += count
            if entry["_last_seen_dt"] is None or when > entry["_last_seen_dt"]:
                entry["_last_seen_dt"] = when
                entry["last_seen_at"] = _iso(when)
    presence_list = sorted(
        presence.values(),
        key=lambda e: (-(e["_last_seen_dt"].timestamp()), e["label"].lower()),
    )

    # -- changes feed ----------------------------------------------------
    # Walk completed scenes chronologically, comparing each scene's
    # label set with what was seen before / in the previous scene.
    changes: list[dict[str, Any]] = []
    seen_before: set[str] = set()
    previous_labels: set[str] = set()
    for scene in completed:
        labels = set(labels_by_scene[scene.id])
        at = _iso(_scene_time(scene))
        for label in sorted(labels - seen_before, key=str.lower):
            changes.append({
                "label": label, "kind": "appeared", "at": at,
                "scene_id": str(scene.id), "caveat": CHANGE_CAVEAT,
            })
        for label in sorted((labels & seen_before) - previous_labels, key=str.lower):
            changes.append({
                "label": label, "kind": "returned", "at": at,
                "scene_id": str(scene.id), "caveat": CHANGE_CAVEAT,
            })
        for label in sorted(previous_labels - labels, key=str.lower):
            changes.append({
                "label": label, "kind": "not_detected_since", "at": at,
                "scene_id": str(scene.id), "caveat": CHANGE_CAVEAT,
            })
        seen_before |= labels
        previous_labels = labels
    changes.reverse()  # most recent first
    detail["changes"] = changes[:_MAX_CHANGES]

    # -- suggestions -----------------------------------------------------
    suggestions: list[dict[str, Any]] = []
    last_scene_dt = _scene_time(scenes[-1]) if scenes else None
    stale_reference = last_scene_dt or _aware(place.created_at)
    if stale_reference is not None and now - stale_reference >= timedelta(days=STALE_PLACE_DAYS):
        suggestions.append({
            "kind": "stale_place",
            "label": None,
            "message": (
                f"No scene of {place.name} in at least {STALE_PLACE_DAYS} days. "
                "Capture this place again to refresh what is detected here."
            ),
            "last_seen_at": _iso(last_scene_dt),
        })

    last_completed_dt = _scene_time(completed[-1]) if completed else None
    not_seen = [
        e for e in presence_list
        if now - e["_last_seen_dt"] >= timedelta(days=NOT_SEEN_SUGGESTION_DAYS)
    ]
    not_seen.sort(key=lambda e: (e["_last_seen_dt"], e["label"].lower()))
    for entry in not_seen:
        label = entry["label"]
        newer_evidence = (
            last_completed_dt is not None and last_completed_dt > entry["_last_seen_dt"]
        )
        if newer_evidence:
            message = (
                f"'{label}' has not been detected in recent scenes of this place "
                f"(last detected {entry['last_seen_at']}). It may be occluded, "
                "out of frame, or missed by the detector — capture this place "
                "again to check."
            )
        else:
            message = (
                f"'{label}' was last detected in this place on "
                f"{entry['last_seen_at']}, and no newer scene of this place "
                "has been captured since. Capture this place again to check."
            )
        suggestions.append({
            "kind": "not_seen_recently",
            "label": label,
            "message": message,
            "last_seen_at": entry["last_seen_at"],
        })
    detail["suggestions"] = suggestions

    for entry in presence_list:
        del entry["_last_seen_dt"]
    detail["presence"] = presence_list
    return detail
