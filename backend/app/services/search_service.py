"""Search service (category search + free-text semantic search).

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
- V2 semantic hits (only when the CLIP model is installed, ready and
  ``semantic_enabled``) rank scenes/detection crops by cosine
  similarity to the free-text query.  Similarity is not presence and
  not identity: ``match_kind='semantic'``, ``score`` is the raw
  cosine (never a percentage), and the reason says so.  Ordering:
  category/metadata evidence first (strongest first), then semantic
  hits by score; a scene appears once (category evidence wins).
  ``supported`` is true whenever semantic search is active, even if
  the query resolves to no COCO category.
"""

from __future__ import annotations

from datetime import timezone
from typing import Any

from . import api_error, normalize_term, open_session, parse_datetime, resolve_category
from .scene_service import serialize_detection, serialize_scene_summary

__all__ = ["search", "SEMANTIC_SCORE_FLOOR"]

#: Minimum cosine similarity for a semantic hit.  CLIP cosines for
#: real matches live roughly in 0.1-0.35 (docs/SEMANTIC_MODEL.md);
#: 0.24 chosen from live E2E 2026-12-26: 'two cats on a blanket'
#: scored 0.288 (true hit) while 'blue notebook' scored 0.217 on a
#: cat photo (false hit) — floor sits between. Still not a validated
#: presence threshold; hits are ranked, worded as similarity only.
SEMANTIC_SCORE_FLOOR = 0.24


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
        scenes = list(
            session.scalars(
                select(Scene)
                .where(Scene.id.in_(candidate_ids))
                .options(
                    selectinload(Scene.detections),
                    selectinload(Scene.tags),
                )
            )
        ) if candidate_ids else []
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
                "match_kind": "category",
                "score": None,
                "timestamp_ms": (
                    int(evidence.frame_timestamp_ms)
                    if evidence is not None
                    and getattr(evidence, "frame_timestamp_ms", None) is not None
                    else None
                ),
                "_evidence_confidence": (
                    float(evidence.confidence) if evidence else -1.0
                ),
                "_when": when,
            })

        # -- semantic (free-text similarity) hits ----------------------
        semantic_results: list[dict[str, Any]] = []
        semantic_is_active = False
        from .settings_service import semantic_active

        embedder = semantic_active(state)
        if embedder is not None:
            semantic_is_active = True
            try:
                semantic_results = _semantic_hits(
                    session, embedder, query,
                    exclude_scene_ids={r["scene"]["id"] for r in results},
                    min_confidence=min_confidence,
                    wanted_tag=wanted_tag,
                    from_dt=from_dt, to_dt=to_dt,
                )
            except Exception:
                # Embedding failure must not break category search;
                # semantic simply contributes no hits this time.
                semantic_results = []

    supported = bool(resolved) or metadata_match_found or semantic_is_active or any(
        r["detection"] is not None for r in results
    )

    # Category evidence first (strongest first), then most recent;
    # semantic hits after, by similarity score then recency.
    results.sort(
        key=lambda r: (
            r["detection"] is not None,
            r["_evidence_confidence"],
            r["_when"].timestamp() if r["_when"] else 0.0,
        ),
        reverse=True,
    )
    semantic_results.sort(
        key=lambda r: (
            r["score"] if r["score"] is not None else -1.0,
            r["_when"].timestamp() if r["_when"] else 0.0,
        ),
        reverse=True,
    )
    merged = results + semantic_results
    total = len(merged)
    page = merged[offset:offset + limit]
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


# ---------------------------------------------------------------------------
# Semantic hits (V2)
# ---------------------------------------------------------------------------

def _decode_vector(blob: Any, dim: int):
    """float32-LE blob -> normalized numpy vector, or None if unusable."""
    import numpy as np

    if not blob:
        return None
    try:
        vector = np.frombuffer(bytes(blob), dtype="<f4").astype(np.float64)
    except Exception:
        return None
    if vector.size != dim or not np.all(np.isfinite(vector)):
        return None
    norm = float(np.linalg.norm(vector))
    if norm <= 0:
        return None
    return vector / norm


def _semantic_hits(
    session: Any,
    embedder: Any,
    query: str,
    *,
    exclude_scene_ids: set[str],
    min_confidence: float | None,
    wanted_tag: str,
    from_dt: Any,
    to_dt: Any,
) -> list[dict[str, Any]]:
    """Best semantic hit per scene above the floor, contract-shaped.

    Compares the query embedding against per-detection crop
    embeddings and whole-scene embeddings; the higher cosine wins
    for that scene (a detection hit carries its box + video
    timestamp, a scene hit carries neither).
    """
    import numpy as np
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.db.models import Detection, Scene, SceneEmbedding

    query_vector = np.asarray(embedder.embed_text(query), dtype=np.float64).ravel()
    if query_vector.size == 0 or not np.all(np.isfinite(query_vector)):
        return []
    norm = float(np.linalg.norm(query_vector))
    if norm <= 0:
        return []
    query_vector = query_vector / norm
    dim = int(query_vector.size)

    # scene_id -> (score, detection row | None)
    best: dict[str, tuple[float, Any]] = {}

    det_q = select(Detection).where(
        Detection.embedding.is_not(None), Detection.is_hidden.is_(False)
    )
    if min_confidence is not None:
        det_q = det_q.where(Detection.confidence >= min_confidence)
    for det in session.scalars(det_q):
        vector = _decode_vector(det.embedding, dim)
        if vector is None:
            continue
        score = float(vector @ query_vector)
        scene_id = str(det.scene_id)
        if score >= SEMANTIC_SCORE_FLOOR and (
            scene_id not in best or score > best[scene_id][0]
        ):
            best[scene_id] = (score, det)

    for row in session.scalars(select(SceneEmbedding)):
        vector = _decode_vector(row.embedding, dim)
        if vector is None:
            continue
        score = float(vector @ query_vector)
        scene_id = str(row.scene_id)
        if score >= SEMANTIC_SCORE_FLOOR and (
            scene_id not in best or score > best[scene_id][0]
        ):
            best[scene_id] = (score, None)

    scene_ids = [sid for sid in best if sid not in exclude_scene_ids]
    if not scene_ids:
        return []
    scenes = {
        str(scene.id): scene
        for scene in session.scalars(
            select(Scene)
            .where(Scene.id.in_(scene_ids))
            .options(selectinload(Scene.detections), selectinload(Scene.tags))
        )
    }

    items: list[dict[str, Any]] = []
    for scene_id in scene_ids:
        scene = scenes.get(scene_id)
        if scene is None:
            continue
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
        score, det = best[scene_id]
        rounded = round(score, 3)
        items.append({
            "scene": summary,
            "detection": serialize_detection(det) if det is not None else None,
            "match_reason": (
                f"Visually similar to '{query}' (similarity {rounded:.2f}) "
                "in this saved scene — similarity is not proof the "
                "object is present."
            ),
            "match_kind": "semantic",
            "score": rounded,
            "timestamp_ms": (
                int(det.frame_timestamp_ms)
                if det is not None
                and getattr(det, "frame_timestamp_ms", None) is not None
                else None
            ),
            "_evidence_confidence": -1.0,
            "_when": when,
        })
    return items
