"""Security / adversarial QA tests (PRD 32/48).

Threat model (see SECURITY.md): a local-only, single-user app bound to
loopback with no auth — the defences under test are the ones that keep
it that way: path-traversal guards on every file-serving route, the
delete-all confirmation, CORS restricted to the Vite dev origins, no
absolute paths in any response, upload size limits, and safe handling
of hostile filenames/metadata/SQL-ish input.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.paths import DataPaths, safe_join
from conftest import (
    API,
    REPO_ROOT,
    assert_error,
    assert_no_abs_paths,
    jpeg_bytes,
    wait_for_status,
)

EVIL_ORIGIN = "https://evil.example"


# ---------------------------------------------------------------------------
# safe_join unit tests (the single traversal guard)
# ---------------------------------------------------------------------------

def test_safe_join_accepts_managed_relative_paths(tmp_path: Path):
    root = tmp_path / "data"
    (root / "library").mkdir(parents=True)
    assert safe_join(root, "library/abc.jpg") == (root / "library" / "abc.jpg").resolve()
    assert DataPaths(root).safe_join("thumbnails/x.jpg").name == "x.jpg"


@pytest.mark.parametrize(
    "evil",
    [
        "../secret.txt",
        "library/../../secret.txt",
        "..",
        "/etc/passwd",
        "",
        "   ",
    ],
)
def test_safe_join_rejects_escapes(tmp_path: Path, evil):
    root = tmp_path / "data"
    root.mkdir()
    with pytest.raises(ValueError):
        safe_join(root, evil)


def test_safe_join_rejects_symlink_escape(tmp_path: Path):
    root = tmp_path / "data"
    (root / "library").mkdir(parents=True)
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")
    link = root / "library" / "link.jpg"
    link.symlink_to(outside)
    with pytest.raises(ValueError):
        safe_join(root, "library/link.jpg")


# ---------------------------------------------------------------------------
# Path traversal on file-serving endpoints
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "path",
    [
        f"{API}/scenes/..%2F..%2Fwhereabouts.sqlite3/image",
        f"{API}/scenes/%2e%2e%2f%2e%2e%2fwhereabouts.sqlite3/image",
        f"{API}/scenes/..%5C..%5Cwhereabouts.sqlite3/image",
        f"{API}/scenes/....//....//whereabouts.sqlite3/image",
        f"{API}/backup/download/..%2Fwhereabouts.sqlite3",
        f"{API}/backup/download/%2Fetc%2Fpasswd.zip",
    ],
)
def test_traversal_paths_never_serve_files(client, completed_scene, path):
    completed_scene()
    response = client.get(path)
    assert response.status_code in (404, 422), (path, response.status_code)
    assert b"SQLite format 3" not in response.content
    assert b"root:" not in response.content


@pytest.mark.parametrize(
    "variant",
    ["../../whereabouts.sqlite3", "/etc/passwd", "..\\..\\secret",
     "library", "normalized/../thumbnail", ""],
)
def test_image_variant_traversal_rejected(client, completed_scene, variant):
    scene = completed_scene()
    response = client.get(
        f"{API}/scenes/{scene['id']}/image", params={"variant": variant}
    )
    assert_error(response, 422, "validation_error")
    assert b"SQLite format 3" not in response.content


def test_symlinked_library_file_is_not_served(
    client, completed_scene, data_dir: Path, tmp_path: Path
):
    scene = completed_scene()
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP SECRET")
    library_file = data_dir / "library" / f"{scene['id']}.jpg"
    library_file.unlink()
    library_file.symlink_to(secret)

    response = client.get(f"{API}/scenes/{scene['id']}/image")
    assert response.status_code == 404
    assert b"TOP SECRET" not in response.content


def test_tampered_db_relpath_cannot_escape_data_dir(
    client, completed_scene, data_dir: Path, tmp_path: Path
):
    """Even if a DB row is poisoned, only managed files are served."""
    scene = completed_scene()
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP SECRET")

    from app.db.models import Scene

    session_factory = client.app.state.session_factory
    with session_factory() as session:
        row = session.get(Scene, scene["id"])
        row.normalized_relpath = "../secret.txt"
        session.commit()

    response = client.get(f"{API}/scenes/{scene['id']}/image")
    # Falls back to the managed library file (or 404) — never the secret.
    assert response.status_code in (200, 404)
    assert b"TOP SECRET" not in response.content
    if response.status_code == 200:
        assert response.content[:2] == b"\xff\xd8"  # the real JPEG


def test_upload_filename_traversal_is_ignored(
    client, upload_scene, data_dir: Path, tmp_path: Path
):
    created = upload_scene(filename="../../../evil.jpg")
    detail = wait_for_status(client, created["id"])
    assert detail["status"] == "completed"
    # Stored under the server-generated UUID name inside the data dir.
    assert (data_dir / "library" / f"{created['id']}.jpg").is_file()
    assert not list(tmp_path.rglob("evil.jpg"))


# ---------------------------------------------------------------------------
# Delete-all guard
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "payload",
    [
        {"confirm": "delete"},     # wrong case
        {"confirm": "DELETE "},    # trailing space
        {"confirm": ""},
        {"confirm": None},
        {},
        {"confirm": True},
    ],
)
def test_delete_all_requires_exact_confirmation(client, completed_scene, payload):
    scene = completed_scene(title="Survivor")
    response = client.request("DELETE", f"{API}/data/all", json=payload)
    assert response.status_code == 422, response.text
    # Data fully intact after every rejected attempt.
    assert client.get(f"{API}/scenes/{scene['id']}").status_code == 200
    assert client.get(f"{API}/scenes").json()["total"] == 1


def test_delete_all_without_body_rejected(client, completed_scene):
    completed_scene()
    response = client.request("DELETE", f"{API}/data/all")
    assert response.status_code == 422
    assert client.get(f"{API}/scenes").json()["total"] == 1


# ---------------------------------------------------------------------------
# CORS: only the Vite dev origins, no credentials
# ---------------------------------------------------------------------------

def test_cors_evil_origin_gets_no_allow_header(client):
    response = client.get(f"{API}/health", headers={"Origin": EVIL_ORIGIN})
    assert response.status_code == 200  # request runs; browser blocks reads
    assert "access-control-allow-origin" not in response.headers
    assert "access-control-allow-credentials" not in response.headers


def test_cors_evil_preflight_rejected(client):
    response = client.options(
        f"{API}/scenes",
        headers={
            "Origin": EVIL_ORIGIN,
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize(
    "origin", ["http://127.0.0.1:5173", "http://localhost:5173"]
)
def test_cors_dev_origins_allowed_without_credentials(client, origin):
    response = client.get(f"{API}/health", headers={"Origin": origin})
    assert response.headers.get("access-control-allow-origin") == origin
    assert "access-control-allow-credentials" not in response.headers


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost:5173.evil.example",
        "https://localhost:5173",
        "http://localhost:9999",
        "null",
    ],
)
def test_cors_lookalike_origins_not_allowed(client, origin):
    response = client.get(f"{API}/health", headers={"Origin": origin})
    assert "access-control-allow-origin" not in response.headers


# ---------------------------------------------------------------------------
# No absolute paths in responses
# ---------------------------------------------------------------------------

def test_no_absolute_paths_in_any_response(client, completed_scene, data_dir: Path):
    scene = completed_scene(title="Paths", tags="office")
    backup = client.post(f"{API}/backup/export").json()
    payloads = [
        client.get("/").json(),
        client.get(f"{API}/health").json(),
        client.get(f"{API}/system/info").json(),
        client.get(f"{API}/model/status").json(),
        client.get(f"{API}/scenes").json(),
        client.get(f"{API}/scenes/{scene['id']}").json(),
        client.get(f"{API}/search", params={"q": "book"}).json(),
        client.post(f"{API}/compare", json={
            "scene_a_id": scene["id"], "scene_b_id": scene["id"],
        }).json(),
        client.get(f"{API}/insights/summary").json(),
        client.get(f"{API}/settings").json(),
        backup,
        # Error responses too.
        client.get(f"{API}/scenes/nope").json(),
        client.post(
            f"{API}/scenes",
            files={"file": ("x.jpg", b"junk", "image/jpeg")},
        ).json(),
        client.get(f"{API}/backup/download/nope.zip").json(),
    ]
    for payload in payloads:
        assert_no_abs_paths(payload, data_dir, REPO_ROOT)


def test_error_messages_do_not_echo_user_content(client, completed_scene):
    scene = completed_scene()
    marker = "SECRET-NOTE-CONTENT-12345"
    response = client.patch(
        f"{API}/scenes/{scene['id']}",
        json={"note": marker, "bogus_field": marker},
    )
    assert response.status_code == 422
    assert marker not in response.text


# ---------------------------------------------------------------------------
# Upload limits & hostile input
# ---------------------------------------------------------------------------

def test_oversized_upload_rejected_413_and_nothing_stored(client):
    client.patch(f"{API}/settings", json={"max_upload_mb": 1})
    # >1 MiB payload (valid JPEG header + padding; size checked first).
    raw = jpeg_bytes() + b"\x00" * (2 * 1024 * 1024)
    response = client.post(
        f"{API}/scenes", files={"file": ("big.jpg", raw, "image/jpeg")}
    )
    assert_error(response, 413, "image_too_large")
    assert client.get(f"{API}/scenes").json()["total"] == 0


def test_decompression_bomb_dimensions_rejected_via_api(client):
    # Small file, huge declared dimensions (8000x6000 PNG header).
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 8000, 6000, 8, 2, 0, 0, 0)
    raw = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")
    response = client.post(
        f"{API}/scenes", files={"file": ("bomb.png", raw, "image/png")}
    )
    assert_error(response, 413, "image_dimensions_too_large")
    assert client.get(f"{API}/scenes").json()["total"] == 0


def test_exif_gps_and_camera_metadata_not_retained(
    client, upload_scene, data_dir: Path
):
    from PIL import Image
    import io

    image = Image.new("RGB", (80, 60), (10, 20, 30))
    exif = Image.Exif()
    exif[271] = "TestCam"
    exif[272] = "SecretModel X100"
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif.tobytes())

    created = upload_scene(raw=buffer.getvalue(), filename="photo.jpg")
    wait_for_status(client, created["id"])
    stored = (data_dir / "library" / f"{created['id']}.jpg").read_bytes()
    assert b"SecretModel" not in stored
    assert b"TestCam" not in stored
    served = client.get(f"{API}/scenes/{created['id']}/image").content
    assert b"SecretModel" not in served


def test_hostile_title_roundtrips_as_inert_json(client, completed_scene):
    title = "<script>alert('xss')</script>"
    scene = completed_scene(title=title)
    response = client.get(f"{API}/scenes/{scene['id']}")
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["title"] == title  # stored verbatim, served as JSON


def test_sql_injection_in_title_and_tags_is_inert(client, completed_scene):
    scene = completed_scene(
        title="x'); DROP TABLE scenes; --", tags="a'); DELETE FROM scenes; --"
    )
    assert client.get(f"{API}/scenes").json()["total"] == 1
    assert client.get(f"{API}/scenes/{scene['id']}").status_code == 200
    assert client.get(f"{API}/search", params={"q": "book"}).json()["total"] == 1


def test_oversized_metadata_fields_rejected(client, completed_scene):
    scene = completed_scene()
    assert_error(
        client.patch(f"{API}/scenes/{scene['id']}", json={"title": "x" * 100_000}),
        422, "validation_error",
    )
    assert_error(
        client.patch(f"{API}/scenes/{scene['id']}", json={"note": "x" * 100_000}),
        422, "validation_error",
    )


def test_wrong_content_type_and_method_errors_are_structured(client):
    response = client.post(f"{API}/scenes", json={"file": "not-multipart"})
    assert_error(response, 422, "validation_error")
    assert_error(client.put(f"{API}/scenes"), 405, "method_not_allowed")
    assert_error(client.get(f"{API}/definitely-not-a-route"), 404, "not_found")


# ---------------------------------------------------------------------------
# Local-only defaults (config)
# ---------------------------------------------------------------------------

def test_defaults_are_loopback_and_real_provider():
    settings = Settings.from_env({})
    assert settings.host == "127.0.0.1"
    assert settings.provider == "yolox"  # fake is never the default
    assert Settings.from_env({"WHEREABOUTS_PROVIDER": "fake"}).provider == "fake"
    with pytest.raises(ValueError):
        Settings.from_env({"WHEREABOUTS_PROVIDER": "cloud"})
    with pytest.raises(ValueError):
        Settings.from_env({"WHEREABOUTS_PORT": "not-a-port"})


def test_data_layout_created_inside_data_dir(client, data_dir: Path):
    for sub in ("library", "thumbnails", "annotated", "cache", "backups", "models"):
        assert (data_dir / sub).is_dir()
    assert (data_dir / "whereabouts.sqlite3").is_file()
    # The test data dir is fully isolated from the repo's real data/.
    assert REPO_ROOT not in data_dir.parents
    assert os.environ.get("WHEREABOUTS_PROVIDER") == "fake"
