"""Video backend tests (V2, A3): probe / validate / extract / process.

Pure video tests generate a tiny real mp4 with ffmpeg lavfi (three
colour segments with hard cuts at 0.7 s and 1.7 s plus a moving box,
3 s total) and must pass whenever ffmpeg/ffprobe exist.  DB-dependent
tests additionally need the schema-v2 columns (A2:
``scenes.media_type/duration_ms/video_relpath/frame_count``,
``detections.frame_timestamp_ms``) and skip gracefully until they land.
"""

from __future__ import annotations

import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest

from app.imaging.video import (
    extract_keyframes,
    ffmpeg_available,
    probe_video,
    select_poster_frame,
    validate_video,
)

pytestmark = pytest.mark.skipif(
    not ffmpeg_available(), reason="ffmpeg/ffprobe not available"
)


def _api_error_code(excinfo) -> str:
    return str(getattr(excinfo.value, "code", ""))


@pytest.fixture(scope="module")
def sample_mp4(tmp_path_factory) -> Path:
    """3 s, 320x240, 10 fps mp4: black|white|blue cuts + moving box.

    Segment colours differ strongly in luma (ffmpeg's scene score is
    luma-based; red->green would be invisible to it).
    """
    out = tmp_path_factory.mktemp("video") / "sample.mp4"
    base = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "color=c=black:s=320x240:d=0.7:r=10",
        "-f", "lavfi", "-i", "color=c=white:s=320x240:d=1:r=10",
        "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=1.3:r=10",
        "-filter_complex",
        "[0:v][1:v][2:v]concat=n=3:v=1:a=0,"
        "drawbox=x='mod(t*80\\,220)':y=90:w=60:h=60:color=red:t=fill[v]",
        "-map", "[v]", "-pix_fmt", "yuv420p",
    ]
    for codec_args in (["-c:v", "libx264"], ["-c:v", "mpeg4"]):
        proc = subprocess.run(
            [*base, *codec_args, str(out)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=60, check=False,
        )
        if proc.returncode == 0 and out.is_file() and out.stat().st_size > 0:
            return out
    pytest.skip("ffmpeg could not encode a sample mp4 (no x264/mpeg4)")


# ---------------------------------------------------------------------------
# Probe / validate
# ---------------------------------------------------------------------------

def test_probe_video(sample_mp4):
    info = probe_video(sample_mp4)
    assert 2500 <= info["duration_ms"] <= 3500
    assert info["width"] == 320
    assert info["height"] == 240
    assert info["codec"] in ("h264", "mpeg4")
    assert info["container"] == "mp4"
    assert info["size_bytes"] == sample_mp4.stat().st_size


def test_validate_video_ok_and_caps(sample_mp4):
    info = validate_video(sample_mp4)
    assert info["duration_ms"] > 0

    with pytest.raises(Exception) as too_long:
        validate_video(sample_mp4, max_duration_ms=1000)
    assert _api_error_code(too_long) == "video_too_long"
    assert getattr(too_long.value, "status", None) == 413

    with pytest.raises(Exception) as too_large:
        validate_video(sample_mp4, max_mb=0.000001)
    assert _api_error_code(too_large) == "video_too_large"
    assert getattr(too_large.value, "status", None) == 413


def test_validate_video_rejects_garbage_and_wrong_container(sample_mp4, tmp_path):
    garbage = tmp_path / "garbage.mp4"
    garbage.write_bytes(b"this is not a video at all" * 16)
    with pytest.raises(Exception) as invalid:
        validate_video(garbage)
    assert _api_error_code(invalid) in ("video_invalid", "video_unsupported")

    wrong_ext = tmp_path / "sample.avi"
    shutil.copy(sample_mp4, wrong_ext)
    with pytest.raises(Exception) as unsupported:
        validate_video(wrong_ext)
    assert _api_error_code(unsupported) == "video_unsupported"
    assert getattr(unsupported.value, "status", None) == 415

    with pytest.raises(Exception) as missing:
        validate_video(tmp_path / "nope.mp4")
    assert _api_error_code(missing) == "video_invalid"


# ---------------------------------------------------------------------------
# Keyframe extraction
# ---------------------------------------------------------------------------

def test_extract_keyframes_scene_plus_interval(sample_mp4, tmp_path):
    from PIL import Image

    out_dir = tmp_path / "frames"
    started = time.perf_counter()
    frames = extract_keyframes(sample_mp4, out_dir, max_frames=60)
    elapsed = time.perf_counter() - started
    print(f"\nextract_keyframes(3s sample): {len(frames)} frames in {elapsed:.3f}s")

    assert 3 <= len(frames) <= 60
    timestamps = [ts for ts, _ in frames]
    assert timestamps == sorted(timestamps)
    assert all(0 <= ts <= 3000 for ts in timestamps)
    # Interval coverage at 0/1/2 s plus scene cuts near 0.7/1.7 s.
    assert timestamps[0] == 0
    assert any(abs(ts - 700) <= 150 for ts in timestamps), timestamps
    assert any(abs(ts - 1700) <= 150 for ts in timestamps), timestamps
    for ts, frame_path in frames:
        assert frame_path.parent == out_dir.resolve()
        assert frame_path.name == f"{ts:06d}.jpg"
        assert frame_path.is_file() and frame_path.stat().st_size > 0
        with Image.open(frame_path) as img:
            assert img.format == "JPEG"
            assert max(img.size) <= 1280

    poster = select_poster_frame(frames, duration_ms=3000)
    assert poster is not None
    assert abs(poster[0] - 1500) == min(abs(ts - 1500) for ts in timestamps)


def test_extract_keyframes_respects_cap_and_clears_stale(sample_mp4, tmp_path):
    out_dir = tmp_path / "frames"
    frames = extract_keyframes(sample_mp4, out_dir, max_frames=3)
    assert 1 <= len(frames) <= 3
    assert len(list(out_dir.glob("*.jpg"))) == len(frames)

    # A second, smaller extraction must not leave stale frames behind.
    frames = extract_keyframes(sample_mp4, out_dir, max_frames=2)
    assert len(frames) <= 2
    assert len(list(out_dir.glob("*.jpg"))) == len(frames)


def test_select_poster_frame_empty():
    assert select_poster_frame([]) is None
    assert select_poster_frame([], duration_ms=3000) is None


# ---------------------------------------------------------------------------
# DB processing (needs schema v2 from A2; skips until it lands)
# ---------------------------------------------------------------------------

def _v2_columns_present() -> bool:
    from app.db.models import Detection, Scene

    scene_cols = Scene.__table__.columns
    det_cols = Detection.__table__.columns
    return all(
        name in scene_cols
        for name in ("media_type", "duration_ms", "video_relpath", "frame_count")
    ) and "frame_timestamp_ms" in det_cols


requires_v2 = pytest.mark.skipif(
    not _v2_columns_present(),
    reason="schema v2 video columns not present yet (A2)",
)


def _make_video_scene(tmp_path: Path, sample_mp4: Path):
    """Temp DB + data dir with one pending video scene; returns bundle."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.core.paths import DataPaths
    from app.db.models import Base, ProcessingJob, Scene

    paths = DataPaths(tmp_path / "data").ensure()
    engine = create_engine(f"sqlite:///{tmp_path / 'test.sqlite3'}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    scene_id = str(uuid.uuid4())
    shutil.copy(sample_mp4, paths.library / f"{scene_id}.mp4")
    with session_factory() as session:
        session.add(Scene(
            id=scene_id,
            status="pending",
            media_type="video",
            video_relpath=f"library/{scene_id}.mp4",
        ))
        session.add(ProcessingJob(
            id=str(uuid.uuid4()), scene_id=scene_id, status="pending",
        ))
        session.commit()
    return paths, session_factory, scene_id


@requires_v2
def test_process_video_scene_with_fake_provider(sample_mp4, tmp_path):
    from app.db.models import Detection, ProcessingJob, Scene
    from app.services.video_service import process_video_scene
    from app.vision.providers.fake import FakeProvider

    paths, session_factory, scene_id = _make_video_scene(tmp_path, sample_mp4)
    status = process_video_scene(
        session_factory, paths, scene_id, FakeProvider(), 0.35, 416,
    )
    assert status == "completed"

    with session_factory() as session:
        scene = session.get(Scene, scene_id)
        assert scene.status == "completed"
        assert scene.media_type == "video"
        assert 2500 <= scene.duration_ms <= 3500
        assert scene.frame_count >= 3
        assert scene.width == 320 and scene.height == 240
        assert scene.inference_ms is not None and scene.inference_ms >= 0
        assert scene.normalized_relpath == f"library/{scene_id}.jpg"
        assert scene.thumbnail_relpath == f"thumbnails/{scene_id}.jpg"

        detections = session.query(Detection).filter(
            Detection.scene_id == scene_id
        ).all()
        # FakeProvider reports book+cup on every frame.
        assert len(detections) == scene.frame_count * 2
        assert all(d.frame_timestamp_ms is not None for d in detections)
        assert all(0 <= d.frame_timestamp_ms <= 3000 for d in detections)
        assert {d.class_label for d in detections} == {"book", "cup"}

        job = session.query(ProcessingJob).filter(
            ProcessingJob.scene_id == scene_id
        ).one()
        assert job.status == "completed"

    assert (paths.library / f"{scene_id}.jpg").is_file()       # poster
    assert (paths.thumbnails / f"{scene_id}.jpg").is_file()    # thumbnail
    frames = list((paths.cache / "frames" / scene_id).glob("*.jpg"))
    assert len(frames) == scene.frame_count


@requires_v2
def test_process_video_scene_without_provider_is_honest(sample_mp4, tmp_path):
    from app.db.models import Detection, Scene
    from app.services.video_service import process_video_scene

    paths, session_factory, scene_id = _make_video_scene(tmp_path, sample_mp4)
    status = process_video_scene(session_factory, paths, scene_id, None, 0.35, 416)
    assert status == "failed"

    with session_factory() as session:
        scene = session.get(Scene, scene_id)
        assert scene.status == "failed"
        assert scene.processing_error_code == "model_not_installed"
        # Poster/frames preserved for retry; nothing fabricated.
        assert scene.frame_count >= 3
        assert session.query(Detection).filter(
            Detection.scene_id == scene_id
        ).count() == 0
    assert (paths.library / f"{scene_id}.jpg").is_file()


@requires_v2
def test_coordinator_routes_video_scene(sample_mp4, tmp_path):
    from app.db.models import Scene
    from app.processing.coordinator import ProcessingCoordinator
    from app.vision.providers.fake import FakeProvider

    paths, session_factory, scene_id = _make_video_scene(tmp_path, sample_mp4)
    coordinator = ProcessingCoordinator(
        session_factory=session_factory,
        paths=paths,
        provider_getter=lambda: FakeProvider(),
        settings_getter=lambda: {"confidence_threshold": 0.35, "inference_size": 416},
    )
    assert coordinator.process_scene(scene_id) == "completed"
    with session_factory() as session:
        scene = session.get(Scene, scene_id)
        assert scene.status == "completed"
        assert scene.frame_count >= 3
