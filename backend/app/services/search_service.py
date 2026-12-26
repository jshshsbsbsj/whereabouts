"""Search service (PRD Agent 19).

Honest-search rules:
- The query is normalized and alias-resolved to a supported COCO
  category when possible (``phone`` -> ``cell phone``).  Unsupported
  terms (``keys``, ``wallet``) are reported as ``supported: false``
  unless they match scene metadata (title/note/tags) or a user-edited
  display label — the app never guesses a category.
- Category evidence is the highest-confidence visible detection whose
  class/display label resolves to the same category.
- ``match_reason`` explains *why* each scene matched, in plain words.
- Results describe where something was *last detected in a saved
  scene*; search never claims current physical location.
"""

from __future__ import annotations

from datetime import timezone
from typing import Any

from . import api_error, normalize_term, open_session, parse_datetime, resolve_category
from .scene_service import serialize_detection, serialize_scene_summary

__all__ = ["search"]


def _aware(value: Any):
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def search(
    state: Any,
    q: str,
    *,
    limit: int = 50,
    offset: int = 0,
    min_confidence: float | None = None,
    tag: str | None = None,
    date_from: Any = None,
    date_to: Any = None,
) -> dict[str, Any]:
    from sqlalchemy import func, or_, select
    from sqlalchemy.orm import selectinload

    from app.db.models import Detection, Scene, SceneTag, Tag

    query = str(q or "").strip()
    limit = max(1, min(100, int(limit or 50)))
    offset = max(0, int(offset or 0))
    if min_confidence is not None:
        min_confidence = float(min_confidence)
        if not 0.0 <= min_confidence <= 1.0:
            raise api_error(
                422, "validation_error", "min_confidence must be between 0 and 1."
            )
    from_dt = parse_datetime(date_from) if date_from else None
    to_dt = parse_datetime(date_to) if date_to else None
    if from_dt and to_dt and from_dt > to_dt:
        raise api_error(422, "validation_error", "'from' must be before 'to'.")

    resolved = resolve_category(query) if query else None
    needle = normalize_term(query)
    wanted_tag = normalize_term(tag) if tag else ""

    if not needle:
        return {
            "query": query,
            "resolved_category": None,
            "supported": False,
            "items": [],
            "total": 0,
        }

    results: list[dict[str, Any]] = []
    metadata_match_found = False

    with open_session(state) as session:
        # SQL prefilter (Stage 6 perf fix): only load candidate scenes —
        # detection-label matches or metadata/tag matches — using the
        # label indexes instead of scanning/serializing every scene.
        like = f"%{needle}%"
        det_conds = [func.lower(Detection.display_label).like(like)]
        if resolved:
            det_conds += [
                func.lower(Detection.class_label) == resolved,
                func.lower(Detection.display_label) == resolved,
            ]
        det_q = select(Detection.scene_id).where(
            Detection.is_hidden.is_(False), or_(*det_conds)
        )
        if min_confidence is not None:
            det_q = det_q.where(Detection.confidence >= min_confidence)
        meta_q = select(Scene.id).where(
            or_(
                func.lower(func.coalesce(Scene.title, "")).like(like),
                func.lower(func.coalesce(Scene.note, "")).like(like),
                Scene.id.in_(
                    select(SceneTag.scene_id)
                    .join(Tag, Tag.id == SceneTag.tag_id)
                    .where(func.lower(Tag.display).like(like))
                ),
            )
        )
        candidate_ids = set(session.scalars(det_q)) | set(session.scalars(meta_q))
        if not candidate_ids:
            return {
                "query": query,
                "resolved_category": resolved,
                "supported": bool(resolved),
                "items": [],
                "total": 0,
            }
        scenes = list(
            session.scalars(
                select(Scene)
                .where(Scene.id.in_(candidate_ids))
                .options(
                    selectinload(Scene.detections),
                    selectinload(Scene.tags),
                )
            )
        )
        for scene in scenes:
            when = _aware(scene.captured_at or scene.created_at)
            if from_dt and when and when < from_dt:
                continue
            if to_dt and when and when > to_dt:
                continue
            summary = serialize_scene_summary(scene)
            if wanted_tag and wanted_tag not in [
                normalize_term(t) for t in summary["tags"]
            ]:
                continue

            visible = [
                d for d in list(scene.detections or [])
                if not d.is_hidden
                and (min_confidence is None or float(d.confidence) >= min_confidence)
            ]

            # -- category / label evidence ------------------------------
            evidence = None
            if resolved:
                matches = [
                    d for d in visible
                    if resolve_category(d.class_label) == resolved
                    or resolve_category(d.display_label) == resolved
                    or normalize_term(d.display_label) == normalize_term(resolved)
                ]
                if matches:
                    evidence = max(matches, key=lambda d: float(d.confidence))
            if evidence is None:
                # User-edited / literal display-label match (e.g. "keys"
                # renamed by the user) — real evidence, not a guess.
                label_matches = [
                    d for d in visible
                    if needle and needle in normalize_term(d.display_label)
                ]
                if label_matches:
                    evidence = max(label_matches, key=lambda d: float(d.confidence))

            # -- metadata match -----------------------------------------
            reasons: list[str] = []
            if evidence is not None:
                pct = round(float(evidence.confidence) * 100)
                reasons.append(
                    f"Detected as '{evidence.display_label}' ({pct}% confidence) "
                    "in this saved scene"
                )
            title_hit = needle in normalize_term(scene.title) if scene.title else False
            note_hit = needle in normalize_term(scene.note) if scene.note else False
            tag_hits = [t for t in summary["tags"] if needle in normalize_term(t)]
            if title_hit:
                reasons.append(f"Title matches '{query}'")
            if note_hit:
                reasons.append(f"Note matches '{query}'")
            for tag_hit in tag_hits:
                reasons.append(f"Tagged '{tag_hit}'")
            if title_hit or note_hit or tag_hits:
                metadata_match_found = True

            if evidence is None and not (title_hit or note_hit or tag_hits):
                continue

            results.append({
                "scene": summary,
                "detection": serialize_detection(evidence) if evidence else None,
                "match_reason": "; ".join(reasons),
                "_evidence_confidence": (
                    float(evidence.confidence) if evidence else -1.0
                ),
                "_when": when,
            })

    supported = bool(resolved) or metadata_match_found or any(
        r["detection"] is not None for r in results
    )

    # Category evidence first (strongest first), then most recent.
    results.sort(
        key=lambda r: (
            r["detection"] is not None,
            r["_evidence_confidence"],
            r["_when"].timestamp() if r["_when"] else 0.0,
        ),
        reverse=True,
    )
    total = len(results)
    page = results[offset:offset + limit]
    for item in page:
        item.pop("_evidence_confidence", None)
        item.pop("_when", None)

    return {
        "query": query,
        "resolved_category": resolved,
        "supported": supported,
        "items": page,
        "total": total,
    }
