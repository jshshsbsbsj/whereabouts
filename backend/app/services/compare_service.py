"""Scene comparison service (PRD Agent 23).

Category-level comparison only: counts of *visible* detections grouped
by lowercased ``display_label`` in scene A vs scene B.  The summary
and caveat copy deliberately never claims the same physical object
moved/appeared/disappeared — "not detected in B" is the strongest
statement the evidence supports.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from . import api_error, open_session
from .scene_service import serialize_scene_summary

__all__ = ["compare_scenes", "COMPARE_CAVEAT"]

COMPARE_CAVEAT = (
    "Category-level comparison only: counts describe detected categories "
    "in two saved scenes, not the same physical objects. "
    "'Not detected' does not mean an item is gone — it may have been "
    "missed by the model, hidden, or outside the frame."
)


def _counts(scene: Any) -> dict[str, list[float]]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for det in list(scene.detections or []):
        if det.is_hidden:
            continue
        label = str(det.display_label).strip().lower()
        if label:
            grouped[label].append(float(det.confidence))
    return dict(grouped)


def _avg(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def compare_scenes(state: Any, scene_a_id: str, scene_b_id: str) -> dict[str, Any]:
    from app.db.models import Scene

    if not scene_a_id or not scene_b_id:
        raise api_error(
            422, "validation_error", "scene_a_id and scene_b_id are required."
        )
    with open_session(state) as session:
        scene_a = session.get(Scene, str(scene_a_id))
        if scene_a is None:
            raise api_error(404, "scene_not_found", "Scene A not found.")
        scene_b = session.get(Scene, str(scene_b_id))
        if scene_b is None:
            raise api_error(404, "scene_not_found", "Scene B not found.")

        counts_a = _counts(scene_a)
        counts_b = _counts(scene_b)
        summary_a = serialize_scene_summary(scene_a)
        summary_b = serialize_scene_summary(scene_b)

    rows: list[dict[str, Any]] = []
    tallies = {"appeared": 0, "not_detected_in_b": 0, "increased": 0,
               "decreased": 0, "unchanged": 0}
    for label in sorted(set(counts_a) | set(counts_b)):
        a_values = counts_a.get(label, [])
        b_values = counts_b.get(label, [])
        count_a, count_b = len(a_values), len(b_values)
        if count_a == 0 and count_b > 0:
            row_state = "appeared"
        elif count_a > 0 and count_b == 0:
            row_state = "not_detected_in_b"
        elif count_b > count_a:
            row_state = "increased"
        elif count_b < count_a:
            row_state = "decreased"
        else:
            row_state = "unchanged"
        tallies[row_state] += 1
        rows.append({
            "label": label,
            "count_a": count_a,
            "count_b": count_b,
            "delta": count_b - count_a,
            "state": row_state,
            "avg_confidence_a": _avg(a_values),
            "avg_confidence_b": _avg(b_values),
        })

    # Changed categories first (largest movement), then alphabetical.
    rows.sort(key=lambda r: (r["state"] == "unchanged", -abs(r["delta"]),
                             -max(r["count_a"], r["count_b"]), r["label"]))

    title_a = summary_a["title"] or "the earlier scene"
    title_b = summary_b["title"] or "the later scene"
    if not rows:
        summary = (
            f"No visible detections in either '{title_a}' or '{title_b}', "
            "so there is nothing to compare yet."
        )
    else:
        parts: list[str] = []
        if tallies["appeared"]:
            parts.append(
                f"{tallies['appeared']} "
                f"{'category was' if tallies['appeared'] == 1 else 'categories were'} "
                f"detected in '{title_b}' but not in '{title_a}'"
            )
        if tallies["not_detected_in_b"]:
            parts.append(
                f"{tallies['not_detected_in_b']} "
                f"{'category was' if tallies['not_detected_in_b'] == 1 else 'categories were'} "
                f"detected in '{title_a}' but not detected in '{title_b}'"
            )
        if tallies["increased"]:
            parts.append(f"{tallies['increased']} increased in count")
        if tallies["decreased"]:
            parts.append(f"{tallies['decreased']} decreased in count")
        if tallies["unchanged"]:
            parts.append(f"{tallies['unchanged']} unchanged")
        summary = (
            f"Comparing '{title_a}' with '{title_b}': "
            + "; ".join(parts) + "."
        )

    return {
        "a": summary_a,
        "b": summary_b,
        "rows": rows,
        "summary": summary,
        "caveat": COMPARE_CAVEAT,
    }
