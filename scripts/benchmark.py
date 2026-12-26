#!/usr/bin/env python3
"""WHEREABOUTS performance benchmark (PRD Agents 39/45).

Measures, on the machine it runs on, with real code paths only:

a) Backend startup: cold import of ``app.main`` + ``create_app()`` +
   lifespan (DB init, coordinator start) + first ``GET /api/v1/health``
   via FastAPI ``TestClient`` against a fresh temporary data dir, then
   warm health latency. A second app creation (imports already warm)
   is reported separately so import cost is not hidden or double-counted.
b) Model: YOLOX-Nano cold load (includes the ``onnxruntime`` import,
   which happens inside the provider's session creation), first
   inference, then warm inference x N (default 20) on a real photo
   (``--image``, default ``/tmp/coco_test.jpg`` when present, otherwise
   a generated synthetic image — the source is always reported).
c) Search latency at 100 / 1,000 / 10,000 detection rows: a temporary
   SQLite DB is seeded directly through the SQLAlchemy models
   (10 detections per scene, labels cycling the 80 COCO categories),
   then ``search_service.search`` is timed. Seeding time is reported
   separately and excluded from search latency.
d) Compare latency (``compare_service.compare_scenes`` on two seeded
   scenes) at each seeded size.
e) Process memory: current RSS (``/proc/self/status`` on Linux,
   ``psapi`` on Windows) and peak RSS (``resource.getrusage``) sampled
   after each stage.

Output is a human-readable table followed by a JSON document with the
same numbers (``--json-only`` suppresses the table, ``--json-out PATH``
also writes the JSON to a file). Nothing here fabricates numbers:
every value is measured in this process, and a missing model or image
is reported as such instead of being silently substituted.

Usage (from the repo root, venv active)::

    .venv/bin/python scripts/benchmark.py
    .venv/bin/python scripts/benchmark.py --image path/to/photo.jpg
    .venv/bin/python scripts/benchmark.py --json-out /tmp/bench.json

Exit code is 0 only if every section ran; a missing model file yields
exit code 1 with the model section marked ``not_installed`` (the other
sections still run). Percentiles use linear interpolation between
closest ranks (NumPy's default method).
"""

from __future__ import annotations

import time

_PROCESS_T0 = time.perf_counter()  # before any heavy import, for (a)

import argparse
import gc
import json
import os
import platform
import statistics
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
DEFAULT_IMAGE = Path("/tmp/coco_test.jpg")
DETECTIONS_PER_SCENE = 10

# Stage 0 targets that this script can actually verify (docs/STAGE0_REPORT.md
# section 9). The "<2.5 s shell" target is a frontend/browser metric and is
# deliberately NOT evaluated here.
TARGETS = {
    "search_p95_ms_at_10000_detections": 300.0,
    "warm_inference_p50_ms": 2500.0,
    "peak_rss_mb_excl_model_note": 700.0,
}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _ms(seconds: float) -> float:
    return round(seconds * 1000.0, 3)


def percentile(samples: list[float], pct: float) -> float:
    """Linear-interpolation percentile (NumPy default), pct in 0..100."""
    if not samples:
        raise ValueError("percentile of empty sample set")
    ordered = sorted(samples)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    frac = rank - low
    return ordered[low] + (ordered[high] - ordered[low]) * frac


def summarize(samples_ms: list[float]) -> dict[str, Any]:
    """n/min/p50/p95/max/mean for a list of millisecond samples."""
    return {
        "n": len(samples_ms),
        "min_ms": round(min(samples_ms), 3),
        "p50_ms": round(percentile(samples_ms, 50), 3),
        "p95_ms": round(percentile(samples_ms, 95), 3),
        "max_ms": round(max(samples_ms), 3),
        "mean_ms": round(statistics.fmean(samples_ms), 3),
    }


def time_calls(fn: Callable[[], Any], iterations: int, warmup: int = 0) -> tuple[list[float], Any]:
    """Run ``fn`` warmup+iterations times; return (samples_ms, last_result)."""
    result = None
    for _ in range(warmup):
        result = fn()
    samples: list[float] = []
    for _ in range(iterations):
        start = time.perf_counter()
        result = fn()
        samples.append(_ms(time.perf_counter() - start))
    return samples, result


