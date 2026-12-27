# WHEREABOUTS — Performance (measured)

Script: [`scripts/benchmark.py`](../scripts/benchmark.py) — rerun it to
reproduce or replace every number below; nothing here is estimated.

**Headline:** warm YOLOX-Nano inference and memory are comfortably
inside the project's targets. **Search is not**: at 10,000 detection
rows it measures ~1.36 s p50 / 2.19–3.18 s p95 against a <300 ms p95
target, because the current implementation scans every scene and
detection in Python instead of using the existing DB indexes. That is
the one real performance problem found; details and the recommended
fix are in [Known bottleneck](#known-bottleneck-search) below.

## How to run

```bash
# from the repo root, venv active (Windows: .venv\Scripts\python)
.venv/bin/python scripts/benchmark.py                 # table + JSON
.venv/bin/python scripts/benchmark.py --image photo.jpg --json-out bench.json
.venv/bin/python scripts/benchmark.py --json-only     # machine-readable only
```

Options: `--image`, `--data-dir` (model location, default `<repo>/data`),
`--runs` (warm inference, default 20), `--sizes` (default
`100,1000,10000`), `--query` (default `backpack`), `--confidence`,
`--inference-size`, iteration counts, `--skip-startup/--skip-model/--skip-search`.
Exit code is 0 only if every section ran; a missing model file marks
the model section `not_installed`, still runs the rest, and exits 1.
Percentiles use linear interpolation between closest ranks (NumPy's
default method).

## Measurement environment (read this before quoting numbers)

Two full runs, back to back, on a shared build VM — **not** on the
target laptop:

| | Build VM (measured) | Target laptop (unmeasured) |
|---|---|---|
| CPU | Intel Xeon Platinum 8321HC @ 1.40 GHz, 4 vCPUs visible | Intel i5 13th-gen (integrated graphics only) |
| RAM | 7,998.8 MiB total; only ~0.5 GiB *available* during the runs (shared VM) | 8 GB |
| OS | Linux 7.0.0-58-generic x86_64, glibc 2.39 | Windows 11 |
| Python | CPython 3.12.3 | — |
| Packages | fastapi 0.168.5, SQLAlchemy 2.1.10, onnxruntime 1.32.0, numpy 2.5.5, Pillow 13.0.0, opencv-python-headless 5.1.0.95 | same pins |

Runs: **Run 1** 2026-12-26T13:30:51Z, **Run 2** 2026-12-26T13:31:52Z
The VM was shared with other workloads
(load average ~1.7, memory nearly full), so absolute numbers —
especially cold startup — are pessimistic and noisy. Where the two
runs agree (search, compare, inference p50, memory), the figure is
trustworthy; where they diverge (startup), both are shown. Expect
the target laptop's i5 (higher clocks, no noisy neighbours, but Windows process
and filesystem behaviour) to differ in either direction; re-run the
script there before treating any number as a product claim.

## Method

- **(a) Startup/health:** fresh process; time importing `app.main`
  (module level also builds the default app), `create_app()` with a
  temporary data dir, lifespan entry via FastAPI `TestClient`
  (creates dirs, inits/migrates SQLite, starts the coordinator), and
  the first `GET /api/v1/health`; then 20 warm health requests. A
  second boot with imports already warm is reported separately. The
  temp data dir has **no model weights** — the provider is lazy, so
  startup must not depend on them (health reported
  `model.state: "not_installed"`, `database/storage: "ok"`, HTTP 200).
  TestClient is in-process ASGI, not a real Uvicorn socket.
