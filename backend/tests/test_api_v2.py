"""V2 backend API integration tests (Batch B1).

Covers: places CRUD via API, scene place assignment, video upload
end-to-end with the fake provider, video/frame endpoints, semantic
status/install failure, semantic search with an injected fake
embedder (known vectors — never presented as a real model), ingest
embeddings + backfill, settings ``small`` variant + semantic toggle,
model-status variants, and backup schema v2 / v1-restore acceptance.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import numpy as np
import pytest

from conftest import API, assert_error, jpeg_bytes, wait_for_status


# ---------------------------------------------------------------------------
# Fakes / helpers
# ---------------------------------------------------------------------------

class FakeEmbedder:
    """Deterministic embedder double: every image embeds to e0, the
    text query 'charger' also embeds to e0 (cosine 1.0), anything
    else to e1 (cosine 0.0, below the semantic floor)."""

    model_id = "fake-embedder"
    name = "Fake Embedder"
    license = "MIT"
    download_size_mb = 155.0

    def __init__(self, install_error: bool = False) -> None:
        self.install_error = install_error

    def health(self) -> dict:
        return {
            "state": "ready", "model_id": self.model_id, "name": self.name,
            "license": self.license,
            "download_size_mb": self.download_size_mb, "detail": "fake",
        }

    def install(self) -> dict:
        if self.install_error:
            raise RuntimeError("no network in tests")
        return self.health()

    @staticmethod
    def _vec(index: int) -> np.ndarray:
        vector = np.zeros(8, dtype=np.float32)
        vector[index] = 1.0
        return vector

    def embed_image(self, pil_image) -> np.ndarray:
        return self._vec(0)

    def embed_text(self, text: str) -> np.ndarray:
        return self._vec(0 if "charger" in text.lower() else 1)


def make_mp4_bytes(tmp_path: Path) -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not available")
    out = tmp_path / "clip.mp4"
    subprocess.run(
        [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=10",
         "-pix_fmt", "yuv420p", "-c:v", "libx264", str(out)],
        check=True, timeout=60,
    )
    return out.read_bytes()


def upload_video(client, raw: bytes, filename: str = "clip.mp4", **form):
    return client.post(
        f"{API}/scenes",
        files={"file": (filename, raw, "video/mp4")},
        data=form,
    )


# ---------------------------------------------------------------------------
# Places
# ---------------------------------------------------------------------------

def test_places_crud_via_api(client):
    created = client.post(f"{API}/places", json={"name": "Kitchen", "icon": "🍳"})
    assert created.status_code == 201, created.text
    place = created.json()
    assert place["name"] == "Kitchen"
    assert place["scene_count"] == 0
    assert place["last_scene_at"] is None

    duplicate = client.post(f"{API}/places", json={"name": " kitchen "})
    assert_error(duplicate, 409, "place_already_exists")

    listing = client.get(f"{API}/places").json()
    assert [p["id"] for p in listing["items"]] == [place["id"]]

    detail = client.get(f"{API}/places/{place['id']}").json()
    assert detail["latest_scene"] is None
    assert detail["presence"] == []
    assert detail["changes"] == []
    assert isinstance(detail["suggestions"], list)

    patched = client.patch(
        f"{API}/places/{place['id']}", json={"name": "Pantry", "icon": None}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Pantry"
    assert patched.json()["icon"] is None

    assert_error(client.get(f"{API}/places/nope"), 404, "place_not_found")
    assert_error(
        client.patch(f"{API}/places/nope", json={"name": "X"}),
        404, "place_not_found",
    )
    assert_error(client.post(f"{API}/places", json={"name": "  "}), 422)
    assert_error(
        client.post(f"{API}/places", json={"name": "A", "bogus": 1}), 422
    )

    deleted = client.delete(f"{API}/places/{place['id']}")
    assert deleted.json() == {"deleted": True}
    assert_error(client.delete(f"{API}/places/{place['id']}"), 404)


def test_scene_place_assignment(client, upload_scene, completed_scene):
    place = client.post(f"{API}/places", json={"name": "Desk"}).json()

    scene = completed_scene(place_id=place["id"])
    assert scene["media_type"] == "image"
    assert scene["place_id"] == place["id"]
    assert scene["place_name"] == "Desk"
    assert scene["duration_ms"] is None
    assert scene["frame_count"] == 0
    assert scene["frames"] == []
    assert scene["detections"][0]["frame_timestamp_ms"] is None
    assert scene["detections"][0]["source"] == "detector"

    detail = client.get(f"{API}/places/{place['id']}").json()
    assert detail["scene_count"] == 1
    assert detail["latest_scene"]["id"] == scene["id"]
    assert detail["latest_scene"]["place_name"] == "Desk"
    assert {p["label"] for p in detail["presence"]} == {"book", "cup"}

    # PATCH unassigns with explicit null; reassign works too.
    unassigned = client.patch(
        f"{API}/scenes/{scene['id']}", json={"place_id": None}
    ).json()
    assert unassigned["place_id"] is None
    assert unassigned["place_name"] is None
    reassigned = client.patch(
        f"{API}/scenes/{scene['id']}", json={"place_id": place["id"]}
    ).json()
    assert reassigned["place_id"] == place["id"]

    # Unknown place is rejected on create and patch.
    bad = client.post(
        f"{API}/scenes",
        files={"file": ("s.jpg", jpeg_bytes(), "image/jpeg")},
        data={"place_id": "does-not-exist"},
    )
    assert_error(bad, 422, "validation_error")
    assert_error(
        client.patch(f"{API}/scenes/{scene['id']}",
                     json={"place_id": "does-not-exist"}),
        422, "validation_error",
    )

    # Deleting the place keeps the scene, place_id nulled.
    client.delete(f"{API}/places/{place['id']}")
    after = client.get(f"{API}/scenes/{scene['id']}").json()
    assert after["place_id"] is None


# ---------------------------------------------------------------------------
# Video
# ---------------------------------------------------------------------------

def test_video_upload_completes_with_frames(client, tmp_path, data_dir):
    raw = make_mp4_bytes(tmp_path)
    response = upload_video(client, raw, title="Room tour")
    assert response.status_code == 202, response.text
    created = response.json()
    assert created["media_type"] == "video"
    assert created["duration_ms"] and 1500 <= created["duration_ms"] <= 2500
    assert (created["width"], created["height"]) == (320, 240)

    detail = wait_for_status(client, created["id"])
    assert detail["status"] == "completed", detail
    assert detail["frame_count"] >= 1
    assert detail["frames"], "video detail must list keyframes"
    assert all("timestamp_ms" in f and "detection_count" in f
               for f in detail["frames"])
    assert detail["detections"], "fake provider detects per frame"
    assert all(d["frame_timestamp_ms"] is not None
               for d in detail["detections"])

    video = client.get(f"{API}/scenes/{created['id']}/video")
    assert video.status_code == 200
    assert video.headers["content-type"].startswith("video/mp4")
    assert video.content == raw

    ranged = client.get(
        f"{API}/scenes/{created['id']}/video",
        headers={"Range": "bytes=0-99"},
    )
    assert ranged.status_code == 206
    assert len(ranged.content) == 100

    frame = client.get(
        f"{API}/scenes/{created['id']}/frame",
        params={"timestamp_ms": detail["frames"][0]["timestamp_ms"]},
    )
    assert frame.status_code == 200
    assert frame.headers["content-type"].startswith("image/jpeg")
    assert frame.content[:2] == b"\xff\xd8"  # JPEG magic

    # Delete removes the video file and the frames directory.
    assert client.delete(f"{API}/scenes/{created['id']}").status_code == 200
    assert not list((data_dir / "library").glob(f"{created['id']}.*"))
    assert not (data_dir / "cache" / "frames" / created["id"]).exists()


def test_video_validation_and_404s(client, completed_scene):
    # JPEG bytes claiming to be mp4 are rejected by validate_video.
    mismatch = upload_video(client, jpeg_bytes(), filename="fake.mp4")
    assert mismatch.status_code in (415, 422), mismatch.text
    assert set(mismatch.json()) == {"error"}

    scene = completed_scene()
    assert_error(client.get(f"{API}/scenes/{scene['id']}/video"),
                 404, "video_not_found")
    assert_error(client.get(f"{API}/scenes/{scene['id']}/frame"),
                 404, "frame_not_found")
    assert_error(client.get(f"{API}/scenes/nope/video"), 404)
    assert_error(client.get(f"{API}/scenes/nope/frame"), 404)


# ---------------------------------------------------------------------------
# Semantic status / settings / model variants
# ---------------------------------------------------------------------------

def test_semantic_status_not_installed_and_install_failure(client, app):
    status = client.get(f"{API}/semantic/status")
    assert status.status_code == 200, status.text
    payload = status.json()
    assert payload["state"] == "not_installed"
    assert payload["model_id"] == "clip-vit-base-patch32-quantized"
    assert payload["license"] == "MIT"
    assert payload["download_size_mb"] == 155.0

    app.state.semantic_embedder = FakeEmbedder(install_error=True)
    assert client.get(f"{API}/semantic/status").json()["state"] == "ready"
    failed = client.post(f"{API}/semantic/install")
    assert_error(failed, 503, "semantic_download_failed")


def test_settings_small_variant_and_semantic_toggle(client):
    settings = client.get(f"{API}/settings").json()
    assert settings["semantic_enabled"] is True  # default on, gated by model

    patched = client.patch(
        f"{API}/settings",
        json={"model_variant": "small", "semantic_enabled": False},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["model_variant"] == "small"
    assert patched.json()["semantic_enabled"] is False

    assert_error(
        client.patch(f"{API}/settings", json={"model_variant": "huge"}), 422
    )
    assert_error(
        client.patch(f"{API}/settings", json={"semantic_enabled": "yes"}), 422
    )


def test_model_status_variants(client):
    payload = client.get(f"{API}/model/status").json()
    variants = {v["variant"]: v for v in payload["variants"]}
    assert set(variants) == {"nano", "tiny", "small"}
    assert payload["variant"] in variants
    assert variants["nano"]["download_size_mb"] == 3.5
    assert variants["tiny"]["download_size_mb"] == 20.1
    assert variants["small"]["download_size_mb"] == 35.9
    for option in variants.values():
        assert option["note"]
        assert isinstance(option["installed"], bool)
    assert "25.8" in variants["nano"]["note"]


def test_yolox_variant_pins_and_models_dir(tmp_path):
    from app.vision.providers.yolox import VARIANTS, _resolve_models_dir

    assert VARIANTS["small"].filename == "yolox_s.onnx"
    assert VARIANTS["small"].sha256 == (
        "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"
    )
    assert VARIANTS["tiny"].sha256 == (
        "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7"
    )
    # Path bug: Path.root == "/" must not win over the path itself.
    assert _resolve_models_dir(tmp_path) == tmp_path / "models"
    assert _resolve_models_dir(tmp_path / "models") == tmp_path / "models"
    assert _resolve_models_dir(str(tmp_path)) == tmp_path / "models"


# ---------------------------------------------------------------------------
# Semantic search / ingest / backfill
# ---------------------------------------------------------------------------

def test_semantic_search_with_fake_embedder(client, app, completed_scene):
    app.state.semantic_embedder = FakeEmbedder()
    scene = completed_scene(title="Desk")

    # Free-text term outside COCO: semantic hit, honest wording.
    payload = client.get(f"{API}/search", params={"q": "charger"}).json()
    assert payload["supported"] is True
    assert payload["resolved_category"] is None
    assert payload["total"] == 1
    item = payload["items"][0]
    assert item["scene"]["id"] == scene["id"]
    assert item["match_kind"] == "semantic"
    assert item["score"] == 1.0
    assert "Visually similar to 'charger'" in item["match_reason"]
    assert "not proof" in item["match_reason"]

    # Category search still wins and is labelled as such (no dupes).
    payload = client.get(f"{API}/search", params={"q": "book"}).json()
    assert payload["items"][0]["match_kind"] == "category"
    assert payload["items"][0]["score"] is None
    assert payload["total"] == 1

    # Below-floor query: supported (semantic active) but no hits.
    payload = client.get(f"{API}/search", params={"q": "spaceship"}).json()
    assert payload["supported"] is True
    assert payload["total"] == 0

    # Toggle off: semantic inactive, unknown term unsupported again.
    client.patch(f"{API}/settings", json={"semantic_enabled": False})
    payload = client.get(f"{API}/search", params={"q": "charger"}).json()
    assert payload["supported"] is False
    assert payload["total"] == 0


def test_semantic_backfill_embeds_existing_library(client, app, completed_scene):
    scene = completed_scene()  # no embedder ready at ingest time
    payload = client.get(f"{API}/search", params={"q": "charger"}).json()
    assert payload["supported"] is False  # model not installed yet

    assert_error(client.post(f"{API}/semantic/backfill"),
                 503, "semantic_unavailable")

    app.state.semantic_embedder = FakeEmbedder()
    result = client.post(f"{API}/semantic/backfill")
    assert result.status_code == 200, result.text
    counts = result.json()
    assert counts["scenes_considered"] == 1
    assert counts["scenes_embedded"] == 1
    assert counts["detections_embedded"] == 2  # book + cup crops
    assert counts["skipped"] == 0

    payload = client.get(f"{API}/search", params={"q": "charger"}).json()
    assert payload["total"] == 1
    assert payload["items"][0]["scene"]["id"] == scene["id"]

    # Second backfill is a no-op for already-embedded scenes.
    counts = client.post(f"{API}/semantic/backfill").json()
    assert counts["scenes_considered"] == 0


# ---------------------------------------------------------------------------
# Backup schema v2
# ---------------------------------------------------------------------------

def test_backup_v2_export_and_v1_manifest_restore(client, completed_scene):
    from app.services.backup_service import SCHEMA_VERSION

    assert SCHEMA_VERSION == 2
    completed_scene()
    exported = client.post(f"{API}/backup/export").json()
    archive = client.get(f"{API}/backup/download/{exported['filename']}")
    assert archive.status_code == 200

    with zipfile.ZipFile(io.BytesIO(archive.content)) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        names = zf.namelist()
        contents = {name: zf.read(name) for name in names}
    assert manifest["schema_version"] == 2

    # A v1-manifest archive (pre-V2 backup) still restores; its DB is
    # migrated additively by init_db on swap-in.
    manifest["schema_version"] = 1
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest))
        for name in names:
            if name != "manifest.json":
                zf.writestr(name, contents[name])
    restored = client.post(
        f"{API}/backup/restore",
        files={"file": ("backup.zip", buffer.getvalue(), "application/zip")},
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["restored_scenes"] == 1