def current_rss_mb() -> float | None:
    """Current resident set size in MiB, or None if unavailable."""
    status = Path("/proc/self/status")
    if status.is_file():
        try:
            for line in status.read_text(encoding="utf-8").splitlines():
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024.0, 2)  # kB -> MiB
        except (OSError, ValueError, IndexError):
            pass
    if sys.platform == "win32":  # pragma: no cover - exercised on Windows only
        try:
            import ctypes
            from ctypes import wintypes

            class _Counters(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = _Counters()
            counters.cb = ctypes.sizeof(_Counters)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(
                handle, ctypes.byref(counters), counters.cb
            ):
                return round(counters.WorkingSetSize / (1024.0 * 1024.0), 2)
        except Exception:
            return None
    return None


def peak_rss_mb() -> float | None:
    """Peak RSS in MiB via ``resource.getrusage`` (Unix), else None.

    ``ru_maxrss`` is in kibibytes on Linux and bytes on macOS.
    """
    try:
        import resource
    except ImportError:  # Windows has no resource module
        return None
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return round(raw / (1024.0 * 1024.0), 2)
    return round(raw / 1024.0, 2)


def rss_sample() -> dict[str, float | None]:
    return {"current_rss_mb": current_rss_mb(), "peak_rss_mb": peak_rss_mb()}


def _cpu_model() -> str | None:
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        try:
            for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return platform.processor() or None


def _total_ram_mb() -> float | None:
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        try:
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal:"):
                    return round(int(line.split()[1]) / 1024.0, 1)
        except (OSError, ValueError, IndexError):
            pass
    try:
        return round(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / (1024.0 * 1024.0), 1)
    except (ValueError, OSError, AttributeError):
        return None


def _package_versions() -> dict[str, str | None]:
    from importlib import metadata

    versions: dict[str, str | None] = {}
    for dist in ("fastapi", "SQLAlchemy", "onnxruntime", "numpy", "Pillow", "opencv-python-headless"):
        try:
            versions[dist] = metadata.version(dist)
        except metadata.PackageNotFoundError:
            versions[dist] = None
    return versions


def hardware_info() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "cpu_model": _cpu_model(),
        "cpu_count": os.cpu_count(),
        "total_ram_mb": _total_ram_mb(),
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "packages": _package_versions(),
    }


# ---------------------------------------------------------------------------
# (a) Backend startup + health
# ---------------------------------------------------------------------------

def bench_startup(health_iterations: int) -> dict[str, Any]:
    """Cold import + create_app + lifespan + health, on temp data dirs.

    The model is intentionally not installed in the temp data dir: the
    provider is lazy, so startup must not depend on weights. The health
    payload's model state is reported verbatim.
    """
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))

    import_start = time.perf_counter()
    from fastapi.testclient import TestClient

    from app.core.config import Settings
    from app.main import create_app  # module level also builds `app`

    import_ms = _ms(time.perf_counter() - import_start)
    # Time from process start (interpreter + stdlib + backend imports).
    process_to_imported_ms = _ms(time.perf_counter() - _PROCESS_T0)

    def one_boot() -> tuple[dict[str, float], dict[str, Any], list[float]]:
        with tempfile.TemporaryDirectory(prefix="whereabouts-bench-") as tmp:
            settings = Settings(data_dir=Path(tmp), provider="yolox")
            start = time.perf_counter()
            app = create_app(settings)
            create_ms = _ms(time.perf_counter() - start)

            start = time.perf_counter()
            with TestClient(app) as client:  # lifespan: dirs, DB, coordinator
                lifespan_ms = _ms(time.perf_counter() - start)
                start = time.perf_counter()
                response = client.get("/api/v1/health")
                first_health_ms = _ms(time.perf_counter() - start)
                payload = response.json()
                samples, _ = time_calls(
                    lambda: client.get("/api/v1/health"), health_iterations
                )
            return (
                {
                    "create_app_ms": create_ms,
                    "lifespan_ms": lifespan_ms,
                    "first_health_ms": first_health_ms,
                },
                {"status_code": response.status_code, "payload": payload},
                samples,
            )

    cold_boot, health, warm_samples = one_boot()
    warm_boot, _, _ = one_boot()  # imports warm; fresh temp DB again

    return {
        "cold_import_ms": import_ms,
        "process_start_to_backend_imported_ms": process_to_imported_ms,
        "cold_boot": cold_boot,
        "cold_total_import_plus_boot_plus_first_health_ms": round(
            import_ms
            + cold_boot["create_app_ms"]
            + cold_boot["lifespan_ms"]
            + cold_boot["first_health_ms"],
            3,
        ),
        "second_boot_imports_warm": warm_boot,
        "health": health,
        "warm_health": summarize(warm_samples),
        "note": (
            "Temp data dir has no model weights; provider is lazy so "
            "startup/health do not load the model (see model state above)."
        ),
    }


