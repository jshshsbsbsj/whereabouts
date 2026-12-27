#!/usr/bin/env python3
"""WHEREABOUTS V2 benchmark: semantic embeddings, YOLOX variants, video.

Measures, on the machine it runs on, with real code paths only:

a) Semantic (CLIP ViT-B/32 quantized ONNX, MIT): cold load, warm
   ``embed_image`` / ``embed_text`` via ``app.vision.semantic``.
   Skipped gracefully (status ``not_installed``) when the weights are
   absent — this script never downloads anything.
b) YOLOX nano / tiny / small: cold load + warm ``detect()`` per variant
   whose weights are present in ``data/models/``. Variants the provider
   does not know yet (e.g. ``small`` before its provider support lands)
   are timed through a direct ONNX Runtime session using the provider's
   own letterbox/decode helpers, and the method is labelled as such.
c) Video: generates a deterministic 10 s test clip with ffmpeg lavfi
   (``testsrc2``, 640x480), then times ``probe_video`` and
   ``extract_keyframes`` from ``app.imaging.video``. Clip generation
   time is reported separately and excluded from extraction time.
   Skipped gracefully when ffmpeg/ffprobe are unavailable.

Output is a human-readable table followed by a JSON document with the
same numbers (``--json-only`` suppresses the table, ``--json-out PATH``
also writes the JSON to a file). Every value is measured in this
process; nothing is estimated or fabricated. Skipped sections say why.

Usage (from the repo root, venv active)::

    .venv/bin/python scripts/benchmark_v2.py
    .venv/bin/python scripts/benchmark_v2.py --image photo.jpg --runs 20
    .venv/bin/python scripts/benchmark_v2.py --json-out /tmp/bench_v2.json

Exit code is 0 when every section either ran or was skipped for a
stated reason (missing weights / missing ffmpeg); 1 on a real error.
Percentiles use linear interpolation between closest ranks.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import platform
import shutil
import statistics
import subprocess
from types import SimpleNamespace
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))

# variant -> weights filename (official YOLOX 0.1.1rc0 release assets)
YOLOX_FILES = {
    "nano": "yolox_nano.onnx",
    "tiny": "yolox_tiny.onnx",
    "small": "yolox_s.onnx",
}
SEMANTIC_QUERY = "a blue notebook on a desk"


def stats(samples_ms: list[float]) -> dict:
    ordered = sorted(samples_ms)

    def pct(p: float) -> float:
        if len(ordered) == 1:
            return ordered[0]
        rank = (len(ordered) - 1) * (p / 100.0)
        lo = int(rank)
        hi = min(lo + 1, len(ordered) - 1)
        return ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo)

    return {
        "n": len(samples_ms),
        "p50_ms": round(pct(50), 1),
        "p95_ms": round(pct(95), 1),
        "min_ms": round(ordered[0], 1),
        "max_ms": round(ordered[-1], 1),
        "mean_ms": round(statistics.fmean(samples_ms), 1),
    }


def rss_mib() -> float | None:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    except (OSError, ValueError, IndexError):
        pass
    return None


def peak_rss_mib() -> float | None:
    try:
        import resource

        # ru_maxrss is KiB on Linux.
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except (ImportError, OSError, ValueError):
        return None


def load_test_image(image_arg: str | None):
    """Return (PIL image, source description). Never silently substitute."""
    from PIL import Image, ImageDraw

    candidates = [image_arg] if image_arg else ["/tmp/coco_test.jpg"]
    for cand in candidates:
        if cand and Path(cand).is_file():
            img = Image.open(cand).convert("RGB")
            img.load()
            return img, f"{cand} ({img.width}x{img.height})"
    if image_arg:
        raise FileNotFoundError(f"--image not found: {image_arg}")
    img = Image.new("RGB", (640, 480), (114, 114, 114))
    draw = ImageDraw.Draw(img)
    for i in range(12):
        x, y = (i * 53) % 560, (i * 37) % 400
        draw.rectangle([x, y, x + 70, y + 50],
                       fill=((i * 41) % 256, (i * 97) % 256, (i * 61) % 256))
    return img, "generated synthetic 640x480 (no --image, no /tmp/coco_test.jpg)"


def bench_semantic(data_dir: Path, image, runs: int) -> dict:
    from app.vision.semantic import SemanticEmbedder

    embedder = SemanticEmbedder(data_dir)
    health = embedder.health()
    result: dict = {"status": health["state"], "health": health}
    if health["state"] != "ready":
        result["note"] = "weights absent; skipped (this script never downloads)"
        return result

    t0 = time.perf_counter()
    first = embedder.embed_image(image)  # cold load + first embed
    result["cold_load_plus_first_embed_ms"] = round(
        (time.perf_counter() - t0) * 1000, 1)
    result["embedding_dim"] = int(first.shape[0])

    img_samples, txt_samples = [], []
    for _ in range(runs):
        t0 = time.perf_counter()
        embedder.embed_image(image)
        img_samples.append((time.perf_counter() - t0) * 1000)
    for _ in range(runs):
        t0 = time.perf_counter()
        embedder.embed_text(SEMANTIC_QUERY)
        txt_samples.append((time.perf_counter() - t0) * 1000)
    result["embed_image_warm"] = stats(img_samples)
    result["embed_text_warm"] = stats(txt_samples)
    result["embed_text_query"] = SEMANTIC_QUERY
    # Sanity: image vs its own description ordering is checked in tests;
    # here we only record the raw cosine, labelled as not-a-probability.
    vec_img = embedder.embed_image(image)
    vec_txt = embedder.embed_text(SEMANTIC_QUERY)
    result["cosine_image_vs_query"] = round(float(vec_img @ vec_txt), 4)
    result["rss_mib_after"] = rss_mib()
    del embedder
    gc.collect()
    return result


def _bench_yolox_direct(weights: Path, image, runs: int,
                        size: int = 416) -> dict:
    """Time a variant the provider doesn't know yet, via its own helpers."""
    import numpy as np
    import onnxruntime as ort

    from app.vision.providers.yolox import decode_outputs, letterbox_bgr

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = min(4, os.cpu_count() or 1)
    opts.inter_op_num_threads = 1
    t0 = time.perf_counter()
    session = ort.InferenceSession(
        str(weights), sess_options=opts, providers=["CPUExecutionProvider"])
    cold_ms = (time.perf_counter() - t0) * 1000
    input_name = session.get_inputs()[0].name

    def detect_once() -> int:
        rgb = np.asarray(image.convert("RGB"))
        h, w = rgb.shape[:2]
        bgr = np.ascontiguousarray(rgb[:, :, ::-1])
        canvas, ratio = letterbox_bgr(bgr, size)
        tensor = np.ascontiguousarray(
            canvas.transpose(2, 0, 1)[None].astype(np.float32))
        outputs = session.run(None, {input_name: tensor})
        return len(decode_outputs(outputs[0], size, ratio, w, h, 0.35))

    t0 = time.perf_counter()
    count = detect_once()
    first_ms = (time.perf_counter() - t0) * 1000
    samples = []
    for _ in range(runs):
        t0 = time.perf_counter()
        count = detect_once()
        samples.append((time.perf_counter() - t0) * 1000)
    del session
    gc.collect()
    return {
        "method": "direct ONNX session + provider letterbox/decode helpers "
                  "(variant not yet in provider VARIANTS)",
        "inference_size": size,
        "cold_load_ms": round(cold_ms, 1),
        "first_inference_ms": round(first_ms, 1),
        "warm_detect": stats(samples),
        "detections_on_test_image": count,
    }


