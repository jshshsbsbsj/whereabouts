"""Video probing + keyframe extraction via ffmpeg/ffprobe (V2, A3).

Contract (docs/API.md): mp4/webm/mov only, <=200 MB, <=10 min,
<=60 keyframes, frames capped at 1280 px on the long edge, stored by the
caller under ``cache/frames/<scene_id>/<timestamp_ms>.jpg``.

Upload-route layout proposal (coordinator owns the route; this module
only reads what it stored)::

    library/<scene_id>.mp4|.webm|.mov   original video, byte-for-byte
                                         -> scenes.video_relpath
    library/<scene_id>.jpg              poster (middle keyframe),
                                         -> scenes.normalized_relpath
    thumbnails/<scene_id>.jpg           poster thumbnail (480 px)
    annotated/<scene_id>.jpg            poster + boxes for that frame
    cache/frames/<scene_id>/<ts>.jpg    extracted keyframes (disposable)

So a video scene reuses every existing image path (normalized /
thumbnail / annotated) for its poster, and ``video_relpath`` is the only
new file reference.  The route should: stream the upload to
``cache/staging-<scene_id>.<ext>`` enforcing the 200 MB cap while
writing, call :func:`validate_video` on the staged file (rejects with
structured ``ApiError`` before any DB row exists), then atomically move
it to ``library/<scene_id>.<ext>``, insert the scene with
``media_type='video'``, ``video_relpath`` and the probed
``duration_ms``/``width``/``height``, and enqueue.  Poster/frames are
produced later by ``app.services.video_service.process_video_scene``.

Security: subprocesses are always argv lists (never a shell), stdin is
closed, every call has a timeout, ffmpeg/ffprobe are restricted to the
``file`` protocol and the mov/matroska demuxers, and extracted frames
are only ever written inside the caller-provided output directory
under names this module constructs (``<timestamp_ms>.jpg``).
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

__all__ = [
    "probe_video",
    "validate_video",
    "extract_keyframes",
    "select_poster_frame",
    "ffmpeg_available",
    "MAX_DURATION_MS",
    "MAX_VIDEO_MB",
    "MAX_FRAMES",
    "MAX_FRAME_PX",
    "ALLOWED_EXTENSIONS",
]

MAX_DURATION_MS = 10 * 60 * 1000  # 10 minutes
MAX_VIDEO_MB = 200.0
MAX_FRAMES = 60
MAX_FRAME_PX = 1280

ALLOWED_EXTENSIONS = frozenset({".mp4", ".webm", ".mov"})
# ffprobe format_name for mp4/mov is "mov,mp4,m4a,3gp,3g2,mj2" and for
# webm "matroska,webm"; the extension (chosen by our upload route, not
# the client) plus this demuxer check together pin the container.
_FORMAT_TOKENS = {
    ".mp4": {"mov", "mp4"},
    ".mov": {"mov", "mp4"},
    ".webm": {"matroska", "webm"},
}
# Codecs a phone/browser realistically produces in these containers.
# Anything else is rejected as unsupported rather than decoded blindly.
ALLOWED_CODECS = frozenset(
    {"h264", "hevc", "vp8", "vp9", "av1", "mpeg4", "mjpeg"}
)

_SCENE_THRESHOLD = 0.30
_DEDUPE_MS = 250
_PROBE_TIMEOUT_S = 30.0
_PTS_TIME_RE = re.compile(r"pts_time:(-?\d+(?:\.\d+)?)")


class _FallbackApiError(Exception):
    """Stand-in for app.core.errors.ApiError (mirrors imaging.decode)."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.status_code = status
        self.code = code
        self.message = message


def _raise(status: int, code: str, message: str) -> None:
    """Raise ApiError, importing the real class lazily (batch races)."""
    try:
        from app.core.errors import ApiError

        raise ApiError(status, code, message)
    except ImportError:
        raise _FallbackApiError(status, code, message) from None


# ---------------------------------------------------------------------------
# Tool discovery / subprocess plumbing
# ---------------------------------------------------------------------------

