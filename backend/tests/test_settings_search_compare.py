"""Settings / search / compare unit+API tests (PRD 36/48).

Settings validation is exercised both at the service boundary and via
the API (including that a changed confidence threshold really reaches
the worker). Search covers alias resolution, honest unsupported terms,
metadata/label evidence, filters and pagination. Compare covers every
row state plus the category-level caveat copy.
"""

from __future__ import annotations

import uuid

import pytest

from app.core.errors import ApiError
from app.services.settings_service import DEFAULT_SETTINGS, validate_settings_patch
from conftest import API, assert_error, wait_for_status


# ---------------------------------------------------------------------------
# Settings service unit tests
# ---------------------------------------------------------------------------

def test_default_settings_match_contract():
    assert DEFAULT_SETTINGS == {
        "confidence_threshold": 0.35,
        "inference_size": 416,
        "model_variant": "nano",
        "theme": "light",
        "reduced_motion": False,
        "max_upload_mb": 25,
        "semantic_enabled": True,
    }


def test_validate_settings_patch_accepts_and_coerces():
    assert validate_settings_patch({}) == {}
    assert validate_settings_patch(None) == {}
    assert validate_settings_patch({"confidence_threshold": None}) == {}  # unchanged
    cleaned = validate_settings_patch({
        "confidence_threshold": 0.5,
        "inference_size": 512,
        "model_variant": "tiny",
        "theme": "light",
        "reduced_motion": True,
        "max_upload_mb": 50,
    })
    assert cleaned == {
        "confidence_threshold": 0.5,
        "inference_size": 512,
        "model_variant": "tiny",
        "theme": "light",
        "reduced_motion": True,
        "max_upload_mb": 50,
    }


@pytest.mark.parametrize(
    "patch",
    [
        {"confidence_threshold": 0.01},
        {"confidence_threshold": 0.99},
        {"confidence_threshold": "high"},
        {"confidence_threshold": True},     # bool is not a number here
        {"inference_size": 400},
        {"inference_size": "416"},
        {"inference_size": True},
        {"model_variant": "huge"},
        {"model_variant": "NANO"},
        {"theme": "neon"},
        {"reduced_motion": "yes"},
        {"reduced_motion": 1},
        {"max_upload_mb": 0},
        {"max_upload_mb": 101},
        {"max_upload_mb": 2.5},
        {"unknown_setting": 1},
        {"provider": "fake"},               # provider is not user-settable
    ],
)
def test_validate_settings_patch_rejects_bad_values(patch):
    with pytest.raises(ApiError) as excinfo:
        validate_settings_patch(patch)
    assert excinfo.value.status == 422
    assert excinfo.value.code == "validation_error"


def test_validate_settings_patch_rejects_non_object():
    with pytest.raises(ApiError):
        validate_settings_patch(["confidence_threshold"])


# ---------------------------------------------------------------------------
# Settings API
# ---------------------------------------------------------------------------