def bench_yolox(data_dir: Path, image, runs: int) -> dict:
    from app.vision.providers.yolox import VARIANTS, YoloxProvider

    models_dir = data_dir / "models"
    results: dict = {}
    for variant, filename in YOLOX_FILES.items():
        weights = models_dir / filename
        if not weights.is_file():
            results[variant] = {
                "status": "not_installed",
                "note": f"{filename} absent; skipped (never downloads)",
            }
            continue
        entry: dict = {
            "status": "measured",
            "weights_file": filename,
            "weights_bytes": weights.stat().st_size,
        }
        try:
            if variant in VARIANTS:
                # NB: pass a paths object, not a Path — the provider's
                # _resolve_models_dir reads .root, which Path also has.
                provider = YoloxProvider(
                    SimpleNamespace(models=models_dir), variant=variant)
                t0 = time.perf_counter()
                provider.load()
                entry["cold_load_ms"] = round(
                    (time.perf_counter() - t0) * 1000, 1)
                # Some official exports have a fixed input size (tiny/small
                # are 640); fall back once, record the size actually used.
                size = 416
                t0 = time.perf_counter()
                try:
                    dets = provider.detect(
                        image, confidence=0.35, inference_size=size)
                except Exception:
                    size = 640
                    t0 = time.perf_counter()
                    dets = provider.detect(
                        image, confidence=0.35, inference_size=size)
                entry["inference_size"] = size
                entry["first_inference_ms"] = round(
                    (time.perf_counter() - t0) * 1000, 1)
                samples = []
                for _ in range(runs):
                    t0 = time.perf_counter()
                    dets = provider.detect(
                        image, confidence=0.35, inference_size=size)
                    samples.append((time.perf_counter() - t0) * 1000)
                entry["method"] = (
                    f"YoloxProvider.detect ({size}px, conf 0.35)")
                entry["warm_detect"] = stats(samples)
                entry["detections_on_test_image"] = len(dets)
                entry["detection_labels"] = [
                    f"{d.label} {d.confidence:.2f}" for d in dets]
                del provider
                gc.collect()
            else:
                try:
                    entry.update(
                        _bench_yolox_direct(weights, image, runs, 416))
                except Exception:
                    entry.update(
                        _bench_yolox_direct(weights, image, runs, 640))
        except Exception as exc:  # one variant must not kill the section
            entry["status"] = "error"
            entry["note"] = f"{type(exc).__name__}: {exc}"
        entry["rss_mib_after"] = rss_mib()
        results[variant] = entry
    return results


