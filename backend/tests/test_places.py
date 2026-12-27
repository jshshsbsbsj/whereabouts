"""Schema v2 migration + places service tests (V2 specialist A2).

Covers: fresh DB creates the full v2 schema, a hand-crafted v1
database upgrades in place (data preserved, defaults applied,
idempotent), places CRUD/validation/duplicate rejection, delete
nulling scene place_id, and presence/changes/suggestions honesty
semantics with scenes seeded at different times.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from app.db.models import Detection, Place, Scene, SceneEmbedding, SchemaMeta
from app.db.session import SCHEMA_VERSION, _migrate_v2, init_db, make_session_factory
from app.services import places_service as ps

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def session(tmp_path: Path):
    engine = init_db(tmp_path / "data")
    factory = make_session_factory(engine)
    with factory() as sess:
        yield sess
        sess.commit()


def _scene(
    session: Session,
    *,
    place_id: str | None = None,
    when: datetime,
    labels: list[str] | None = None,
    status: str = "completed",
    hidden_labels: list[str] | None = None,
    **kwargs,
) -> Scene:
    scene = Scene(
        place_id=place_id,
        captured_at=when,
        created_at=when,
        updated_at=when,
        status=status,
        **kwargs,
    )
    session.add(scene)
    session.flush()
    for i, label in enumerate(labels or []):
        session.add(
            Detection(
                scene_id=scene.id, class_id=i, class_label=label,
                display_label=label, confidence=0.9,
                x1=0.1, y1=0.1, x2=0.5, y2=0.5, created_at=when,
            )
        )
    for i, label in enumerate(hidden_labels or []):
        session.add(
            Detection(
                scene_id=scene.id, class_id=90 + i, class_label=label,
                display_label=label, confidence=0.9,
                x1=0.1, y1=0.1, x2=0.5, y2=0.5, is_hidden=True, created_at=when,
            )
        )
    session.flush()
    return scene


# ---------------------------------------------------------------------------
# Schema / migration
# ---------------------------------------------------------------------------


def test_fresh_db_has_full_v2_schema(tmp_path: Path):
    engine = init_db(tmp_path / "data")
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {"places", "scene_embeddings", "scenes", "detections"} <= tables

    scene_cols = {c["name"] for c in inspector.get_columns("scenes")}
    assert {"media_type", "place_id", "duration_ms", "video_relpath", "frame_count"} <= scene_cols
    det_cols = {c["name"] for c in inspector.get_columns("detections")}
    assert {"frame_timestamp_ms", "embedding", "source"} <= det_cols
    place_cols = {c["name"] for c in inspector.get_columns("places")}
    assert place_cols == {
        "id", "name", "normalized_name", "icon", "color", "created_at", "updated_at",
    }
    emb_cols = {c["name"] for c in inspector.get_columns("scene_embeddings")}
    assert emb_cols == {"scene_id", "embedding", "model_id", "created_at"}

    assert "ix_scenes_place_id" in {i["name"] for i in inspector.get_indexes("scenes")}
    assert "ix_scenes_media_type" in {i["name"] for i in inspector.get_indexes("scenes")}
    assert "ix_detections_frame_timestamp_ms" in {
        i["name"] for i in inspector.get_indexes("detections")
    }

    factory = make_session_factory(engine)
    with factory() as sess:
        assert SCHEMA_VERSION == 2
        assert sess.get(SchemaMeta, "schema_version").value == "2"
        scene = _scene(sess, when=NOW, labels=["cup"])
        assert scene.media_type == "image"
        assert scene.frame_count == 0
        assert scene.place_id is None
        det = sess.scalar(select(Detection))
        assert det.source == "detector"
        assert det.frame_timestamp_ms is None and det.embedding is None
        sess.commit()


_V1_SCENES_DDL = """
CREATE TABLE scenes (
    id VARCHAR(36) PRIMARY KEY, title VARCHAR(200), note TEXT,
    captured_at DATETIME, created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL, normalized_relpath VARCHAR(512),
    thumbnail_relpath VARCHAR(512), annotated_relpath VARCHAR(512),
    width INTEGER, height INTEGER, content_sha256 VARCHAR(64),
    status VARCHAR(16) NOT NULL, processing_error_code VARCHAR(64),
    provider_id VARCHAR(64), model_name VARCHAR(128),
    inference_ms FLOAT, is_demo BOOLEAN NOT NULL
)"""

_V1_DETECTIONS_DDL = """
CREATE TABLE detections (
    id VARCHAR(36) PRIMARY KEY,
    scene_id VARCHAR(36) NOT NULL REFERENCES scenes(id) ON DELETE CASCADE,
    class_id INTEGER NOT NULL, class_label VARCHAR(128) NOT NULL,
    display_label VARCHAR(128) NOT NULL, confidence FLOAT NOT NULL,
    x1 FLOAT NOT NULL, y1 FLOAT NOT NULL, x2 FLOAT NOT NULL, y2 FLOAT NOT NULL,
    is_hidden BOOLEAN NOT NULL, is_user_edited BOOLEAN NOT NULL,
    created_at DATETIME NOT NULL
)"""


def test_migration_v1_to_v2_upgrades_in_place(tmp_path: Path):
    db_file = tmp_path / "v1.db"
    raw = sqlite3.connect(db_file)
    raw.execute("CREATE TABLE schema_meta (key VARCHAR(128) PRIMARY KEY, value TEXT NOT NULL)")
    raw.execute("INSERT INTO schema_meta VALUES ('schema_version', '1')")
    raw.execute(_V1_SCENES_DDL)
    raw.execute(_V1_DETECTIONS_DDL)
    raw.execute(
        "INSERT INTO scenes (id, title, captured_at, created_at, updated_at,"
        " status, is_demo) VALUES ('scene-1', 'old photo',"
        " '2026-12-01 10:00:00', '2026-12-01 10:00:00',"
        " '2026-12-01 10:00:00', 'completed', 0)"
    )
    raw.execute(
        "INSERT INTO detections (id, scene_id, class_id, class_label,"
        " display_label, confidence, x1, y1, x2, y2, is_hidden,"
        " is_user_edited, created_at) VALUES ('det-1', 'scene-1', 41,"
        " 'cup', 'cup', 0.9, 0.1, 0.1, 0.5, 0.5, 0, 0,"
        " '2026-12-01 10:00:00')"
    )
    raw.commit()
    raw.close()

    engine = create_engine(f"sqlite:///{db_file}")
    init_db(engine=engine)

    inspector = inspect(engine)
    assert {"places", "scene_embeddings"} <= set(inspector.get_table_names())
    assert {"media_type", "place_id", "duration_ms", "video_relpath", "frame_count"} <= {
        c["name"] for c in inspector.get_columns("scenes")
    }
    assert {"frame_timestamp_ms", "embedding", "source"} <= {
        c["name"] for c in inspector.get_columns("detections")
    }
    assert "ix_scenes_place_id" in {i["name"] for i in inspector.get_indexes("scenes")}
    assert "ix_scenes_media_type" in {i["name"] for i in inspector.get_indexes("scenes")}
    assert "ix_detections_frame_timestamp_ms" in {
        i["name"] for i in inspector.get_indexes("detections")
    }

    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT title, media_type, place_id, duration_ms,"
                 " video_relpath, frame_count FROM scenes WHERE id='scene-1'")
        ).one()
        assert row == ("old photo", "image", None, None, None, 0)
        det = conn.execute(
            text("SELECT source, frame_timestamp_ms, embedding"
                 " FROM detections WHERE id='det-1'")
        ).one()
        assert det == ("detector", None, None)
        version = conn.execute(
            text("SELECT value FROM schema_meta WHERE key='schema_version'")
        ).scalar()
        assert version == "2"

    # Idempotent: re-running the v2 step and init_db changes nothing.
    _migrate_v2(engine)
    init_db(engine=engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM scenes")).scalar() == 1


def test_v2_video_and_embedding_fields_roundtrip(session: Session):
    place = ps.create_place(session, "Desk")
    scene = _scene(
        session, place_id=place["id"], when=NOW, labels=[],
        media_type="video", duration_ms=42000,
        video_relpath="library/clip.mp4", frame_count=12,
    )
    session.add(Detection(
        scene_id=scene.id, class_id=0, class_label="keys",
        display_label="keys", confidence=0.7, x1=0.1, y1=0.1, x2=0.3,
        y2=0.3, frame_timestamp_ms=5000, embedding=b"\x00\x00\x80?",
        source="open_vocab",
    ))
    session.add(SceneEmbedding(
        scene_id=scene.id, embedding=b"\x00\x00\x00@", model_id="test-model",
    ))
    session.flush()
    session.expire_all()

    loaded = session.get(Scene, scene.id)
    assert loaded.media_type == "video" and loaded.duration_ms == 42000
    assert loaded.frame_count == 12 and loaded.place.name == "Desk"
    det = loaded.detections[0]
    assert det.frame_timestamp_ms == 5000 and det.source == "open_vocab"
    assert det.embedding == b"\x00\x00\x80?"
    assert loaded.scene_embedding.model_id == "test-model"


# ---------------------------------------------------------------------------
# CRUD + validation
# ---------------------------------------------------------------------------


def test_crud_and_list_stats(session: Session):
    kitchen = ps.create_place(session, "Kitchen", icon="🍳", color="#f59e0b")
    assert kitchen == {
        "id": kitchen["id"], "name": "Kitchen", "icon": "🍳",
        "color": "#f59e0b", "scene_count": 0, "last_scene_at": None,
        "created_at": kitchen["created_at"],
    }
    garage = ps.create_place(session, "garage")
    _scene(session, place_id=kitchen["id"], when=NOW - timedelta(days=2), labels=["cup"])
    _scene(session, place_id=kitchen["id"], when=NOW - timedelta(days=1), labels=["cup"])
    _scene(session, place_id=None, when=NOW, labels=["cup"])

    listed = ps.list_places(session)
    assert [p["name"] for p in listed] == ["garage", "Kitchen"]  # normalized order
    by_name = {p["name"]: p for p in listed}
    assert by_name["Kitchen"]["scene_count"] == 2
    assert by_name["Kitchen"]["last_scene_at"] == "2026-12-25T12:00:00Z"
    assert by_name["garage"]["scene_count"] == 0
    assert by_name["garage"]["last_scene_at"] is None

    assert ps.get_place(session, kitchen["id"])["scene_count"] == 2
    assert ps.get_place(session, "no-such-id") is None

    updated = ps.update_place(session, garage["id"], name="Garage", icon=None)
    assert updated["name"] == "Garage" and updated["icon"] is None
    # Renaming to own name in different case is allowed.
    assert ps.update_place(session, garage["id"], name="GARAGE")["name"] == "GARAGE"
    # Omitted fields untouched; explicit None clears.
    ps.update_place(session, kitchen["id"], color=None)
    after = ps.get_place(session, kitchen["id"])
    assert after["icon"] == "🍳" and after["color"] is None
    assert ps.update_place(session, "no-such-id", name="X") is None


def test_validation_and_duplicate_rejection(session: Session):
    with pytest.raises(ValueError, match="required"):
        ps.create_place(session, "   ")
    with pytest.raises(ValueError, match="at most 80"):
        ps.create_place(session, "x" * 81)
    assert ps.create_place(session, "  Living   Room ")["name"] == "Living Room"

    with pytest.raises(ValueError, match="already exists"):
        ps.create_place(session, "living room")
    with pytest.raises(ValueError, match="already exists"):
        ps.create_place(session, "LIVING  ROOM")

    other = ps.create_place(session, "Bedroom")
    with pytest.raises(ValueError, match="already exists"):
        ps.update_place(session, other["id"], name="Living Room")
    with pytest.raises(ValueError, match="required"):
        ps.update_place(session, other["id"], name="")


def test_delete_place_nulls_scene_place(session: Session):
    place = ps.create_place(session, "Kitchen")
    scene = _scene(session, place_id=place["id"], when=NOW, labels=["cup"])
    session.commit()

    assert ps.delete_place(session, place["id"]) is True
    session.commit()
    session.expire_all()
    assert ps.get_place(session, place["id"]) is None
    surviving = session.get(Scene, scene.id)
    assert surviving is not None and surviving.place_id is None
    assert ps.delete_place(session, place["id"]) is False


# ---------------------------------------------------------------------------
# Detail: presence / changes / suggestions
# ---------------------------------------------------------------------------


def _seed_kitchen(session: Session) -> str:
    place = ps.create_place(session, "Kitchen")
    pid = place["id"]
    _scene(session, place_id=pid, when=NOW - timedelta(days=20),
           labels=["backpack", "cup", "cup", "umbrella"])
    _scene(session, place_id=pid, when=NOW - timedelta(days=10), labels=["cup"])
    _scene(session, place_id=pid, when=NOW - timedelta(days=1),
           labels=["backpack", "cup"], hidden_labels=["person"])
    return pid


def test_place_detail_presence_changes_suggestions(session: Session):
    pid = _seed_kitchen(session)
    # A newer pending scene is latest_scene but not absence evidence.
    pending = _scene(session, place_id=pid, when=NOW - timedelta(hours=12),
                     labels=[], status="pending")

    detail = ps.place_detail(session, pid, now=NOW)
    assert detail["name"] == "Kitchen"
    assert detail["scene_count"] == 4
    assert detail["last_scene_at"] == "2026-12-26T00:00:00Z"
    assert detail["latest_scene"]["id"] == pending.id
    assert detail["latest_scene"]["media_type"] == "image"
    assert detail["latest_scene"]["place_id"] == pid
    assert detail["latest_scene"]["place_name"] == "Kitchen"
    assert detail["latest_scene"]["frame_count"] == 0

    presence = {p["label"]: p for p in detail["presence"]}
    assert set(presence) == {"backpack", "cup", "umbrella"}  # hidden excluded
    assert presence["cup"] == {
        "label": "cup", "last_seen_at": "2026-12-25T12:00:00Z",
        "scene_count": 3, "total_detections": 4,
    }
    assert presence["backpack"]["scene_count"] == 2
    assert presence["backpack"]["total_detections"] == 2
    assert presence["umbrella"]["last_seen_at"] == "2026-12-06T12:00:00Z"
    # Most recently seen first.
    assert detail["presence"][-1]["label"] == "umbrella"

    changes = {(c["label"], c["kind"]) for c in detail["changes"]}
    assert ("backpack", "appeared") in changes
    assert ("cup", "appeared") in changes
    assert ("umbrella", "appeared") in changes
    assert ("backpack", "not_detected_since") in changes
    assert ("umbrella", "not_detected_since") in changes
    assert ("backpack", "returned") in changes
    assert ("cup", "not_detected_since") not in changes
    # Most recent first: backpack returned in the newest completed scene.
    assert detail["changes"][0]["label"] == "backpack"
    assert detail["changes"][0]["kind"] == "returned"
    assert detail["changes"][0]["at"] == "2026-12-25T12:00:00Z"
    for change in detail["changes"]:
        assert "not a specific physical object" in change["caveat"]
        assert "not detected in recent scenes of this place" in change["caveat"].lower()

    suggestions = {(s["kind"], s["label"]) for s in detail["suggestions"]}
    # Umbrella last detected 20 days ago with newer scenes since.
    assert ("not_seen_recently", "umbrella") in suggestions
    assert ("not_seen_recently", "backpack") not in suggestions
    assert ("not_seen_recently", "cup") not in suggestions
    # Recent scene exists, so no stale-place suggestion.
    assert ("stale_place", None) not in suggestions
    umbrella = next(s for s in detail["suggestions"] if s["label"] == "umbrella")
    assert "not been detected in recent scenes of this place" in umbrella["message"]
    assert umbrella["last_seen_at"] == "2026-12-06T12:00:00Z"


def test_place_detail_stale_and_empty(session: Session):
    garage = ps.create_place(session, "Garage")
    _scene(session, place_id=garage["id"], when=NOW - timedelta(days=20),
           labels=["bicycle"])
    detail = ps.place_detail(session, garage["id"], now=NOW)
    kinds = {(s["kind"], s["label"]) for s in detail["suggestions"]}
    assert ("stale_place", None) in kinds
    # Bicycle not seen for 20 days, but no newer scene is evidence of
    # absence — wording must not claim recent-scene absence.
    bicycle = next(s for s in detail["suggestions"] if s["label"] == "bicycle")
    assert "no newer scene" in bicycle["message"]
    assert detail["latest_scene"]["top_labels"] == ["bicycle"]

    empty = ps.create_place(session, "Attic")
    row = session.get(Place, empty["id"])
    row.created_at = NOW - timedelta(days=30)
    session.flush()
    detail = ps.place_detail(session, empty["id"], now=NOW)
    assert detail["latest_scene"] is None
    assert detail["presence"] == [] and detail["changes"] == []
    assert [(s["kind"], s["label"], s["last_seen_at"]) for s in detail["suggestions"]] == [
        ("stale_place", None, None)
    ]

    fresh = ps.create_place(session, "Porch")
    detail = ps.place_detail(session, fresh["id"], now=NOW)
    assert detail["suggestions"] == []

    assert ps.place_detail(session, "no-such-id", now=NOW) is None