def test_settings_api_defaults_patch_and_persistence(client):
    assert client.get(f"{API}/settings").json() == DEFAULT_SETTINGS

    response = client.patch(
        f"{API}/settings",
        json={"confidence_threshold": 0.6, "reduced_motion": True},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["confidence_threshold"] == 0.6
    assert payload["reduced_motion"] is True
    assert payload["inference_size"] == 416  # untouched fields keep values

    # Persisted, not just echoed.
    assert client.get(f"{API}/settings").json() == payload

    # Empty / null patch is a no-op.
    assert client.patch(f"{API}/settings", json={}).json() == payload
    assert client.patch(
        f"{API}/settings", json={"confidence_threshold": None}
    ).json() == payload


@pytest.mark.parametrize(
    "patch",
    [
        {"confidence_threshold": 2},
        {"inference_size": 123},
        {"model_variant": "mega"},
        {"max_upload_mb": 0},
        {"evil": True},
    ],
)
def test_settings_api_rejects_invalid_patch_without_side_effects(client, patch):
    before = client.get(f"{API}/settings").json()
    assert_error(client.patch(f"{API}/settings", json=patch),
                 422, "validation_error")
    assert client.get(f"{API}/settings").json() == before


def test_confidence_threshold_reaches_the_worker(client, upload_scene):
    # Fake provider: book 0.92, cup 0.88.
    client.patch(f"{API}/settings", json={"confidence_threshold": 0.90})
    detail = wait_for_status(client, upload_scene(title="strict")["id"])
    assert [d["class_label"] for d in detail["detections"]] == ["book"]

    client.patch(f"{API}/settings", json={"confidence_threshold": 0.95})
    detail = wait_for_status(client, upload_scene(title="stricter")["id"])
    assert detail["status"] == "completed"
    assert detail["detections"] == []  # honestly empty, never fabricated
    assert detail["detection_count"] == 0


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

def test_search_by_category_alias_and_plural(client, completed_scene):
    scene = completed_scene(title="Desk")
    for query, resolved in [("book", "book"), ("mug", "cup"),
                            ("cups", "cup"), ("BOOKS", "book")]:
        payload = client.get(f"{API}/search", params={"q": query}).json()
        assert payload["query"] == query
        assert payload["resolved_category"] == resolved
        assert payload["supported"] is True
        assert payload["total"] == 1
        item = payload["items"][0]
        assert item["scene"]["id"] == scene["id"]
        assert item["detection"]["class_label"] == resolved
        assert "saved scene" in item["match_reason"]


def test_search_unsupported_term_is_honest(client, completed_scene):
    completed_scene(title="Desk")
    payload = client.get(f"{API}/search", params={"q": "keys"}).json()
    assert payload["resolved_category"] is None
    assert payload["supported"] is False
    assert payload["items"] == []
    assert payload["total"] == 0


def test_search_metadata_match_without_detection_evidence(client, completed_scene):
    scene = completed_scene(
        title="Keys by the door", note="spare set", tags="entryway"
    )
    payload = client.get(f"{API}/search", params={"q": "keys"}).json()
    # "keys" is not a model category, but the user's own title matches:
    # supported via metadata, with no detection claimed as evidence.
    assert payload["supported"] is True
    assert payload["resolved_category"] is None
    assert payload["total"] == 1
    assert payload["items"][0]["scene"]["id"] == scene["id"]
    assert payload["items"][0]["detection"] is None
    assert "Title matches" in payload["items"][0]["match_reason"]


def test_search_filters_min_confidence_tag_and_dates(client, completed_scene):
    old = completed_scene(
        title="Old desk", tags="office", captured_at="2026-11-01T10:00:00Z"
    )
    new = completed_scene(
        title="New desk", tags="home", captured_at="2026-12-20T10:00:00Z"
    )

    # cup is 0.88: excluded at min_confidence 0.9, included at 0.8.
    assert client.get(
        f"{API}/search", params={"q": "cup", "min_confidence": 0.9}
    ).json()["total"] == 0
    assert client.get(
        f"{API}/search", params={"q": "cup", "min_confidence": 0.8}
    ).json()["total"] == 2
    assert client.get(
        f"{API}/search", params={"q": "book", "min_confidence": 0.9}
    ).json()["total"] == 2

    by_tag = client.get(
        f"{API}/search", params={"q": "book", "tag": "office"}
    ).json()
    assert [i["scene"]["id"] for i in by_tag["items"]] == [old["id"]]

    from_dec = client.get(
        f"{API}/search", params={"q": "book", "from": "2026-12-01T00:00:00Z"}
    ).json()
    assert [i["scene"]["id"] for i in from_dec["items"]] == [new["id"]]

    until_nov = client.get(
        f"{API}/search", params={"q": "book", "to": "2026-11-30T23:59:59Z"}
    ).json()
    assert [i["scene"]["id"] for i in until_nov["items"]] == [old["id"]]


def test_search_pagination_and_validation(client, completed_scene):
    for index in range(3):
        completed_scene(title=f"Desk {index}")
    page = client.get(
        f"{API}/search", params={"q": "book", "limit": 2, "offset": 2}
    ).json()
    assert page["total"] == 3
    assert len(page["items"]) == 1

    assert client.get(f"{API}/search", params={"q": ""}).json()["total"] == 0
    assert_error(client.get(f"{API}/search"), 422, "validation_error")
    assert_error(
        client.get(f"{API}/search", params={"q": "book", "min_confidence": 2}),
        422, "validation_error",
    )
    assert_error(
        client.get(f"{API}/search", params={
            "q": "book",
            "from": "2026-12-31T00:00:00Z",
            "to": "2026-01-01T00:00:00Z",
        }),
        422, "validation_error",
    )


def test_search_injection_attempts_are_inert(client, completed_scene):
    completed_scene(title="Desk")
    for query in ["' OR 1=1 --", '"; DROP TABLE scenes; --', "%", "_"]:
        payload = client.get(f"{API}/search", params={"q": query}).json()
        assert payload["total"] == 0, query
    assert client.get(f"{API}/scenes").json()["total"] == 1  # table intact


# ---------------------------------------------------------------------------
# Compare
# ---------------------------------------------------------------------------

def compare(client, a_id, b_id):
    response = client.post(
        f"{API}/compare", json={"scene_a_id": a_id, "scene_b_id": b_id}
    )
    assert response.status_code == 200, response.text
    return response.json()


def rows_by_label(payload):
    return {row["label"]: row for row in payload["rows"]}


def test_compare_identical_scenes_unchanged_with_caveat(client, completed_scene):
    a = completed_scene(title="Monday desk")
    b = completed_scene(title="Tuesday desk")
    payload = compare(client, a["id"], b["id"])
    assert payload["a"]["id"] == a["id"]
    assert payload["b"]["id"] == b["id"]
    rows = rows_by_label(payload)
    assert set(rows) == {"book", "cup"}
    for row in rows.values():
        assert row["state"] == "unchanged"
        assert row["count_a"] == row["count_b"] == 1
        assert row["delta"] == 0
    assert rows["book"]["avg_confidence_a"] == pytest.approx(0.92)
    # Honest copy: category-level only, never identity/movement claims.
    assert "not the same physical objects" in payload["caveat"]
    assert "does not mean an item is gone" in payload["caveat"]
    assert "moved" not in payload["summary"]


def test_compare_hidden_detection_is_not_detected_in_b(client, completed_scene):
    a = completed_scene(title="A")
    b = completed_scene(title="B")
    cup_b = next(d for d in b["detections"] if d["class_label"] == "cup")
    client.patch(f"{API}/detections/{cup_b['id']}", json={"is_hidden": True})

    rows = rows_by_label(compare(client, a["id"], b["id"]))
    assert rows["cup"]["state"] == "not_detected_in_b"
    assert rows["cup"]["count_a"] == 1 and rows["cup"]["count_b"] == 0
    assert rows["cup"]["delta"] == -1
    assert rows["cup"]["avg_confidence_b"] is None
    assert rows["book"]["state"] == "unchanged"


def test_compare_renamed_detection_appears_as_new_label(client, completed_scene):
    a = completed_scene(title="A")
    b = completed_scene(title="B")
    book_b = next(d for d in b["detections"] if d["class_label"] == "book")
    client.patch(
        f"{API}/detections/{book_b['id']}", json={"display_label": "notebook"}
    )

    rows = rows_by_label(compare(client, a["id"], b["id"]))
    assert rows["notebook"]["state"] == "appeared"
    assert rows["notebook"]["count_a"] == 0 and rows["notebook"]["count_b"] == 1
    assert rows["book"]["state"] == "not_detected_in_b"


def test_compare_increased_and_decreased_counts(client, completed_scene):
    a = completed_scene(title="A")
    b = completed_scene(title="B")
    # Add a second visible "book" detection to B directly in the DB
    # (the fake provider cannot produce varying counts via the API).
    from app.db.models import Detection

    session_factory = client.app.state.session_factory
    with session_factory() as session:
        session.add(Detection(
            id=str(uuid.uuid4()), scene_id=b["id"], class_id=73,
            class_label="book", display_label="book", confidence=0.80,
            x1=0.5, y1=0.1, x2=0.9, y2=0.5,
            is_hidden=False, is_user_edited=False,
        ))
        session.commit()

    rows = rows_by_label(compare(client, a["id"], b["id"]))
    assert rows["book"]["state"] == "increased"
    assert (rows["book"]["count_a"], rows["book"]["count_b"]) == (1, 2)
    assert rows["book"]["delta"] == 1
    assert rows["book"]["avg_confidence_b"] == pytest.approx((0.92 + 0.80) / 2)

    rows = rows_by_label(compare(client, b["id"], a["id"]))
    assert rows["book"]["state"] == "decreased"
    assert rows["book"]["delta"] == -1


def test_compare_same_scene_and_missing_scene(client, completed_scene):
    scene = completed_scene()
    payload = compare(client, scene["id"], scene["id"])
    assert all(row["state"] == "unchanged" for row in payload["rows"])

    assert_error(
        client.post(f"{API}/compare",
                    json={"scene_a_id": scene["id"], "scene_b_id": str(uuid.uuid4())}),
        404, "scene_not_found",
    )
    assert_error(
        client.post(f"{API}/compare", json={"scene_a_id": scene["id"]}),
        422, "validation_error",
    )