- **(b) Model:** real `data/models/yolox_nano.onnx`
  (3,659,407 bytes) via `YoloxProvider`. Cold load includes the
  `onnxruntime` import (it happens inside session creation). First
  inference is timed separately (includes the lazy OpenCV import in
  letterboxing); then 20 warm `detect()` calls on the same image:
  `/tmp/coco_test.jpg`, 640×480, 173,131 bytes, confidence 0.35,
  inference size 416. `detect()` includes letterbox preprocessing,
  ORT CPU inference, decode and NMS. Detections on that image, both
  runs: `cat 0.75, cat 0.72, bed 0.56, couch 0.39`. With no `--image`
  and no `/tmp/coco_test.jpg`, the script generates a deterministic
  synthetic 640×480 image and says so in the output.
- **(c) Search:** per size, a fresh temporary SQLite DB seeded
  directly through the SQLAlchemy models — 10 detections per scene
  (100 rows = 10 scenes, 1,000 = 100, 10,000 = 1,000), labels cycling
  the 80 COCO categories, so `backpack` is a selective category query
  (1 / 13 / 125 matching scenes) while the scan still covers the whole
  library. `search_service.search(state, "backpack", limit=50)`,
  2 warmups + 20 timed iterations, service layer (no HTTP). Seeding
  (4.3–4.9 ms / 22.1 ms / 212–260 ms) is excluded from latency.
- **(d) Compare:** `compare_service.compare_scenes` on the first two
  seeded scenes (10 detections each, 20 result rows), 2 warmups +
  50 timed iterations, at each seeded size.
- **(e) Memory:** current RSS (`/proc/self/status` VmRSS; `psapi`
  fallback on Windows) and peak RSS (`resource.getrusage`
  `ru_maxrss`) sampled after each stage, in MiB.

## Results

### (a) Backend startup + health

| Metric | Run 1 | Run 2 |
|---|---:|---:|
| Cold import of `app.main` | 900.4 ms | 2,491.8 ms |
| Process start → backend imported | 1,012.7 ms | 2,743.2 ms |
| `create_app()` | 1.3 ms | 1.0 ms |
| Lifespan (dirs + DB init + coordinator) | 87.7 ms | 124.1 ms |
| First `GET /api/v1/health` | 182.9 ms | 524.8 ms |
| **Cold total (import + boot + first health)** | **1,172.3 ms** | **3,141.7 ms** |
| Second boot, imports warm: lifespan / first health | 23.9 / 6.6 ms | 22.1 / 8.0 ms |
| Warm health ×20: p50 / p95 / max | 3.3 / 7.0 / 66.7 ms | 3.6 / 4.9 / 6.6 ms |

Import dominates and is the noisiest figure (shared VM, other agents
compiling/importing concurrently). The first health request is slower
than warm ones because it constructs the provider, which imports the
YOLOX module (NumPy/Pillow); it does not load model weights.

### (b) Model cold load + inference (YOLOX-Nano, 640×480 photo, 416 px)

| Metric | Run 1 | Run 2 |
|---|---:|---:|
| Cold load (incl. ONNX Runtime import + session) | 167.0 ms | 250.8 ms |
| First inference | 192.1 ms | 391.9 ms |
| Warm inference ×20 p50 | **102.3 ms** | **90.8 ms** |
| Warm inference p95 | 202.9 ms | 99.4 ms |
| Warm inference min / max / mean | 21.6 / 208.8 / 113.7 ms | 24.3 / 100.1 / 79.2 ms |

Warm samples are bimodal on this VM (Run 2: four runs at 24–26 ms,
the rest 86–100 ms), consistent with shared-vCPU scheduling rather
than model behaviour. Even the pessimistic p95 is ~12× inside target.

### (c) Search and (d) compare latency

Search `backpack`, limit 50, 20 iterations; compare 50 iterations.