def bench_video(runs: int) -> dict:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        return {"status": "skipped",
                "note": "ffmpeg/ffprobe not on PATH; video section skipped"}

    from app.imaging.video import extract_keyframes, probe_video

    with tempfile.TemporaryDirectory(prefix="whereabouts-bench-v2-") as tmp:
        clip = Path(tmp) / "test_10s.mp4"
        # Deterministic generated clip: 10 s, 640x480, 10 fps test pattern.
        gen_argv = [
            ffmpeg, "-y", "-v", "error",
            "-f", "lavfi", "-i", "testsrc2=size=640x480:rate=10:duration=10",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip),
        ]
        t0 = time.perf_counter()
        proc = subprocess.run(gen_argv, capture_output=True, text=True,
                              timeout=300)
        gen_ms = (time.perf_counter() - t0) * 1000
        if proc.returncode != 0:
            # libx264 may be absent in minimal ffmpeg builds; retry mpeg4.
            gen_argv[gen_argv.index("libx264")] = "mpeg4"
            t0 = time.perf_counter()
            proc = subprocess.run(gen_argv, capture_output=True, text=True,
                                  timeout=300)
            gen_ms = (time.perf_counter() - t0) * 1000
            if proc.returncode != 0:
                return {"status": "error",
                        "note": f"ffmpeg clip generation failed: "
                                f"{proc.stderr.strip()[:300]}"}
        codec = gen_argv[gen_argv.index("-c:v") + 1]

        probe_samples = []
        info = None
        for _ in range(max(3, runs // 2)):
            t0 = time.perf_counter()
            info = probe_video(clip)
            probe_samples.append((time.perf_counter() - t0) * 1000)

        extract_samples = []
        frames: list = []
        for i in range(max(3, runs // 2)):
            out_dir = Path(tmp) / f"frames_{i}"
            t0 = time.perf_counter()
            frames = extract_keyframes(clip, out_dir)
            extract_samples.append((time.perf_counter() - t0) * 1000)

        return {
            "status": "measured",
            "clip": "generated lavfi testsrc2 640x480 10fps 10s",
            "codec": codec,
            "clip_bytes": clip.stat().st_size,
            "generation_ms_excluded": round(gen_ms, 1),
            "probe": {
                "duration_ms": info["duration_ms"] if info else None,
                "width": info.get("width") if info else None,
                "height": info.get("height") if info else None,
                "timing": stats(probe_samples),
            },
            "extract_keyframes": {
                "frames_extracted": len(frames),
                "frame_timestamps_ms": [ts for ts, _ in frames],
                "timing": stats(extract_samples),
            },
            "rss_mib_after": rss_mib(),
        }


def print_table(report: dict) -> None:
    print("WHEREABOUTS V2 benchmark (measured in this process)")
    print(f"  when: {report['measured_at_utc']}  image: {report['test_image']}")
    env = report["environment"]
    print(f"  cpu_count={env['cpu_count']} python={env['python']} "
          f"platform={env['platform']}")
    sem = report["semantic"]
    print("\nSemantic (CLIP ViT-B/32 quantized, MIT):", sem["status"])
    if sem["status"] == "ready":
        print(f"  cold load + first embed : {sem['cold_load_plus_first_embed_ms']} ms")
        for key in ("embed_image_warm", "embed_text_warm"):
            s = sem[key]
            print(f"  {key:24s}: p50 {s['p50_ms']} ms  p95 {s['p95_ms']} ms  "
                  f"min {s['min_ms']}  max {s['max_ms']}  (n={s['n']})")
    elif "note" in sem:
        print(f"  {sem['note']}")
    print("\nYOLOX variants (conf 0.35, size per variant):")
    if report["yolox"].get("status") in ("error", "skipped"):
        print(f"  {report['yolox']['status']}: {report['yolox'].get('note', '')}")
        report = {**report, "yolox": {}}
    for variant, entry in report["yolox"].items():
        if entry["status"] != "measured":
            print(f"  {variant:6s}: {entry['status']} — {entry.get('note', '')}")
            continue
        s = entry["warm_detect"]
        print(f"  {variant:6s}: cold {entry['cold_load_ms']} ms  "
              f"first {entry['first_inference_ms']} ms  "
              f"warm p50 {s['p50_ms']} ms  p95 {s['p95_ms']} ms  "
              f"min {s['min_ms']}  max {s['max_ms']}  (n={s['n']}, "
              f"{entry['detections_on_test_image']} detections)")
    vid = report["video"]
    print("\nVideo (generated 10s clip):", vid["status"])
    if vid["status"] == "measured":
        p, e = vid["probe"]["timing"], vid["extract_keyframes"]["timing"]
        print(f"  probe            : p50 {p['p50_ms']} ms (n={p['n']})")
        print(f"  extract_keyframes: p50 {e['p50_ms']} ms  p95 {e['p95_ms']} ms "
              f"(n={e['n']}, {vid['extract_keyframes']['frames_extracted']} frames)")
    elif "note" in vid:
        print(f"  {vid['note']}")
    print(f"\nPeak RSS: {report['peak_rss_mib']} MiB")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", default=None,
                        help="test photo (default /tmp/coco_test.jpg if "
                             "present, else generated synthetic)")
    parser.add_argument("--data-dir", default=str(REPO_ROOT / "data"),
                        help="data dir holding models/ (default <repo>/data)")
    parser.add_argument("--runs", type=int, default=10,
                        help="warm iterations per measurement (default 10)")
    parser.add_argument("--skip-semantic", action="store_true")
    parser.add_argument("--skip-yolox", action="store_true")
    parser.add_argument("--skip-video", action="store_true")
    parser.add_argument("--json-only", action="store_true")
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args(argv)
    runs = max(1, args.runs)
    data_dir = Path(args.data_dir)

    image, image_source = load_test_image(args.image)
    report: dict = {
        "measured_at_utc": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "test_image": image_source,
        "runs": runs,
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
        },
    }
    errors = 0
    for name, skip, fn in (
        ("semantic", args.skip_semantic,
         lambda: bench_semantic(data_dir, image, runs)),
        ("yolox", args.skip_yolox,
         lambda: bench_yolox(data_dir, image, runs)),
        ("video", args.skip_video, lambda: bench_video(runs)),
    ):
        if skip:
            report[name] = {"status": "skipped", "note": "skipped by flag"}
            continue
        try:
            report[name] = fn()
            if isinstance(report[name], dict) and \
                    report[name].get("status") == "error":
                errors += 1
        except Exception as exc:  # report, don't fabricate
            errors += 1
            report[name] = {"status": "error",
                            "note": f"{type(exc).__name__}: {exc}"}
    report["peak_rss_mib"] = peak_rss_mib()

    if not args.json_only:
        print_table(report)
        print("\nJSON:")
    text = json.dumps(report, indent=2)
    print(text)
    if args.json_out:
        Path(args.json_out).write_text(text + "\n", encoding="utf-8")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
