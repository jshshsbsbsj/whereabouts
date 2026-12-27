"""Backup export/restore tests (PRD 36/48): roundtrip, manifest and
checksum verification, and adversarial archives — path traversal,
absolute paths, backslash traversal, symlinks, duplicates, unexpected
files, schema mismatch and tampered payloads must all be rejected with
the live data untouched.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

import pytest

from conftest import API, assert_error, jpeg_bytes, wait_for_status

FILENAME_RE = re.compile(r"^whereabouts-backup-\d{8}-\d{6}(-\w{8})?\.zip$")


def export_and_download(client) -> tuple[dict, bytes]:
    response = client.post(f"{API}/backup/export")
    assert response.status_code == 200, response.text
    meta = response.json()
    download = client.get(f"{API}/backup/download/{meta['filename']}")
    assert download.status_code == 200, download.text[:200]
    assert download.headers["content-type"].startswith("application/zip")
    return meta, download.content


def restore(client, raw: bytes):
    return client.post(
        f"{API}/backup/restore",
        files={"file": ("backup.zip", raw, "application/zip")},
    )


def rebuild_archive(blob: bytes, mutator) -> bytes:
    """Return a copy of backup ``blob`` with entries mutated."""
    with zipfile.ZipFile(io.BytesIO(blob)) as source:
        entries = {name: source.read(name) for name in source.namelist()}
    mutator(entries)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return out.getvalue()


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def test_export_shape_and_archive_contents(client, completed_scene, data_dir: Path):
    scene = completed_scene(title="Backed up")
    meta, blob = export_and_download(client)

    assert FILENAME_RE.match(meta["filename"]), meta
    assert meta["size_bytes"] == len(blob) > 0
    assert meta["created_at"].endswith("Z")
    assert (data_dir / "backups" / meta["filename"]).is_file()

    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        names = archive.namelist()
        manifest = json.loads(archive.read("manifest.json"))
        # Independently verify every manifest checksum/size.
        for entry in manifest["files"]:
            content = archive.read(entry["path"])
            assert hashlib.sha256(content).hexdigest() == entry["sha256"]
            assert len(content) == entry["size_bytes"]

    assert manifest["schema_version"] == 2
    assert manifest["app"] == "WHEREABOUTS"
    assert manifest["database"] == "database/whereabouts.sqlite3"
    assert "manifest.json" in names
    assert "database/whereabouts.sqlite3" in names
    for sub in ("library", "thumbnails", "annotated"):
        assert f"{sub}/{scene['id']}.jpg" in names
    # Weights/cache/older backups are never included (recursive/disposable).
    assert not any(name.startswith(("models/", "cache/", "backups/"))
                   for name in names)


def test_export_excludes_planted_cache_and_model_files(
    client, completed_scene, data_dir: Path
):
    completed_scene()
    (data_dir / "cache" / "junk.bin").write_bytes(b"junk")
    (data_dir / "models" / "fake-weights.onnx").write_bytes(b"weights")
    _, blob = export_and_download(client)
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        names = archive.namelist()
    assert not any("junk" in name or "weights" in name for name in names)


def test_backup_download_missing_and_traversal_names(client, completed_scene):
    completed_scene()
    export_and_download(client)
    for filename in (
        "nope.zip",
        "..%2Fwhereabouts.sqlite3",
        "%2e%2e%2fwhereabouts.sqlite3",
        "..%5Cwhereabouts.sqlite3",
        "whereabouts.sqlite3",       # not a .zip
        "..zip",
    ):
        response = client.get(f"{API}/backup/download/{filename}")
        assert response.status_code == 404, (filename, response.status_code)
        assert b"SQLite format 3" not in response.content


# ---------------------------------------------------------------------------
# Roundtrip
# ---------------------------------------------------------------------------

def test_backup_roundtrip_restores_deleted_scene(client, completed_scene):
    scene = completed_scene(title="Keep me", tags="precious")
    _, blob = export_and_download(client)

    assert client.delete(f"{API}/scenes/{scene['id']}").status_code == 200
    assert client.get(f"{API}/scenes").json()["total"] == 0

    response = restore(client, blob)
    assert response.status_code == 200, response.text
    assert response.json() == {"restored_scenes": 1}

    detail = client.get(f"{API}/scenes/{scene['id']}").json()
    assert detail["title"] == "Keep me"
    assert detail["tags"] == ["precious"]
    assert detail["status"] == "completed"
    assert detail["detection_count"] == 2
    assert client.get(f"{API}/scenes/{scene['id']}/image").status_code == 200
    assert client.get(f"{API}/search", params={"q": "book"}).json()["total"] == 1


def test_restore_replaces_current_data_and_settings(client, completed_scene):
    completed_scene(title="Original")
    client.patch(f"{API}/settings", json={"confidence_threshold": 0.5})
    _, blob = export_and_download(client)

    # Diverge live state, then restore over it.
    completed_scene(title="Extra scene that should vanish")
    client.patch(f"{API}/settings", json={"confidence_threshold": 0.9})
    assert client.get(f"{API}/scenes").json()["total"] == 2

    assert restore(client, blob).status_code == 200
    titles = [item["title"] for item in client.get(f"{API}/scenes").json()["items"]]
    assert titles == ["Original"]
    assert client.get(f"{API}/settings").json()["confidence_threshold"] == 0.5


def test_processing_works_after_restore(client, completed_scene, upload_scene):
    completed_scene(title="Before")
    _, blob = export_and_download(client)
    assert restore(client, blob).status_code == 200
    # Worker was paused for the swap; it must be running again.
    created = upload_scene(title="After restore")
    assert wait_for_status(client, created["id"])["status"] == "completed"


# ---------------------------------------------------------------------------
# Adversarial archives: rejected, live data untouched
# ---------------------------------------------------------------------------

@pytest.fixture()
def guarded_scene(client, completed_scene):
    """A completed scene + its good backup, for tampering tests."""
    scene = completed_scene(title="Guarded")
    _, blob = export_and_download(client)
    return scene, blob


def assert_live_data_intact(client, scene) -> None:
    detail = client.get(f"{API}/scenes/{scene['id']}")
    assert detail.status_code == 200
    assert detail.json()["title"] == "Guarded"
    assert detail.json()["detection_count"] == 2
    assert client.get(f"{API}/scenes").json()["total"] == 1
    assert client.get(f"{API}/scenes/{scene['id']}/image").status_code == 200


def test_restore_rejects_checksum_tampering(client, guarded_scene):
    scene, blob = guarded_scene

    def tamper_image(entries):
        key = next(n for n in entries if n.startswith("library/"))
        entries[key] = entries[key][:-16] + b"0" * 16  # same size, wrong hash

    assert_error(restore(client, rebuild_archive(blob, tamper_image)),
                 422, "backup_checksum_mismatch")
    assert_live_data_intact(client, scene)


def test_restore_rejects_tampered_database(client, guarded_scene):
    scene, blob = guarded_scene

    def tamper_db(entries):
        entries["database/whereabouts.sqlite3"] = b"SQLite format 3\x00" + b"\x00" * 512

    assert_error(restore(client, rebuild_archive(blob, tamper_db)),
                 422, "backup_checksum_mismatch")
    assert_live_data_intact(client, scene)


@pytest.mark.parametrize(
    "evil_name",
    [
        "../evil.txt",
        "library/../../evil.txt",
        "/tmp/evil.txt",
        "library\\..\\evil.txt",
        "..\\evil.txt",
        "./library/evil.jpg",
    ],
)
def test_restore_rejects_path_traversal_entries(
    client, guarded_scene, data_dir: Path, evil_name
):
    scene, blob = guarded_scene

    def add_evil(entries):
        entries[evil_name] = b"pwned"

    assert_error(restore(client, rebuild_archive(blob, add_evil)),
                 422, "backup_path_traversal")
    assert_live_data_intact(client, scene)
    # Nothing escaped the data dir (or landed inside it under that name).
    assert not (data_dir.parent / "evil.txt").exists()
    assert not list(data_dir.rglob("evil*"))


def test_restore_rejects_symlink_entry(client, guarded_scene):
    scene, blob = guarded_scene
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as source, \
            zipfile.ZipFile(out, "w") as archive:
        for name in source.namelist():
            archive.writestr(name, source.read(name))
        info = zipfile.ZipInfo("library/link.jpg")
        info.create_system = 3  # unix
        info.external_attr = 0o120777 << 16  # symlink
        archive.writestr(info, "/etc/passwd")
    assert_error(restore(client, out.getvalue()), 422, "backup_path_traversal")
    assert_live_data_intact(client, scene)


def test_restore_rejects_duplicate_entries(client, guarded_scene):
    scene, blob = guarded_scene
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as source, \
            zipfile.ZipFile(out, "w") as archive:
        for name in source.namelist():
            archive.writestr(name, source.read(name))
        archive.writestr("manifest.json", source.read("manifest.json"))
    assert_error(restore(client, out.getvalue()), 422, "invalid_backup")
    assert_live_data_intact(client, scene)


@pytest.mark.parametrize(
    "mutator_name,code",
    [
        ("extra_file", "invalid_backup"),
        ("missing_manifest", "invalid_backup"),
        ("missing_database", "invalid_backup"),
        ("bad_schema", "unsupported_backup_schema"),
        ("manifest_not_json", "invalid_backup"),
        ("manifest_files_not_list", "invalid_backup"),
        ("unexpected_top_level", "invalid_backup"),
        ("nested_image_path", "invalid_backup"),
    ],
)
def test_restore_rejects_structurally_invalid_archives(
    client, guarded_scene, mutator_name, code
):
    scene, blob = guarded_scene

    def mutate(entries):
        if mutator_name == "extra_file":
            entries["library/extra.jpg"] = jpeg_bytes()
        elif mutator_name == "missing_manifest":
            del entries["manifest.json"]
        elif mutator_name == "missing_database":
            del entries["database/whereabouts.sqlite3"]
        elif mutator_name == "bad_schema":
            manifest = json.loads(entries["manifest.json"])
            manifest["schema_version"] = 99
            entries["manifest.json"] = json.dumps(manifest).encode()
        elif mutator_name == "manifest_not_json":
            entries["manifest.json"] = b"{not json"
        elif mutator_name == "manifest_files_not_list":
            manifest = json.loads(entries["manifest.json"])
            manifest["files"] = {"path": "library/x.jpg"}
            entries["manifest.json"] = json.dumps(manifest).encode()
        elif mutator_name == "unexpected_top_level":
            entries["secrets.txt"] = b"nope"
        elif mutator_name == "nested_image_path":
            entries["library/nested/deep.jpg"] = jpeg_bytes()

    assert_error(restore(client, rebuild_archive(blob, mutate)), 422, code)
    assert_live_data_intact(client, scene)


@pytest.mark.parametrize("raw", [b"", b"not a zip", b"PK\x03\x04" + b"\x00" * 32])
def test_restore_rejects_non_archives(client, guarded_scene, raw):
    scene, _blob = guarded_scene
    assert_error(restore(client, raw), 422, "invalid_backup")
    assert_live_data_intact(client, scene)


def test_restore_enforces_uncompressed_size_and_entry_caps(
    client, guarded_scene, monkeypatch
):
    """Zip-bomb guards, exercised by lowering the caps (test-only)."""
    scene, blob = guarded_scene
    import app.services.backup_service as backup_service

    monkeypatch.setattr(backup_service, "_MAX_UNCOMPRESSED_BYTES", 1024)
    assert_error(restore(client, blob), 422, "invalid_backup")
    monkeypatch.undo()

    monkeypatch.setattr(backup_service, "_MAX_ENTRIES", 2)
    assert_error(restore(client, blob), 422, "invalid_backup")
    monkeypatch.undo()

    assert_live_data_intact(client, scene)
    # And the untouched archive still restores cleanly afterwards.
    assert restore(client, blob).status_code == 200