def _tool(name: str) -> str | None:
    """Locate ffmpeg/ffprobe: env override, PATH, then /usr/bin."""
    override = os.environ.get(f"WHEREABOUTS_{name.upper()}", "").strip()
    if override and Path(override).is_file():
        return override
    found = shutil.which(name)
    if found:
        return found
    candidate = Path("/usr/bin") / name
    return str(candidate) if candidate.is_file() else None


def ffmpeg_available() -> bool:
    """True when both ffmpeg and ffprobe are runnable on this device."""
    return _tool("ffmpeg") is not None and _tool("ffprobe") is not None


def _require_tools() -> tuple[str, str]:
    ffmpeg, ffprobe = _tool("ffmpeg"), _tool("ffprobe")
    if not ffmpeg or not ffprobe:
        _raise(
            503,
            "video_unsupported",
            "Video processing is not available on this device "
            "(ffmpeg/ffprobe not found).",
        )
    return ffmpeg, ffprobe  # type: ignore[return-value]


def _run(argv: list[str], timeout: float) -> subprocess.CompletedProcess:
    """Run one argv-list subprocess; never a shell, stdin closed."""
    return subprocess.run(
        argv,
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
        check=False,
    )


def _input_args(path: Path) -> list[str]:
    """Hardened input options shared by ffprobe/ffmpeg invocations."""
    return [
        "-nostdin",
        "-hide_banner",
        "-protocol_whitelist", "file",
        "-format_whitelist", "mov,matroska",
        "-i", str(path),
    ]


def _checked_file(path: str | Path) -> Path:
    """Resolve ``path`` to an existing regular non-empty file."""
    candidate = Path(path)
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        _raise(422, "video_invalid", "Video file could not be read.")
    if not resolved.is_file():  # type: ignore[union-attr]
        _raise(422, "video_invalid", "Video file could not be read.")
    if resolved.stat().st_size <= 0:  # type: ignore[union-attr]
        _raise(422, "video_invalid", "Video file is empty.")
    return resolved  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Probe / validate
# ---------------------------------------------------------------------------

