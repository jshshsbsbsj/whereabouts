"""API scene lifecycle tests (PRD 36): upload -> poll -> completed,
list/search-adjacent filters, edit, hide/rename detections, delete,
retry (success and failure-preserves-results), images, insights,
cache cleanup and delete-all.

All processing uses the deterministic fake provider (book 0.92,
cup 0.88) in an isolated temp data dir — see conftest.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from conftest import API, assert_error, jpeg_bytes, make_image_bytes, wait_for_status

SCENE_SUMMARY_KEYS = {
    "id", "title", "note", "tags", "captured_at", "created_at", "status",
    "detection_count", "top_labels", "width", "height", "provider_id",
    "model_name", "is_demo", "media_type", "place_id", "place_name",
    "duration_ms", "frame_count",
}
DETECTION_KEYS = {
    "id", "scene_id", "class_label", "display_label", "confidence",
    "x1", "y1", "x2", "y2", "is_hidden", "is_user_edited",
    "frame_timestamp_ms", "source",
}


# ---------------------------------------------------------------------------
# Health / system / model
# ---------------------------------------------------------------------------

def test_health_reports_ok_and_fake_provider(client):
    payload = client.get(f"{API}/health").json()
    assert payload["status"] == "ok"
    assert payload["database"] == "ok"
    assert payload["storage"] == "ok"
    assert payload["version"]
    assert payload["model"] == {
        "provider": "fake",
        "state": "ready",
        "name": "Fake (tests only)",
    }


def test_system_info_contract(client):
    payload = client.get(f"{API}/system/info").json()
    assert payload["supported_formats"] == ["jpeg", "png", "webp"]
    assert payload["local_only"] is True
    assert payload["data_dir_name"] == "data"  # name only, never a path
    assert len(payload["categories"]) == 80
    assert len(set(payload["categories"])) == 80


def test_model_status_fake_is_honestly_labelled(client):
    payload = client.get(f"{API}/model/status").json()
    assert payload["provider_id"] == "fake"
    assert payload["state"] == "ready"
    assert "not a real model" in payload["detail"]


def test_root_endpoint(client):
    payload = client.get("/").json()
    assert payload["name"] == "WHEREABOUTS"
    assert payload["local_only"] is True
    assert payload["api"] == API


# ---------------------------------------------------------------------------
# Upload -> poll -> completed
# ---------------------------------------------------------------------------

def test_upload_returns_202_pending_scene(client, upload_scene):
    created = upload_scene(
        title="Desk", note="morning", tags="office, desk",
        captured_at="2026-12-20T10:00:00Z",
    )
    assert set(created) == SCENE_SUMMARY_KEYS | {
        "detections", "processing_error_code", "inference_ms", "frames",
    }
    uuid.UUID(created["id"])  # server-generated UUID, not client input
    assert created["status"] == "pending"
    assert created["title"] == "Desk"
    assert created["note"] == "morning"
    assert created["tags"] == ["desk", "office"]
    assert created["captured_at"] == "2026-12-20T10:00:00Z"
    assert created["created_at"].endswith("Z")
    assert (created["width"], created["height"]) == (320, 240)
    assert created["detection_count"] == 0
    assert created["detections"] == []
    assert created["is_demo"] is False


def test_upload_poll_until_completed_with_detections(client, upload_scene):
    created = upload_scene(title="Desk")
    detail = wait_for_status(client, created["id"])
    assert detail["status"] == "completed"
    assert detail["processing_error_code"] is None
    assert detail["inference_ms"] is not None and detail["inference_ms"] >= 0
    assert detail["provider_id"] == "fake"
    assert detail["detection_count"] == 2
    assert detail["top_labels"] == ["book", "cup"]

    by_label = {d["class_label"]: d for d in detail["detections"]}
    assert set(by_label) == {"book", "cup"}  # fake provider's fixed output
    assert by_label["book"]["confidence"] == pytest.approx(0.92)
    assert by_label["cup"]["confidence"] == pytest.approx(0.88)
    for detection in detail["detections"]:
        assert set(detection) == DETECTION_KEYS
        assert detection["scene_id"] == created["id"]
        assert detection["display_label"] == detection["class_label"]
        assert detection["is_hidden"] is False
        assert detection["is_user_edited"] is False
        assert 0.0 <= detection["confidence"] <= 1.0
        assert 0.0 <= detection["x1"] < detection["x2"] <= 1.0
        assert 0.0 <= detection["y1"] < detection["y2"] <= 1.0
    # Sorted by descending confidence.
    confidences = [d["confidence"] for d in detail["detections"]]
    assert confidences == sorted(confidences, reverse=True)


@pytest.mark.parametrize(
    "fmt,filename,content_type",
    [
        ("JPEG", "a.jpg", "image/jpeg"),
        ("PNG", "a.png", "image/png"),
        ("WEBP", "a.webp", "image/webp"),
    ],
)
def test_upload_supported_formats(client, upload_scene, fmt, filename, content_type):
    created = upload_scene(
        raw=make_image_bytes(fmt), filename=filename, content_type=content_type
    )
    detail = wait_for_status(client, created["id"])
    assert detail["status"] == "completed"
    assert detail["detection_count"] == 2


def test_upload_format_sniffed_not_trusted_from_filename(client, upload_scene):
    # PNG bytes named .jpg are still accepted (content wins over name).
    created = upload_scene(raw=make_image_bytes("PNG"), filename="lying.jpg")
    assert wait_for_status(client, created["id"])["status"] == "completed"


def test_upload_tags_deduped_and_normalized(client, upload_scene):
    created = upload_scene(tags=" Office ,office,  Desk  Lamp ,,")
    assert created["tags"] == ["Desk Lamp", "Office"]


@pytest.mark.parametrize(
    "raw,filename,status,code",
    [
        (b"", "a.jpg", 422, "invalid_image"),
        (b"this is not an image", "a.jpg", 422, "invalid_image"),
        (make_image_bytes("GIF"), "a.gif", 415, "unsupported_image"),
        (make_image_bytes("BMP"), "a.bmp", 415, "unsupported_image"),
    ],
)
def test_upload_rejects_invalid_images(client, raw, filename, status, code):
    response = client.post(
        f"{API}/scenes", files={"file": (filename, raw, "application/octet-stream")}
    )
    assert_error(response, status, code)
    assert client.get(f"{API}/scenes").json()["total"] == 0  # nothing stored


def test_upload_rejects_bad_captured_at_and_oversized_title(client):
    response = client.post(
        f"{API}/scenes",
        files={"file": ("a.jpg", jpeg_bytes(), "image/jpeg")},
        data={"captured_at": "yesterday-ish"},
    )
    assert_error(response, 422, "validation_error")

    response = client.post(
        f"{API}/scenes",
        files={"file": ("a.jpg", jpeg_bytes(), "image/jpeg")},
        data={"title": "x" * 201},
    )
    assert_error(response, 422, "validation_error")
    assert client.get(f"{API}/scenes").json()["total"] == 0


def test_many_uploads_all_eventually_complete(client, upload_scene):
    # More scenes than the bounded queue depth (8): overflow must be
    # picked up from persisted pending jobs, never lost.
    ids = [upload_scene(title=f"scene-{i}")["id"] for i in range(10)]
    for scene_id in ids:
        assert wait_for_status(client, scene_id)["status"] == "completed"
    assert client.get(f"{API}/scenes").json()["total"] == 10


# ---------------------------------------------------------------------------
# List / get / patch / delete
# ---------------------------------------------------------------------------

def test_list_scenes_filters_sort_and_pagination(client, completed_scene):
    older = completed_scene(
        title="Kitchen shelf", tags="kitchen", captured_at="2026-12-01T09:00:00Z"
    )
    newer = completed_scene(
        title="Office desk", tags="office", captured_at="2026-12-20T09:00:00Z"
    )

    payload = client.get(f"{API}/scenes").json()
    assert payload["total"] == 2
    assert [item["id"] for item in payload["items"]] == [newer["id"], older["id"]]
    assert set(payload["items"][0]) == SCENE_SUMMARY_KEYS

    oldest = client.get(f"{API}/scenes", params={"sort": "oldest"}).json()
    assert [item["id"] for item in oldest["items"]] == [older["id"], newer["id"]]

    by_q = client.get(f"{API}/scenes", params={"q": "kitchen"}).json()
    assert [item["id"] for item in by_q["items"]] == [older["id"]]

    by_label = client.get(f"{API}/scenes", params={"q": "book"}).json()
    assert by_label["total"] == 2  # detection labels are searchable here

    by_tag = client.get(f"{API}/scenes", params={"tag": "OFFICE"}).json()
    assert [item["id"] for item in by_tag["items"]] == [newer["id"]]

    by_status = client.get(f"{API}/scenes", params={"status": "completed"}).json()
    assert by_status["total"] == 2
    assert client.get(f"{API}/scenes", params={"status": "failed"}).json()["total"] == 0

    page = client.get(f"{API}/scenes", params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 2
    assert [item["id"] for item in page["items"]] == [older["id"]]


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"sort": "random"},
        {"status": "exploded"},
    ],
)
def test_list_scenes_rejects_bad_params(client, params):
    assert_error(client.get(f"{API}/scenes", params=params), 422, "validation_error")


def test_get_missing_scene_is_structured_404(client):
    assert_error(client.get(f"{API}/scenes/{uuid.uuid4()}"), 404, "scene_not_found")
    assert_error(client.get(f"{API}/scenes/not-a-scene"), 404, "scene_not_found")


def test_patch_scene_title_note_tags(client, completed_scene):
    scene = completed_scene(title="Before", tags="old")
    response = client.patch(
        f"{API}/scenes/{scene['id']}",
        json={"title": "After", "note": "new note", "tags": ["Fresh", "fresh"]},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["title"] == "After"
    assert payload["note"] == "new note"
    assert payload["tags"] == ["Fresh"]
    # Detections untouched by metadata edits.
    assert payload["detection_count"] == 2


def test_patch_scene_rejects_unknown_fields_and_missing_scene(client, completed_scene):
    scene = completed_scene()
    # Status/provider are server-owned; clients cannot forge them.
    assert_error(
        client.patch(f"{API}/scenes/{scene['id']}", json={"status": "completed"}),
        422, "validation_error",
    )
    assert_error(
        client.patch(f"{API}/scenes/{uuid.uuid4()}", json={"title": "x"}),
        404, "scene_not_found",
    )


def test_delete_scene_removes_row_and_files(client, completed_scene, data_dir: Path):
    scene = completed_scene()
    scene_id = scene["id"]
    for sub in ("library", "thumbnails", "annotated"):
        assert (data_dir / sub / f"{scene_id}.jpg").is_file()

    response = client.delete(f"{API}/scenes/{scene_id}")
    assert response.status_code == 200
    assert response.json() == {"deleted": True}

    assert_error(client.get(f"{API}/scenes/{scene_id}"), 404, "scene_not_found")
    assert client.get(f"{API}/scenes").json()["total"] == 0
    for sub in ("library", "thumbnails", "annotated"):
        assert not (data_dir / sub / f"{scene_id}.jpg").exists()
    # Second delete is a clean 404, not a 500.
    assert_error(client.delete(f"{API}/scenes/{scene_id}"), 404, "scene_not_found")


# ---------------------------------------------------------------------------
# Detection edit / hide
# ---------------------------------------------------------------------------

def test_hide_detection_updates_counts_and_search(client, completed_scene):
    scene = completed_scene()
    cup = next(d for d in scene["detections"] if d["class_label"] == "cup")

    response = client.patch(
        f"{API}/detections/{cup['id']}", json={"is_hidden": True}
    )
    assert response.status_code == 200, response.text
    assert response.json()["is_hidden"] is True

    detail = client.get(f"{API}/scenes/{scene['id']}").json()
    assert detail["detection_count"] == 1  # visible only
    assert detail["top_labels"] == ["book"]
    # Hidden detections remain in the detail payload (recoverable).
    hidden = next(d for d in detail["detections"] if d["id"] == cup["id"])
    assert hidden["is_hidden"] is True

    search = client.get(f"{API}/search", params={"q": "cup"}).json()
    assert search["total"] == 0  # hidden evidence is not searchable

    # Unhide restores visibility.
    client.patch(f"{API}/detections/{cup['id']}", json={"is_hidden": False})
    assert client.get(f"{API}/scenes/{scene['id']}").json()["detection_count"] == 2


def test_rename_detection_keeps_class_label(client, completed_scene):
    scene = completed_scene()
    book = next(d for d in scene["detections"] if d["class_label"] == "book")

    response = client.patch(
        f"{API}/detections/{book['id']}", json={"display_label": "  my   notebook "}
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["display_label"] == "my notebook"  # whitespace collapsed
    assert payload["class_label"] == "book"  # model category is immutable
    assert payload["is_user_edited"] is True

    # Searchable by the user's label and still by the model category.
    by_user = client.get(f"{API}/search", params={"q": "my notebook"}).json()
    assert by_user["total"] == 1
    by_class = client.get(f"{API}/search", params={"q": "book"}).json()
    assert by_class["total"] == 1


def test_patch_detection_validation(client, completed_scene):
    scene = completed_scene()
    detection_id = scene["detections"][0]["id"]
    assert_error(
        client.patch(f"{API}/detections/{detection_id}", json={"confidence": 0.1}),
        422, "validation_error",
    )
    assert_error(
        client.patch(f"{API}/detections/{detection_id}", json={"display_label": "  "}),
        422, "validation_error",
    )
    assert_error(
        client.patch(f"{API}/detections/{detection_id}", json={"is_hidden": "yes"}),
        422, "validation_error",
    )
    assert_error(
        client.patch(f"{API}/detections/{uuid.uuid4()}", json={"is_hidden": True}),
        404, "detection_not_found",
    )


# ---------------------------------------------------------------------------
# Retry
# ---------------------------------------------------------------------------

def test_retry_completed_scene_reprocesses(client, completed_scene):
    scene = completed_scene()
    old_ids = {d["id"] for d in scene["detections"]}

    response = client.post(f"{API}/scenes/{scene['id']}/retry")
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "pending"
    # Previous detections are still present until the retry succeeds.
    assert {d["id"] for d in response.json()["detections"]} == old_ids

    detail = wait_for_status(client, scene["id"])
    assert detail["status"] == "completed"
    assert detail["detection_count"] == 2
    assert {d["class_label"] for d in detail["detections"]} == {"book", "cup"}


def test_retry_failure_preserves_previous_detections(
    client, completed_scene, monkeypatch
):
    scene = completed_scene()
    old_ids = {d["id"] for d in scene["detections"]}

    provider = client.app.state.provider_getter()

    def boom(*args, **kwargs):
        raise RuntimeError("simulated inference failure")

    monkeypatch.setattr(provider, "detect", boom)
    assert client.post(f"{API}/scenes/{scene['id']}/retry").status_code == 202
    detail = wait_for_status(client, scene["id"], statuses=("failed",))
    assert detail["status"] == "failed"
    assert detail["processing_error_code"]
    # The failed retry must not destroy the earlier evidence.
    assert {d["id"] for d in detail["detections"]} == old_ids
    assert detail["detection_count"] == 2

    monkeypatch.undo()
    assert client.post(f"{API}/scenes/{scene['id']}/retry").status_code == 202
    assert wait_for_status(client, scene["id"])["status"] == "completed"


def test_retry_missing_scene_404(client):
    assert_error(
        client.post(f"{API}/scenes/{uuid.uuid4()}/retry"), 404, "scene_not_found"
    )


# ---------------------------------------------------------------------------
# Images / insights / cleanup / delete-all
# ---------------------------------------------------------------------------

def test_scene_image_variants_are_jpeg(client, completed_scene):
    scene = completed_scene()
    for path, params in [
        (f"{API}/scenes/{scene['id']}/image", {}),
        (f"{API}/scenes/{scene['id']}/image", {"variant": "normalized"}),
        (f"{API}/scenes/{scene['id']}/image", {"variant": "annotated"}),
        (f"{API}/scenes/{scene['id']}/thumbnail", {}),
    ]:
        response = client.get(path, params=params)
        assert response.status_code == 200, (path, params, response.text[:200])
        assert response.headers["content-type"].startswith("image/jpeg")
        assert response.content[:2] == b"\xff\xd8"  # JPEG magic
        assert len(response.content) > 100


def test_scene_image_bad_variant_and_missing_scene(client, completed_scene):
    scene = completed_scene()
    assert_error(
        client.get(f"{API}/scenes/{scene['id']}/image", params={"variant": "raw"}),
        422, "validation_error",
    )
    assert_error(
        client.get(f"{API}/scenes/{uuid.uuid4()}/image"), 404, "scene_not_found"
    )
    assert_error(
        client.get(f"{API}/scenes/{uuid.uuid4()}/thumbnail"), 404, "scene_not_found"
    )


def test_insights_summary(client, completed_scene):
    completed_scene(title="One")
    completed_scene(title="Two")
    payload = client.get(f"{API}/insights/summary").json()
    assert payload["total_scenes"] == 2
    assert payload["total_detections"] == 4
    assert payload["scenes_this_week"] == 2
    assert payload["pending_jobs"] == 0
    top = {entry["label"]: entry["count"] for entry in payload["top_categories"]}
    assert top == {"book": 2, "cup": 2}
    recent = {entry["label"] for entry in payload["recent_categories"]}
    assert recent == {"book", "cup"}
    storage = payload["storage"]
    assert storage["library_bytes"] > 0
    assert storage["thumbnails_bytes"] > 0
    assert storage["annotated_bytes"] > 0
    assert storage["total_bytes"] >= storage["library_bytes"]


def test_cleanup_cache_never_touches_library(client, completed_scene, data_dir: Path):
    scene = completed_scene()
    junk = data_dir / "cache" / "junk.bin"
    junk.write_bytes(b"x" * 2048)
    orphan_thumb = data_dir / "thumbnails" / f"{uuid.uuid4()}.jpg"
    orphan_thumb.write_bytes(b"orphan")

    response = client.post(f"{API}/storage/cleanup-cache")
    assert response.status_code == 200, response.text
    assert response.json()["removed_bytes"] >= 2048 + len(b"orphan")
    assert not junk.exists()
    assert not orphan_thumb.exists()
    # Real scene files survive cleanup.
    assert (data_dir / "library" / f"{scene['id']}.jpg").is_file()
    assert (data_dir / "thumbnails" / f"{scene['id']}.jpg").is_file()
    assert client.get(f"{API}/scenes/{scene['id']}/image").status_code == 200


def test_delete_all_wipes_scenes_keeps_settings_and_backups(
    client, completed_scene, data_dir: Path
):
    completed_scene(title="Doomed")
    client.patch(f"{API}/settings", json={"confidence_threshold": 0.5})
    backup = client.post(f"{API}/backup/export").json()
    assert (data_dir / "backups" / backup["filename"]).is_file()

    response = client.request("DELETE", f"{API}/data/all", json={"confirm": "DELETE"})
    assert response.status_code == 200, response.text
    assert response.json() == {"deleted": True}

    assert client.get(f"{API}/scenes").json()["total"] == 0
    assert list((data_dir / "library").iterdir()) == []
    # Settings and backup archives are explicitly kept.
    assert client.get(f"{API}/settings").json()["confidence_threshold"] == 0.5
    assert (data_dir / "backups" / backup["filename"]).is_file()

    # App remains fully usable afterwards.
    scene = completed_scene(title="Phoenix")
    assert scene["status"] == "completed"