| Detection rows | Scenes | Search p50 (R1 / R2) | Search p95 (R1 / R2) | Search min (R1 / R2) | Compare p50 (R1 / R2) | Compare p95 (R1 / R2) |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 10 | 12.8 / 12.6 ms | 67.6 / 17.6 ms | 11.4 / 11.8 ms | 2.9 / 3.1 ms | 3.4 / 3.9 ms |
| 1,000 | 100 | 168.9 / 127.4 ms | 305.6 / 173.3 ms | 121.3 / 118.6 ms | 3.1 / 3.2 ms | 3.4 / 4.1 ms |
| 10,000 | 1,000 | **1,380.7 / 1,362.4 ms** | **3,176.1 / 2,186.2 ms** | 1,274.7 / 1,287.2 ms | 3.1 / 3.2 ms | 3.4 / 4.2 ms |

Search cost is linear in library size (~0.13 ms per detection row in
this range) and the *minimum* at 10,000 rows already exceeds the
target by >4×, so this is implementation cost, not VM noise.
Compare is flat (~3 ms) regardless of library size, as expected: it
loads only the two scenes being compared.

### (e) Process memory (RSS, MiB)

| Stage | Run 1 current / peak | Run 2 current / peak |
|---|---:|---:|
| After startup + health | 86.9 / 86.7 | 86.7 / 86.1 |
| After model load + 21 inferences | 146.7 / 168.9 | 146.5 / 168.9 |
| After search/compare seeding + runs | 153.2 / 168.9 | 166.4 / 168.9 |
| Final | 153.2 / **168.9 peak** | 166.4 / **168.9 peak** |

Loading the model and running inference adds ~60 MiB current RSS
(~82 MiB to peak). The after-startup figure (~87 MiB) includes the
benchmark harness, TestClient and httpx, so it is an upper bound on
backend idle memory, not a clean idle measurement.

## Targets vs actual

| Target | Measured (this VM) | Verdict |
|---|---|---|
| Search p95 < 300 ms @ 10k detections | p95 2,186–3,176 ms; p50 ~1,370 ms | ❌ **Not met** (~7–11× over) |
| Warm inference median < 2.5 s | p50 90.8–102.3 ms | ✅ Met (~25× margin) |
| Idle RAM < 700 MB excl. model | ~87 MiB after startup (incl. harness); 168.9 MiB peak incl. model + seeding | ✅ Met (upper-bound figures) |
| Shell < 2.5 s | Not measured — frontend/browser metric, outside this script | ⚠️ Unverified |

## Optimizations already in place (verified in code)

- **Model loaded once, lazily**, behind a lock
  (`app/vision/providers/yolox.py`); startup and health never load
  weights, and a missing model degrades to an honest
  `not_installed` state instead of blocking boot.
- **ONNX Runtime threads capped**: intra-op `min(4, cores)`,
  inter-op 1, CPU provider only — no thread oversubscription beyond
  4, no GPU assumption.
- **416×416 inference** (configurable 320/416/512/640), letterboxed;
  normalized archival images capped at 1920 px long edge, thumbnails
  at 480 px, so lists never decode full images.
- **Bounded processing**: single inference worker thread, queue
  capped at 8 pending jobs (`MAX_QUEUE_DEPTH`), so imports cannot
  pile up unbounded work or memory.
- **SQLite tuned for one local user**: WAL, `busy_timeout=5000`,
  `synchronous=NORMAL`, foreign keys on; indexes exist on
  `detections.class_label`, `detections.display_label`,
  `detections.scene_id`, `scenes.captured_at`, `scenes.status`.
  (Search does not use them yet — see below.)
- **Pagination caps**: search/scene lists clamp `limit` to ≤100.

Not verified as in place (do not claim): frontend route lazy-loading
and search debouncing were in the Stage 0 strategy but were not found
in `frontend/src` at measurement time; the <2.5 s shell target needs
a browser measurement.

## Known bottleneck: search

`search_service.search` currently loads **all** scenes
(`session.query(Scene).all()`), then per scene serializes a summary
(lazy-loading its detections and tags — an N+1 pattern: ~2 extra
queries per scene), and per detection calls `resolve_category` /
`normalize_term` (regex-based) on both labels. Cost therefore grows
linearly with the whole library even for a selective category query,
and the existing `class_label`/`display_label` indexes are unused.