def probe_video(path: str | Path) -> dict[str, Any]:
    """Probe one video file with ffprobe.

    Returns ``{duration_ms, width, height, codec, format_name,
    container, size_bytes, fps}`` where width/height already account
    for rotation metadata (portrait phone videos report portrait
    dimensions, matching the auto-rotated frames ffmpeg extracts).

    Raises ApiError ``video_invalid`` (unreadable / no video stream /
    no duration) or ``video_unsupported`` (container or codec outside
    the mp4/webm/mov allowlist, or ffmpeg missing).  Duration/size caps
    are *not* enforced here; see :func:`validate_video`.
    """
    _, ffprobe = _require_tools()
    resolved = _checked_file(path)
    ext = resolved.suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        _raise(
            415,
            "video_unsupported",
            "Unsupported video container. Supported: MP4, WebM, MOV.",
        )

    argv = [
        ffprobe, "-v", "error",
        "-protocol_whitelist", "file",
        "-format_whitelist", "mov,matroska",
        "-select_streams", "v:0",
        "-show_entries",
        "stream=codec_name,width,height,duration,avg_frame_rate,"
        "r_frame_rate:stream_tags=rotate:"
        "stream_side_data=rotation:format=format_name,duration,size",
        "-of", "json",
        str(resolved),
    ]
    try:
        proc = _run(argv, timeout=_PROBE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        _raise(422, "video_invalid", "Video could not be probed in time.")
    if proc.returncode != 0:
        _raise(422, "video_invalid", "Video file could not be decoded.")
    try:
        payload = json.loads(proc.stdout or "{}")
    except (ValueError, TypeError):
        _raise(422, "video_invalid", "Video file could not be decoded.")

    streams = payload.get("streams") or []
    if not streams:
        _raise(422, "video_invalid", "File contains no video stream.")
    stream = streams[0]
    fmt = payload.get("format") or {}

    format_name = str(fmt.get("format_name") or "")
    tokens = {t.strip() for t in format_name.split(",") if t.strip()}
    if not tokens & _FORMAT_TOKENS[ext]:
        _raise(
            415,
            "video_unsupported",
            "Unsupported video container. Supported: MP4, WebM, MOV.",
        )

    codec = str(stream.get("codec_name") or "").lower()
    if codec not in ALLOWED_CODECS:
        _raise(
            415,
            "video_unsupported",
            f"Unsupported video codec '{codec or 'unknown'}'.",
        )

    try:
        width = int(stream.get("width") or 0)
        height = int(stream.get("height") or 0)
    except (TypeError, ValueError):
        width = height = 0
    if width <= 0 or height <= 0:
        _raise(422, "video_invalid", "Video has invalid dimensions.")
    if _rotation_degrees(stream) in (90, 270):
        width, height = height, width

    duration_s = _first_float(stream.get("duration"), fmt.get("duration"))
    if duration_s is None or not math.isfinite(duration_s) or duration_s <= 0:
        _raise(422, "video_invalid", "Video duration could not be determined.")

    return {
        "duration_ms": int(round(duration_s * 1000)),
        "width": width,
        "height": height,
        "codec": codec,
        "format_name": format_name,
        "container": ext.lstrip("."),
        "size_bytes": resolved.stat().st_size,
        "fps": _parse_fps(stream),
    }


def _rotation_degrees(stream: dict[str, Any]) -> int:
    for side in stream.get("side_data_list") or []:
        if isinstance(side, dict) and side.get("rotation") is not None:
            try:
                return abs(int(round(float(side["rotation"])))) % 360
            except (TypeError, ValueError):
                pass
    tags = stream.get("tags") or {}
    if tags.get("rotate") is not None:
        try:
            return abs(int(round(float(tags["rotate"])))) % 360
        except (TypeError, ValueError):
            pass
    return 0


def _first_float(*values: Any) -> float | None:
    for value in values:
        try:
            if value is not None and str(value).strip() not in ("", "N/A"):
                return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _parse_fps(stream: dict[str, Any]) -> float | None:
    for key in ("avg_frame_rate", "r_frame_rate"):
        raw = str(stream.get(key) or "")
        if "/" in raw:
            num, _, den = raw.partition("/")
            try:
                den_f = float(den)
                if den_f:
                    return float(num) / den_f
            except ValueError:
                continue
    return None


def validate_video(
    path: str | Path,
    *,
    max_mb: float = MAX_VIDEO_MB,
    max_duration_ms: int = MAX_DURATION_MS,
) -> dict[str, Any]:
    """Probe + enforce size/duration caps; returns the probe dict.

    Raises ApiError: 413 ``video_too_large`` over ``max_mb`` MiB,
    413 ``video_too_long`` over ``max_duration_ms``, plus every
    :func:`probe_video` error.  Size is checked before probing so an
    oversized file is rejected without invoking ffprobe on it.
    """
    resolved = _checked_file(path)
    max_bytes = int(float(max_mb) * 1024 * 1024)
    size = resolved.stat().st_size
    if size > max_bytes:
        _raise(
            413,
            "video_too_large",
            f"Video is {size / (1024 * 1024):.1f} MB; "
            f"the limit is {float(max_mb):g} MB.",
        )
    info = probe_video(resolved)
    if info["duration_ms"] > int(max_duration_ms):
        _raise(
            413,
            "video_too_long",
            f"Video is {info['duration_ms'] / 1000:.0f} seconds long; "
            f"the limit is {int(max_duration_ms) // 1000} seconds.",
        )
    return info


# ---------------------------------------------------------------------------
# Keyframe extraction
# ---------------------------------------------------------------------------

def extract_keyframes(
    path: str | Path,
    out_dir: str | Path,
    max_frames: int = MAX_FRAMES,
    max_px: int = MAX_FRAME_PX,
) -> list[tuple[int, Path]]:
    """Extract up to ``max_frames`` JPEG keyframes into ``out_dir``.

    Two bounded ffmpeg passes, merged:

    1. Scene-change pass — ``select='gt(scene,0.30)'`` with a minimum
       gap between selected frames so a cut-heavy video spreads its
       budget across the whole duration instead of flooding the start.
    2. Interval pass — uniform ``fps`` sampling (at least 1 fps, wider
       for long videos) so static scenes still get coverage.  This is
       also the fallback when scene detection finds nothing.

    Frames are downscaled to ``max_px`` on the long edge (never
    upscaled), deduplicated within 250 ms, capped at ``max_frames``
    (even thinning, first/last kept), and written as
    ``<timestamp_ms>.jpg`` (zero-padded to 6 digits) inside ``out_dir``;
    stale ``<digits>.jpg`` files from a previous extraction are removed.
    Returns ``[(timestamp_ms, Path), ...]`` sorted by timestamp.

    Raises ApiError ``video_invalid`` / ``video_too_long`` /
    ``video_unsupported`` (same codes as :func:`validate_video`; the
    10-minute cap is re-checked here so extraction work stays bounded
    even if a caller skipped validation).
    """
    max_frames = max(1, min(int(max_frames), MAX_FRAMES))
    max_px = max(16, min(int(max_px), MAX_FRAME_PX))
    info = validate_video(path)
    duration_s = info["duration_ms"] / 1000.0
    resolved = _checked_file(path)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    out_resolved = out.resolve()

    started = time.perf_counter()
    with tempfile.TemporaryDirectory(dir=str(out_resolved), prefix=".frames-") as tmp:
        tmp_dir = Path(tmp)
        scene_frames = _extract_pass(
            resolved, tmp_dir / "scene",
            vf=(
                f"scale='min({max_px},iw)':-2,"
                f"select='gt(scene,{_SCENE_THRESHOLD})*"
                f"(isnan(prev_selected_t)+"
                f"gte(t-prev_selected_t,{_scene_gap_s(duration_s, max_frames):.3f}))',"
                "showinfo"
            ),
            max_frames=max_frames,
            timeout=_extract_timeout_s(duration_s),
        )
        interval_frames = _extract_pass(
            resolved, tmp_dir / "interval",
            vf=(
                f"fps={_interval_fps(duration_s, max_frames):.6f},"
                f"scale='min({max_px},iw)':-2,showinfo"
            ),
            max_frames=max_frames,
            timeout=_extract_timeout_s(duration_s),
        )

        merged = _merge_frames(interval_frames, scene_frames, max_frames)
        if not merged:
            _raise(422, "video_invalid", "No frames could be extracted from the video.")

        # Clear stale frames from a previous run of this scene, then
        # move the selected frames into place under timestamp names.
        for stale in out_resolved.iterdir():
            if stale.is_file() and re.fullmatch(r"\d+\.jpg", stale.name):
                stale.unlink(missing_ok=True)
        result: list[tuple[int, Path]] = []
        for ts_ms, src in merged:
            dest = out_resolved / f"{ts_ms:06d}.jpg"
            if dest.parent != out_resolved:  # constructed name; belt+braces
                _raise(422, "video_invalid", "Frame output path is not allowed.")
            shutil.move(str(src), str(dest))
            result.append((ts_ms, dest))

    logger.info(
        "video_keyframes_extracted frames=%d duration_ms=%d elapsed_ms=%.0f",
        len(result), info["duration_ms"],
        (time.perf_counter() - started) * 1000.0,
    )
    return result


def _scene_gap_s(duration_s: float, max_frames: int) -> float:
    """Minimum seconds between scene-change frames (budget spreading)."""
    return max(0.5, duration_s / (max_frames * 2))


def _interval_fps(duration_s: float, max_frames: int) -> float:
    """Uniform sampling rate: >=1 fps, ~3/4 of the frame budget."""
    budget = max(1, int(max_frames * 0.75))
    interval_s = max(1.0, duration_s / budget)
    return 1.0 / interval_s


def _extract_timeout_s(duration_s: float) -> float:
    """Per-pass timeout scaled to duration, hard-capped at 3 minutes."""
    return min(180.0, 30.0 + duration_s)


def _extract_pass(
    source: Path,
    pass_dir: Path,
    *,
    vf: str,
    max_frames: int,
    timeout: float,
) -> list[tuple[int, Path]]:
    """One ffmpeg extraction pass; returns [(timestamp_ms, file), ...].

    Timestamps come from ``showinfo`` pts_time lines in stderr, matched
    in order to the ``%04d.jpg`` files ffmpeg wrote.  A failed pass
    returns ``[]`` (the other pass may still succeed); only if both
    fail does the caller raise.
    """
    ffmpeg, _ = _require_tools()
    pass_dir.mkdir(parents=True, exist_ok=True)
    pattern = str(pass_dir / "%04d.jpg")

    def argv(fps_mode_flag: str) -> list[str]:
        return [
            ffmpeg, "-loglevel", "info", "-y",
            *_input_args(source),
            "-map", "0:v:0", "-an", "-sn", "-dn",
            "-vf", vf,
            fps_mode_flag, "vfr",
            "-frames:v", str(max_frames),
            "-q:v", "3",
            pattern,
        ]

    try:
        proc = _run(argv("-fps_mode"), timeout=timeout)
        if proc.returncode != 0 and "fps_mode" in (proc.stderr or ""):
            # ffmpeg < 5.1 spells it -vsync.
            proc = _run(argv("-vsync"), timeout=timeout)
    except subprocess.TimeoutExpired:
        logger.warning("video_extract_pass_timeout vf_kind=%s", pass_dir.name)
        return []
    if proc.returncode != 0:
        logger.warning(
            "video_extract_pass_failed vf_kind=%s returncode=%d",
            pass_dir.name, proc.returncode,
        )
        return []

    files = sorted(pass_dir.glob("*.jpg"))
    timestamps = [
        int(round(float(m.group(1)) * 1000))
        for m in _PTS_TIME_RE.finditer(proc.stderr or "")
    ]
    if len(timestamps) != len(files):
        # showinfo/file mismatch: trust neither pairing beyond the
        # shorter list rather than mislabeling a frame's timestamp.
        logger.warning(
            "video_extract_timestamp_mismatch files=%d timestamps=%d",
            len(files), len(timestamps),
        )
        count = min(len(files), len(timestamps))
        files, timestamps = files[:count], timestamps[:count]
    return [(max(0, ts), f) for ts, f in zip(timestamps, files)]


def _merge_frames(
    interval: list[tuple[int, Path]],
    scene: list[tuple[int, Path]],
    max_frames: int,
) -> list[tuple[int, Path]]:
    """Merge interval + scene frames: dedupe near-duplicates, cap."""
    combined = sorted([*interval, *scene], key=lambda item: item[0])
    deduped: list[tuple[int, Path]] = []
    for ts_ms, frame in combined:
        if deduped and ts_ms - deduped[-1][0] < _DEDUPE_MS:
            continue
        deduped.append((ts_ms, frame))
    if len(deduped) <= max_frames:
        return deduped
    # Even thinning across the whole duration, first/last kept.
    if max_frames == 1:
        return [deduped[len(deduped) // 2]]
    indices = {
        round(i * (len(deduped) - 1) / (max_frames - 1))
        for i in range(max_frames)
    }
    return [deduped[i] for i in sorted(indices)]


def select_poster_frame(
    frames: list[tuple[int, Path]],
    duration_ms: int | None = None,
) -> tuple[int, Path] | None:
    """Pick the poster frame: closest to the temporal midpoint.

    The middle of the video avoids black/fade-in first frames and
    end-card last frames better than frame zero.  ``None`` for no
    frames.
    """
    if not frames:
        return None
    if duration_ms:
        target = duration_ms / 2
        return min(frames, key=lambda item: abs(item[0] - target))
    return frames[len(frames) // 2]