# ---------------------------------------------------------------------------
# (b) Model cold load + warm inference
# ---------------------------------------------------------------------------

def _load_benchmark_image(image_arg: str | None) -> tuple[Any, dict[str, Any]]:
    """Return (PIL image, provenance). Never silently substitutes."""
    from PIL import Image, ImageDraw

    path: Path | None = None
    source: str
    if image_arg:
        path = Path(image_arg).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"--image file not found: {path}")
        source = "cli_arg"
    elif DEFAULT_IMAGE.is_file():
        path = DEFAULT_IMAGE
        source = "default_/tmp/coco_test.jpg"
    else:
        source = "generated_synthetic"

    if path is not None:
        with Image.open(path) as opened:
            image = opened.convert("RGB")
            image.load()
        info = {
            "source": source,
            "path": str(path),
            "file_bytes": path.stat().st_size,
            "width": image.width,
            "height": image.height,
        }
        return image, info

    # Deterministic synthetic fallback: gradient + shapes, 640x480.
    image = Image.new("RGB", (640, 480), (114, 140, 170))
    draw = ImageDraw.Draw(image)
    for y in range(480):
        draw.line([(0, y), (640, y)], fill=(80 + y // 6, 110, 160 - y // 8))
    draw.rectangle([80, 200, 300, 420], fill=(180, 60, 50))
    draw.ellipse([360, 120, 560, 320], fill=(240, 210, 90))
    draw.rectangle([420, 330, 600, 450], fill=(60, 160, 90))
    return image, {
        "source": source,
        "path": None,
        "file_bytes": None,
        "width": image.width,
        "height": image.height,
    }


def bench_model(
    image_arg: str | None,
    data_dir: Path,
    runs: int,
    confidence: float,
    inference_size: int,
) -> dict[str, Any]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.core.paths import DataPaths
    from app.vision.providers.yolox import YoloxProvider

    image, image_info = _load_benchmark_image(image_arg)
    provider = YoloxProvider(DataPaths(data_dir), "nano")
    model_path = provider.model_path
    base: dict[str, Any] = {
        "provider": provider.provider_id,
        "model_name": provider.name,
        "model_path": str(model_path),
        "model_file_bytes": model_path.stat().st_size if model_path.is_file() else None,
        "image": image_info,
        "confidence_threshold": confidence,
        "inference_size": inference_size,
    }
    if not model_path.is_file():
        return {**base, "status": "not_installed"}

    start = time.perf_counter()
    provider.load()  # includes onnxruntime import + session creation
    cold_load_ms = _ms(time.perf_counter() - start)

    start = time.perf_counter()
    first = provider.detect(image, confidence=confidence, inference_size=inference_size)
    first_inference_ms = _ms(time.perf_counter() - start)

    samples, last = time_calls(
        lambda: provider.detect(
            image, confidence=confidence, inference_size=inference_size
        ),
        runs,
    )
    detections = [
        {"label": d.label, "confidence": round(float(d.confidence), 4)}
        for d in sorted(last, key=lambda d: d.confidence, reverse=True)
    ]
    return {
        **base,
        "status": "ok",
        "cold_load_ms": cold_load_ms,
        "first_inference_ms": first_inference_ms,
        "first_inference_detections": len(first),
        "warm_inference": summarize(samples),
        "warm_inference_samples_ms": samples,
        "detections_on_image": detections,
        "note": (
            "detect() includes letterbox preprocessing, ONNX Runtime CPU "
            "inference (intra-op threads capped at min(4, cores) by the "
            "provider), decode and NMS. Same image every run."
        ),
    }


# ---------------------------------------------------------------------------
# (c) Search + (d) compare at seeded sizes
# ---------------------------------------------------------------------------

def _seed_database(engine: Any, detection_rows: int) -> tuple[list[str], float]:
    """Seed scenes+detections directly via the SQLAlchemy models.

    10 detections per scene; labels cycle the 80 COCO categories so a
    category query (default ``backpack``) is selective while the search
    still has to scan the whole library, exactly as in production.
    Returns (scene_ids, seed_ms). Deterministic apart from UUIDs.
    """
    from sqlalchemy import insert

    from app.db.models import Detection, Scene
    from app.vision.categories import COCO_CATEGORIES

    scene_count = max(2, detection_rows // DETECTIONS_PER_SCENE)
    base_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    scene_ids = [str(uuid.uuid4()) for _ in range(scene_count)]
    scenes = [
        {
            "id": scene_ids[i],
            "title": f"Benchmark scene {i}",
            "note": "seeded by scripts/benchmark.py",
            "captured_at": base_time + timedelta(hours=i),
            "created_at": base_time + timedelta(hours=i),
            "updated_at": base_time + timedelta(hours=i),
            "normalized_relpath": f"library/{scene_ids[i]}.jpg",
            "thumbnail_relpath": f"thumbnails/{scene_ids[i]}.jpg",
            "annotated_relpath": None,
            "width": 640,
            "height": 480,
            "content_sha256": None,
            "status": "completed",
            "processing_error_code": None,
            "provider_id": "yolox",
            "model_name": "YOLOX-Nano",
            "inference_ms": None,
            "is_demo": False,
        }
        for i in range(scene_count)
    ]
    detections = []
    for scene_index, scene_id in enumerate(scene_ids):
        for det_index in range(DETECTIONS_PER_SCENE):
            class_id = (scene_index * DETECTIONS_PER_SCENE + det_index) % len(
                COCO_CATEGORIES
            )
            label = COCO_CATEGORIES[class_id]
            x1 = (det_index % 5) * 0.18
            y1 = (det_index // 5) * 0.4
            detections.append(
                {
                    "id": str(uuid.uuid4()),
                    "scene_id": scene_id,
                    "class_id": class_id,
                    "class_label": label,
                    "display_label": label,
                    "confidence": 0.4 + (det_index % 6) * 0.1,
                    "x1": x1,
                    "y1": y1,
                    "x2": x1 + 0.15,
                    "y2": y1 + 0.3,
                    "is_hidden": False,
                    "is_user_edited": False,
                    "created_at": base_time + timedelta(hours=scene_index),
                }
            )

    start = time.perf_counter()
    with engine.begin() as connection:
        connection.execute(insert(Scene), scenes)
        connection.execute(insert(Detection), detections)
    return scene_ids, _ms(time.perf_counter() - start)


def bench_search_compare(
    sizes: list[int],
    query: str,
    search_iterations: int,
    compare_iterations: int,
) -> dict[str, Any]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.core.paths import DataPaths
    from app.db.session import init_db, make_session_factory
    from app.services import compare_service, search_service

    per_size: list[dict[str, Any]] = []
    for detection_rows in sizes:
        with tempfile.TemporaryDirectory(prefix="whereabouts-bench-db-") as tmp:
            paths = DataPaths(Path(tmp)).ensure()
            engine = init_db(paths)
            try:
                scene_ids, seed_ms = _seed_database(engine, detection_rows)
                state = SimpleNamespace(session_factory=make_session_factory(engine))

                search_samples, search_result = time_calls(
                    lambda: search_service.search(state, query, limit=50),
                    search_iterations,
                    warmup=2,
                )
                compare_samples, compare_result = time_calls(
                    lambda: compare_service.compare_scenes(
                        state, scene_ids[0], scene_ids[1]
                    ),
                    compare_iterations,
                    warmup=2,
                )
                per_size.append(
                    {
                        "detection_rows": len(scene_ids) * DETECTIONS_PER_SCENE,
                        "scenes": len(scene_ids),
                        "detections_per_scene": DETECTIONS_PER_SCENE,
                        "seed_ms_excluded_from_latency": seed_ms,
                        "search": {
                            "query": query,
                            "resolved_category": search_result["resolved_category"],
                            "supported": search_result["supported"],
                            "total_matches": search_result["total"],
                            **summarize(search_samples),
                        },
                        "compare": {
                            "rows": len(compare_result["rows"]),
                            **summarize(compare_samples),
                        },
                    }
                )
            finally:
                engine.dispose()
        gc.collect()

    return {
        "per_size": per_size,
        "note": (
            "Service-layer timing (no HTTP). Search currently loads all "
            "scenes and their detections in Python; numbers reflect that "
            "implementation as-is."
        ),
    }


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def evaluate_targets(results: dict[str, Any]) -> dict[str, Any]:
    evaluation: dict[str, Any] = {}

    search_10k = next(
        (
            entry
            for entry in results.get("search_compare", {}).get("per_size", [])
            if entry["detection_rows"] >= 10000
        ),
        None,
    )
    if search_10k is not None:
        actual = search_10k["search"]["p95_ms"]
        evaluation["search_p95_at_10000"] = {
            "target_ms": TARGETS["search_p95_ms_at_10000_detections"],
            "actual_ms": actual,
            "met": actual < TARGETS["search_p95_ms_at_10000_detections"],
        }

    model = results.get("model", {})
    if model.get("status") == "ok":
        actual = model["warm_inference"]["p50_ms"]
        evaluation["warm_inference_p50"] = {
            "target_ms": TARGETS["warm_inference_p50_ms"],
            "actual_ms": actual,
            "met": actual < TARGETS["warm_inference_p50_ms"],
        }

    peak = results.get("memory", {}).get("final", {}).get("peak_rss_mb")
    if peak is not None:
        evaluation["peak_rss"] = {
            "target_mb": TARGETS["peak_rss_mb_excl_model_note"],
            "actual_peak_mb": peak,
            "met": peak < TARGETS["peak_rss_mb_excl_model_note"],
            "caveat": (
                "Stage 0 target is idle RAM excluding the model; this peak "
                "is the whole benchmark process including model + seeding, "
                "so it is an upper bound, not the idle figure."
            ),
        }
    return evaluation


def print_table(results: dict[str, Any]) -> None:
    hw = results["hardware"]
    lines: list[str] = []
    lines.append("WHEREABOUTS benchmark")
    lines.append(
        f"  {hw['platform']} | {hw['cpu_model']} | {hw['cpu_count']} CPUs | "
        f"RAM {hw['total_ram_mb']} MiB | Python {hw['python_version']}"
    )
    lines.append(f"  measured at {results['measured_at_utc']}")

    startup = results.get("startup")
    if startup:
        cold = startup["cold_boot"]
        lines.append("")
        lines.append("Backend startup + health (temp data dir, no model weights)")
        lines.append(f"  cold import app.main        {startup['cold_import_ms']:>10.1f} ms")
        lines.append(f"  create_app                  {cold['create_app_ms']:>10.1f} ms")
        lines.append(f"  lifespan (DB+coordinator)   {cold['lifespan_ms']:>10.1f} ms")
        lines.append(f"  first GET /health           {cold['first_health_ms']:>10.1f} ms")
        lines.append(
            f"  cold total (import+boot+health) "
            f"{startup['cold_total_import_plus_boot_plus_first_health_ms']:>6.1f} ms"
        )
        warm = startup["warm_health"]
        lines.append(
            f"  warm GET /health x{warm['n']:<3}        "
            f"p50 {warm['p50_ms']:.1f} ms  p95 {warm['p95_ms']:.1f} ms  "
            f"max {warm['max_ms']:.1f} ms"
        )

    model = results.get("model")
    if model:
        lines.append("")
        image = model["image"]
        lines.append(
            f"Model {model['model_name']} on {image['width']}x{image['height']} "
            f"image ({image['source']})"
        )
        if model["status"] != "ok":
            lines.append(f"  status: {model['status']} ({model['model_path']})")
        else:
            warm = model["warm_inference"]
            lines.append(f"  cold load (incl. ORT import) {model['cold_load_ms']:>9.1f} ms")
            lines.append(f"  first inference              {model['first_inference_ms']:>9.1f} ms")
            lines.append(
                f"  warm inference x{warm['n']:<3}         "
                f"p50 {warm['p50_ms']:.1f} ms  p95 {warm['p95_ms']:.1f} ms  "
                f"min {warm['min_ms']:.1f} ms  max {warm['max_ms']:.1f} ms"
            )
            labels = ", ".join(
                f"{d['label']} {d['confidence']:.2f}"
                for d in model["detections_on_image"]
            )
            lines.append(f"  detections: {labels or 'none'}")

    search_compare = results.get("search_compare")
    if search_compare:
        lines.append("")
        lines.append("Search / compare (service layer, seeded temp SQLite)")
        lines.append(
            f"  {'detections':>10} {'scenes':>7} {'search p50':>11} "
            f"{'search p95':>11} {'compare p50':>12} {'compare p95':>12}  matches"
        )
        for entry in search_compare["per_size"]:
            search, compare = entry["search"], entry["compare"]
            lines.append(
                f"  {entry['detection_rows']:>10} {entry['scenes']:>7} "
                f"{search['p50_ms']:>9.1f}ms {search['p95_ms']:>9.1f}ms "
                f"{compare['p50_ms']:>10.1f}ms {compare['p95_ms']:>10.1f}ms  "
                f"{search['total_matches']}"
            )

    memory = results.get("memory", {})
    if memory:
        lines.append("")
        lines.append("Process memory (RSS, MiB)")
        for stage, sample in memory.items():
            lines.append(
                f"  {stage:<24} current {sample['current_rss_mb']}  "
                f"peak {sample['peak_rss_mb']}"
            )

    targets = results.get("targets", {})
    if targets:
        lines.append("")
        lines.append("Stage 0 targets vs measured")
        for name, entry in targets.items():
            actual = entry.get("actual_ms", entry.get("actual_peak_mb"))
            target = entry.get("target_ms", entry.get("target_mb"))
            lines.append(
                f"  {name:<28} target < {target}  actual {actual}  "
                f"{'MET' if entry['met'] else 'NOT MET'}"
            )

    print("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", default=None,
                        help="photo for inference (default: /tmp/coco_test.jpg "
                             "if present, else a generated synthetic image)")
    parser.add_argument("--data-dir", default=str(REPO_ROOT / "data"),
                        help="data dir containing models/yolox_nano.onnx "
                             "(default: <repo>/data)")
    parser.add_argument("--runs", type=int, default=20,
                        help="warm inference runs (default 20)")
    parser.add_argument("--health-iterations", type=int, default=20)
    parser.add_argument("--search-iterations", type=int, default=20)
    parser.add_argument("--compare-iterations", type=int, default=50)
    parser.add_argument("--sizes", default="100,1000,10000",
                        help="comma-separated detection-row counts")
    parser.add_argument("--query", default="backpack", help="search query")
    parser.add_argument("--confidence", type=float, default=0.35)
    parser.add_argument("--inference-size", type=int, default=416)
    parser.add_argument("--json-out", default=None, help="also write JSON here")
    parser.add_argument("--json-only", action="store_true",
                        help="print only JSON (no table)")
    parser.add_argument("--skip-startup", action="store_true")
    parser.add_argument("--skip-model", action="store_true")
    parser.add_argument("--skip-search", action="store_true")
    args = parser.parse_args(argv)

    sizes = [int(part) for part in args.sizes.split(",") if part.strip()]
    results: dict[str, Any] = {
        "schema_version": 1,
        "measured_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "hardware": hardware_info(),
        "memory": {},
    }
    ok = True

    if not args.skip_startup:
        results["startup"] = bench_startup(args.health_iterations)
        results["memory"]["after_startup"] = rss_sample()

    if not args.skip_model:
        results["model"] = bench_model(
            args.image,
            Path(args.data_dir).expanduser(),
            args.runs,
            args.confidence,
            args.inference_size,
        )
        if results["model"]["status"] != "ok":
            ok = False
        results["memory"]["after_model"] = rss_sample()

    if not args.skip_search:
        results["search_compare"] = bench_search_compare(
            sizes, args.query, args.search_iterations, args.compare_iterations
        )
        results["memory"]["after_search_compare"] = rss_sample()

    results["memory"]["final"] = rss_sample()
    results["targets"] = evaluate_targets(results)

    if not args.json_only:
        print_table(results)
        print("\n--- JSON ---")
    payload = json.dumps(results, indent=2)
    print(payload)
    if args.json_out:
        Path(args.json_out).expanduser().write_text(payload + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