Recommended fix (owner: search service; not changed by this batch —
re-run the benchmark to verify, do not assume the gain):

1. Push category matching into SQL: filter `detections` by indexed
   `class_label`/`display_label` for the resolved category (plus
   alias/display-label variants), join to scenes, apply
   tag/date/confidence filters in the query, and only serialize
   summaries for scenes that actually match (eager-load with
   `selectinload` to kill the N+1).
2. Keep the metadata (title/note/tag) match path, but as a separate
   indexed/`LIKE` query merged with category results, preserving the
   current `match_reason` and honest `supported: false` semantics.
3. Memoize `resolve_category`/`normalize_term` (`functools.lru_cache`)
   for the remaining Python-side label handling.

Until then, honest expectation-setting: search feels instant up to a
few hundred detections (~13 ms p50 at 100 rows), noticeable at 1,000
(~130–170 ms p50), and slow at 10,000 (~1.4 s p50) on this VM.

## Caveats

- Shared, memory-starved build VM with parallel agents; cold-start
  and p95 figures are pessimistic. Search p50/min and compare/memory
  were stable across runs and can be trusted as implementation cost.
- Seeded distribution is synthetic (exactly 10 detections/scene,
  uniform COCO labels, no tags, no hidden/user-edited detections).
  Real libraries vary; the linear-scan conclusion does not depend on
  the distribution, but absolute search times will.
- Same image for every inference run (page cache warm, identical
  post-processing load). Larger originals cost the same after
  letterboxing to 416 px, apart from decode/normalize at import.
- Search/compare are service-layer timings; HTTP + JSON serialization
  of up to 50 results adds a few ms (warm health p50 ~3.5 ms is a
  rough floor for request overhead via TestClient).
- Nothing here measures the frontend, Uvicorn socket serving, image
  upload/normalization/annotation, backup/restore, or the tiny model
  variant. Add sections to the script before quoting those.

## Search fix verification (2026-12-26)
Search was optimized with a SQL candidate prefilter (label indexes + metadata/tag LIKE union, `selectinload` for detections/tags) preserving honest-search semantics. Re-ran `scripts/benchmark.py --sizes 10000` on the same VM: **search p50 66.1 ms, p95 121.0 ms @10,000 detections (target <300 ms — MET)**, compare p50 3.8/p95 5.3 ms, warm inference p50 94.6 ms, peak RSS 168.7 MiB. Earlier runs above remain as the before-fix record.

## V2 measurements (2026-12-26)

Script: [`scripts/benchmark_v2.py`](../scripts/benchmark_v2.py) — rerun
it to reproduce or replace every number below; nothing here is
estimated. It never downloads weights: missing CLIP/YOLOX files or
missing ffmpeg are reported as skipped sections.

```bash
.venv/bin/python scripts/benchmark_v2.py                 # table + JSON
.venv/bin/python scripts/benchmark_v2.py --runs 20 --json-out bench_v2.json
```

### Environment and method

Same shared build VM as above (Intel Xeon Platinum 8321HC @ 1.40 GHz,
4 vCPUs, ~8 GB RAM, Linux 7.0.0-58-generic, CPython 3.12.3,
onnxruntime 1.32.0, ffmpeg 9.1) — **not** the target Windows laptop.
Two runs back to back, 2026-12-26T14:18:53Z and 14:19:19Z, while
other workloads were running on the shared VM (load average ~1.5, ~0.9 GB RAM
available), so treat absolute numbers as contended upper bounds,
especially p95/max. Test image: `/tmp/coco_test.jpg`, 640×480 (the
same cat/dog photo as the v1 runs). Warm iterations n=10 per model
measurement; video n=5. Percentiles: linear interpolation.

- **Semantic:** real CLIP weights in `data/models/` via
  `SemanticEmbedder`; cold = load both ONNX sessions + tokenizer +
  first `embed_image`; warm `embed_image` on the test photo and warm
  `embed_text("a blue notebook on a desk")`.
