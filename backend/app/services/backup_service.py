"""Backup export / restore service.

Archive layout (zip)::

    manifest.json                  {schema_version, app, created_at,
                                    database, files:[{path, sha256,
                                    size_bytes}]}
    database/whereabouts.sqlite3   consistent SQLite backup-API copy
    library/<uuid>.jpg             normalized images / video posters
    library/<uuid>.mp4|.webm|.mov  original videos (V2)
    thumbnails/<uuid>.jpg
    annotated/<uuid>.jpg

Model weights, cache and older backups are *not* included (weights
are re-downloadable; the rest is disposable / recursive).  Extracted
video keyframes live in ``cache/frames/`` and are therefore not in
the archive; after a restore the frame endpoint 404s for those
scenes until they are re-processed (retry), while the video file,
poster, detections and embeddings (in the DB) are restored.

Schema versions: exports are written as v2 (places, scene_embeddings
and video columns are in the DB copy).  Restoring a v1 backup is
still supported — its DB is swapped in and ``init_db`` migrates it
additively to v2, so old scenes gain media_type='image' and empty
places/embeddings rather than being rejected.

Restore is paranoid, in order: zip structure → entry-path safety
(no absolute paths, no ``..``, no backslash traversal, no symlinks,
no duplicates) → manifest schema → per-file SHA-256 vs manifest →
stage under ``cache/restore-<uuid>`` → SQLite integrity + required
tables → only then swap data dirs + DB file (worker paused, engine
disposed, WAL sidecars removed), keeping the previous data under
``cache/pre-restore-<uuid>`` until the swap succeeds so a failure
rolls back.  Invalid archives are rejected with 422 codes and the
live data is untouched.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sqlite3
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import api_error, isoformat, open_session, utcnow

__all__ = ["export_backup", "restore_backup", "backup_file_path", "SCHEMA_VERSION"]

SCHEMA_VERSION = 2
#: Manifest versions restore accepts (v1 DBs migrate to v2 on swap-in).
_SUPPORTED_SCHEMA_VERSIONS = (1, 2)
_DB_ARCNAME = "database/whereabouts.sqlite3"
_IMAGE_DIRS = ("library", "thumbnails", "annotated")
_REQUIRED_TABLES = {"scenes", "detections", "tags", "scene_tags",
                    "processing_jobs", "settings"}
_REQUIRED_TABLES_V2 = _REQUIRED_TABLES | {"places", "scene_embeddings"}
_MAX_ENTRIES = 100_000
_MAX_UNCOMPRESSED_BYTES = 4 * 1024 * 1024 * 1024  # 4 GiB sanity ceiling


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def export_backup(state: Any) -> dict[str, Any]:
    paths = state.paths
    paths.ensure()
    created = utcnow()
    stamp = created.strftime("%Y%m%d-%H%M%S")
    filename = f"whereabouts-backup-{stamp}.zip"
    destination = paths.backups / filename
    if destination.exists():  # same-second export: keep both
        filename = f"whereabouts-backup-{stamp}-{uuid.uuid4().hex[:8]}.zip"
        destination = paths.backups / filename

    staging = paths.cache / f"backup-{uuid.uuid4().hex}"
    staging.mkdir(parents=True, exist_ok=True)
    tmp_zip = paths.backups / f".{filename}.{uuid.uuid4().hex}.tmp"
    try:
        # Consistent DB copy via the SQLite backup API (WAL-safe).
        db_copy = staging / "whereabouts.sqlite3"
        if not paths.db_path.is_file():
            raise api_error(503, "database_unavailable",
                            "Database file is not available to back up.")
        source = sqlite3.connect(f"file:{paths.db_path}?mode=ro", uri=True)
        try:
            target = sqlite3.connect(str(db_copy))
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()

        files_meta: list[dict[str, Any]] = []
        entries: list[tuple[Path, str]] = [(db_copy, _DB_ARCNAME)]
        for sub in _IMAGE_DIRS:
            directory = paths.root / sub
            if not directory.is_dir():
                continue
            for entry in sorted(directory.iterdir()):
                if entry.is_file() and not entry.is_symlink():
                    entries.append((entry, f"{sub}/{entry.name}"))

        for file_path, arcname in entries:
            files_meta.append({
                "path": arcname,
                "sha256": _sha256_file(file_path),
                "size_bytes": file_path.stat().st_size,
            })

        manifest = {
            "schema_version": SCHEMA_VERSION,
            "app": "WHEREABOUTS",
            "created_at": isoformat(created),
            "database": _DB_ARCNAME,
            "files": files_meta,
        }
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            for file_path, arcname in entries:
                zf.write(file_path, arcname)
        os.replace(tmp_zip, destination)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        try:
            tmp_zip.unlink(missing_ok=True)
        except OSError:
            pass

    return {
        "filename": filename,
        "size_bytes": destination.stat().st_size,
        "created_at": isoformat(created),
    }


def backup_file_path(state: Any, filename: str) -> Path:
    """Resolve a backup download name safely inside ``backups/``."""
    name = Path(str(filename or "")).name
    if not name or name != str(filename) or not name.endswith(".zip"):
        raise api_error(404, "backup_not_found", "Backup archive not found.")
    path = state.paths.backups / name
    if not path.is_file():
        raise api_error(404, "backup_not_found", "Backup archive not found.")
    return path


# ---------------------------------------------------------------------------
# Restore — validation
# ---------------------------------------------------------------------------

def _invalid(code: str, message: str) -> Exception:
    return api_error(422, code, message)


def _validate_entry_name(name: str) -> None:
    if not name or name.endswith("/"):
        return  # directory entries are ignored
    if "\\" in name:
        raise _invalid("backup_path_traversal",
                       "Backup contains an unsafe file path.")
    parts = name.split("/")
    if name.startswith("/") or any(part in ("", ".", "..") for part in parts):
        raise _invalid("backup_path_traversal",
                       "Backup contains an unsafe file path.")
    if parts[0] not in ("manifest.json", "database", *_IMAGE_DIRS):
        raise _invalid("invalid_backup",
                       "Backup contains unexpected files.")
    if parts[0] in _IMAGE_DIRS and len(parts) != 2:
        raise _invalid("invalid_backup",
                       "Backup contains unexpected files.")
    if parts[0] == "database" and name != _DB_ARCNAME:
        raise _invalid("invalid_backup",
                       "Backup contains unexpected files.")


def _load_and_validate(data: bytes) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Validate the archive fully in memory; return (manifest, files)."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise _invalid("invalid_backup", "File is not a valid backup archive.") from None

    infos = [info for info in archive.infolist() if not info.is_dir()]
    if len(infos) > _MAX_ENTRIES:
        raise _invalid("invalid_backup", "Backup archive has too many files.")
    if sum(info.file_size for info in infos) > _MAX_UNCOMPRESSED_BYTES:
        raise _invalid("invalid_backup", "Backup archive is too large.")

    names: list[str] = []
    for info in infos:
        _validate_entry_name(info.filename)
        # Reject symlinks / non-regular unix entries.
        mode = (info.external_attr >> 16) & 0o170000
        if mode not in (0, 0o100000):
            raise _invalid("backup_path_traversal",
                           "Backup contains an unsafe file entry.")
        names.append(info.filename)
    if len(names) != len(set(names)):
        raise _invalid("invalid_backup", "Backup contains duplicate files.")
    if "manifest.json" not in names:
        raise _invalid("invalid_backup", "Backup manifest is missing.")
    if _DB_ARCNAME not in names:
        raise _invalid("invalid_backup", "Backup database is missing.")

    try:
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
    except Exception:
        raise _invalid("invalid_backup", "Backup manifest is unreadable.") from None
    if not isinstance(manifest, dict):
        raise _invalid("invalid_backup", "Backup manifest is invalid.")
    if manifest.get("schema_version") not in _SUPPORTED_SCHEMA_VERSIONS:
        raise _invalid(
            "unsupported_backup_schema",
            "This backup was made by an incompatible app version.",
        )
    manifest_files = manifest.get("files")
    if not isinstance(manifest_files, list):
        raise _invalid("invalid_backup", "Backup manifest is invalid.")

    expected: dict[str, dict[str, Any]] = {}
    for entry in manifest_files:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise _invalid("invalid_backup", "Backup manifest is invalid.")
        _validate_entry_name(entry["path"])
        expected[entry["path"]] = entry
    actual = set(names) - {"manifest.json"}
    if set(expected) != actual:
        raise _invalid(
            "invalid_backup",
            "Backup contents do not match its manifest.",
        )

    files: dict[str, bytes] = {}
    for name in sorted(actual):
        try:
            content = archive.read(name)
        except Exception:
            raise _invalid("invalid_backup",
                           "Backup archive is corrupted.") from None
        meta = expected[name]
        if meta.get("size_bytes") is not None and int(meta["size_bytes"]) != len(content):
            raise _invalid("backup_checksum_mismatch",
                           "Backup file sizes do not match the manifest.")
        if str(meta.get("sha256", "")).lower() != _sha256_bytes(content):
            raise _invalid("backup_checksum_mismatch",
                           "Backup checksums do not match the manifest.")
        files[name] = content
    return manifest, files


def _validate_staged_db(db_path: Path, schema_version: int = SCHEMA_VERSION) -> None:
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()
            if not integrity or integrity[0] != "ok":
                raise _invalid("invalid_backup",
                               "Backup database failed its integrity check.")
            tables = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
        finally:
            conn.close()
    except sqlite3.Error:
        raise _invalid("invalid_backup",
                       "Backup database is unreadable.") from None
    required = _REQUIRED_TABLES_V2 if schema_version >= 2 else _REQUIRED_TABLES
    if not required.issubset(tables):
        raise _invalid("invalid_backup",
                       "Backup database is missing required tables.")


# ---------------------------------------------------------------------------
# Restore — apply
# ---------------------------------------------------------------------------

def restore_backup(state: Any, data: bytes) -> dict[str, Any]:
    if not data:
        raise _invalid("invalid_backup", "Uploaded backup file is empty.")
    manifest, files = _load_and_validate(data)

    paths = state.paths
    paths.ensure()
    restore_id = uuid.uuid4().hex
    staging = paths.cache / f"restore-{restore_id}"
    previous = paths.cache / f"pre-restore-{restore_id}"
    staging.mkdir(parents=True, exist_ok=True)
    try:
        for arcname, content in files.items():
            dest = staging / arcname
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
        staged_db = staging / _DB_ARCNAME
        _validate_staged_db(staged_db, int(manifest.get("schema_version") or 1))

        coordinator = getattr(state, "coordinator", None)
        was_running = bool(coordinator is not None and coordinator.is_running)
        if was_running:
            coordinator.stop(timeout=10.0)
            if coordinator.is_running:
                coordinator.start()
                raise api_error(
                    409, "processing_in_progress",
                    "A scene is still processing; try restore again shortly.",
                )
        try:
            _swap_in(state, staging, previous, staged_db)
        finally:
            if was_running and coordinator is not None:
                coordinator.start()

        from app.db.models import Scene

        with open_session(state) as session:
            restored = session.query(Scene).count()
        return {"restored_scenes": int(restored)}
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(previous, ignore_errors=True)


def _swap_in(state: Any, staging: Path, previous: Path, staged_db: Path) -> None:
    """Replace live image dirs + DB with staged ones; roll back on error."""
    paths = state.paths
    previous.mkdir(parents=True, exist_ok=True)
    moved_aside: list[str] = []
    swapped: list[str] = []
    db_swapped = False
    try:
        # Park current image dirs, then move staged ones into place.
        for sub in _IMAGE_DIRS:
            live = paths.root / sub
            if live.exists():
                os.replace(live, previous / sub)
                moved_aside.append(sub)
            staged_dir = staging / sub
            if staged_dir.exists():
                os.replace(staged_dir, live)
            else:
                live.mkdir(parents=True, exist_ok=True)
            swapped.append(sub)

        # Replace the DB file: dispose pooled connections first and
        # drop WAL sidecars so the restored file is authoritative.
        engine = getattr(state, "engine", None)
        if engine is not None:
            try:
                engine.dispose()
            except Exception:
                pass
        if paths.db_path.exists():
            shutil.copy2(paths.db_path, previous / "whereabouts.sqlite3")
        for suffix in ("-wal", "-shm"):
            try:
                Path(str(paths.db_path) + suffix).unlink(missing_ok=True)
            except OSError:
                pass
        tmp_db = paths.root / f".restore-{uuid.uuid4().hex}.sqlite3"
        shutil.copy2(staged_db, tmp_db)
        os.replace(tmp_db, paths.db_path)
        db_swapped = True

        # Re-init (migrations / schema_meta) against the restored DB.
        from app.db.session import init_db

        if engine is not None:
            init_db(paths, engine=engine)
        else:
            state.engine = init_db(paths)
            from app.db.session import make_session_factory

            state.session_factory = make_session_factory(state.engine)
    except Exception:
        # Roll back image dirs and DB from the parked copies.
        for sub in swapped:
            live = paths.root / sub
            shutil.rmtree(live, ignore_errors=True)
            parked = previous / sub
            if parked.exists():
                os.replace(parked, live)
            else:
                live.mkdir(parents=True, exist_ok=True)
        parked_db = previous / "whereabouts.sqlite3"
        if db_swapped and parked_db.exists():
            engine = getattr(state, "engine", None)
            if engine is not None:
                try:
                    engine.dispose()
                except Exception:
                    pass
            for suffix in ("-wal", "-shm"):
                try:
                    Path(str(paths.db_path) + suffix).unlink(missing_ok=True)
                except OSError:
                    pass
            shutil.copy2(parked_db, paths.db_path)
        raise api_error(
            500, "restore_failed",
            "Restore failed; your previous data was kept.",
        ) from None