- **YOLOX variants:** real weights via `YoloxProvider.detect`,
  confidence 0.35; nano/tiny at 416 px, small at its fixed 640 px
  input. Cold = session load only (ORT already imported by the
  semantic section, so cold-load here is *not* comparable to the v1
  cold-load figure which included the ORT import).
- **Video:** generated clip (ffmpeg lavfi `testsrc2`, 640×480, 10 fps,
  10 s, libx264, 620,440 bytes; generation ~1.4–1.7 s, excluded),
  then `probe_video` and `extract_keyframes` from
  `app.imaging.video`. Note honestly: the scene-change ffmpeg pass
  logged `video_extract_pass_failed … returncode=234` on every
  extraction of this synthetic clip; the interval pass succeeded and
  produced the 10 frames below. Flagged for the video owner — real
  camera footage may behave differently, and extraction time here is
  therefore the fallback path's time.

### Results (Run 1 / Run 2)

| Measurement | Cold / first | Warm p50 | Warm p95 | Warm min–max |
|---|---:|---:|---:|---:|
| CLIP `embed_image` (n=10) | 1,393 / 1,186 ms (load + first) | **191 / 193 ms** | 288 / 261 ms | 121–292 / 121–291 ms |
| CLIP `embed_text` (n=10) | — | **18 / 12 ms** | 85 / 76 ms | 6–89 / 8–76 ms |
| YOLOX-Nano detect 416 px (n=10) | 96 / 113 ms cold, 102 / 146 ms first | **91 / 107 ms** | 133 / 198 ms | 28–162 / 21–211 ms |
| YOLOX-Tiny detect 416 px (n=10) | 222 / 306 ms cold, 362 / 216 ms first | **192 / 197 ms** | 410 / 309 ms | 121–479 / 189–314 ms |
| YOLOX-Small detect 640 px (n=10) | 264 / 152 ms cold, 528 / 710 ms first | **853 / 915 ms** | 1,204 / 1,219 ms | 524–1,304 / 527–1,235 ms |
| Video `probe_video` (n=5) | — | 77 / 84 ms | 95 / — ms | 70–98 / — ms |
| Video `extract_keyframes`, 10 s clip → 10 frames (n=5) | — | **567 / 585 ms** | 603 / 797 ms | 494–611 / — ms |

Peak process RSS across the whole V2 benchmark: **324 / 328 MiB**
(CLIP resident dominates; RSS after the semantic section alone was
~307 MiB). Detections on the test photo at conf 0.35: nano 4
(cat 0.75/0.72, bed 0.56, couch 0.39), tiny 5 (adds remote 0.54;
cats 0.89/0.81), small 5 (cats 0.93/0.92, remote 0.64 ×2, bed 0.58) —
one photo, illustrative of the speed/accuracy ordering only, not an
accuracy benchmark. CLIP cosine of the test photo vs "a blue notebook
on a desk" was 0.1851 (a similarity score, not a probability).

### Reading these numbers

- Ingest cost per photo grows by roughly one CLIP image embedding
  (~0.2 s) when semantic search is installed, plus ~0.2 s per
  detection crop if crops are embedded. A free-text search query adds
  one text embedding (tens of ms) plus a brute-force cosine scan over
  stored vectors (not measured here — depends on library size).
- Small is ~8–9× slower than Nano warm on this VM and still ~1 s p50;
  on the target i5 laptop all variants should be re-measured before
  quoting. Video keyframe extraction for a 10 s clip is sub-second,
  but per-keyframe detection dominates real video ingest (up to 60
  frames × per-frame detect time) — budget accordingly; that combined
  path was not measured here.
- Contention caveat stands: parallel agents, shared vCPUs, nearly-full
  RAM. p50s agreed well across the two runs; p95/max did not and
  should not be quoted as product claims.
