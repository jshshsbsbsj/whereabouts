# WHEREABOUTS — Architecture

Local-first visual memory: intentional photo capture/import → real local
object detection → scenes + detections persisted locally → searchable
history with evidence highlighting → category-level scene comparison →
safe delete/backup/settings. Not surveillance, no facial recognition, no
cloud, no telemetry, no paid APIs, CPU-only first-class.

Related: [`API.md`](API.md) (HTTP contract), [`CONTRACTS.md`](CONTRACTS.md)
(frozen implementation contracts), [`MODEL_SELECTION.md`](MODEL_SELECTION.md),
[`PRIVACY.md`](PRIVACY.md).

## System overview

```
┌──────────────────────────────────────────────────────────────┐
│ Browser — React 19 + TypeScript + Vite                       │
│ http://127.0.0.1:5173  (dev server; /api proxied)            │
│ Routes: /  /capture  /memories  /memories/:id                │
│         /compare  /insights  /settings                       │
└──────────────────────────┬───────────────────────────────────┘
                           │ HTTP JSON + multipart, /api/v1
┌──────────────────────────▼───────────────────────────────────┐
│ Backend — Python 3.11+ (3.12 dev), FastAPI + Pydantic v2     │
│ Uvicorn bound to 127.0.0.1:8000, CORS: local origins only    │
│                                                              │
│  api/routes.py        thin HTTP layer, structured errors     │
│  services/            scenes · search · compare · backup ·   │
│                       settings · insights                    │
│  processing/          bounded queue (max 8 pending),         │
│                       single inference worker thread         │
│  vision/              provider abstraction                   │
│                         ├─ YoloxProvider (real, ONNX/CPU)    │
│                         └─ FakeProvider (tests only)         │
│  imaging/             decode/validate/normalize, thumbnails, │
│                       annotation rendering                   │
│  db/                  SQLAlchemy 2 models + migrations       │
│  core/                config, paths, errors, logging         │
└──────────────────────────┬───────────────────────────────────┘
                           │
┌──────────────────────────▼───────────────────────────────────┐
│ Local storage — data/ (git-ignored, user-owned)              │
│  whereabouts.sqlite3 (WAL) · library/ · thumbnails/ ·        │
│  annotated/ · models/ · backups/ · cache/                    │
└──────────────────────────────────────────────────────────────┘
```

Everything runs on one machine. The only outbound network request in the
whole system is the explicit, user-triggered model-weights download.

## Frontend

- React 19 + TypeScript + Vite; React Router; TanStack Query for
  server state; Lucide icons; custom CSS design-token system
  ("Memory Observatory" — see [`DESIGN_SYSTEM.md`](DESIGN_SYSTEM.md)).
- No remote fonts or assets; system font stack.
- Vite dev server on `127.0.0.1:5173` proxies `/api` to
  `http://127.0.0.1:8000`, so the browser only talks to localhost.
- Typed API client (`src/lib/api.ts`, types in `src/lib/types.ts`)
  mirroring the API contract.
- Scene status is polled every 2 s while `pending`/`processing`.
- Camera access starts only on explicit click; tracks are stopped on
  close/unmount. No background capture, ever.
- Detection overlays are mapped to the rendered image content box (not
  the container), so boxes stay aligned under letterboxing/responsive
  scaling. Boxes reveal with a staggered transition **after** real
  results arrive; `prefers-reduced-motion` and the in-app setting
  disable motion.
- Copy discipline is part of the architecture: "last detected in a saved
  scene", visible category-level caveat in Compare, no identity or
  movement claims (see [`UX_FLOWS.md`](UX_FLOWS.md)).

## Backend

- FastAPI + Pydantic v2 on Uvicorn, bound to `127.0.0.1:8000`. CORS
  allows only `http://127.0.0.1:5173` and `http://localhost:5173`.
- Thin routes; business logic in `app/services/`; persistence via
  SQLAlchemy 2 + SQLite.
- Structured errors everywhere: `{"error": {"code": "...", "message":
  "..."}}`. No absolute filesystem paths in API responses.
- Configuration from environment (`WHEREABOUTS_DATA_DIR`,
  `WHEREABOUTS_PROVIDER`, host/port) with safe local defaults; no secrets
  or API keys are needed for core operation.

## Vision

- `DetectionProvider` protocol (`app/vision/base.py`): `provider_id`,
  `name`, `health()`, `load()`, `detect(image, confidence,
  inference_size)`, `supported_categories()`. Results are normalized
  0..1 boxes with label + confidence; `postprocess` clamps coordinates
  and drops degenerate boxes.
- **Real provider:** `YoloxProvider` — YOLOX-Nano ONNX by default
  (3.5 MB, Apache-2.0, 416×416 input), YOLOX-Tiny (~20 MB) opt-in, run
  on CPU via ONNX Runtime; OpenCV/Pillow for letterbox preprocessing and
  annotation. Pre/post-processing follows the reference YOLOX demo
  (grey-114 letterbox, BGR, raw 0–255 float32, stride 8/16/32 decode,
  objectness × class scoring, class-aware NMS at IoU 0.45).
- **Fake provider:** deterministic, for tests only, env-gated
  (`WHEREABOUTS_PROVIDER=fake`), never the default and never a silent
  fallback. Missing weights surface as model state `not_installed`.
- 80 COCO categories (`app/vision/categories.py`) plus an alias map for
  search ("phone" → `cell phone`). Categories outside COCO are reported
  as unsupported rather than aliased into a guess.
- Model loads once and is reused by the single worker. Measured on the
  4-CPU build VM: warm inference median ~188 ms (n=5, 640×480 photo);
  cold load + first inference ~1.2 s. Target laptop: Windows 11,
  i5-13th gen, iGPU only, 8 GB RAM. See `MODEL_SELECTION.md`.

## Processing pipeline

1. `POST /scenes` validates the upload (decode check, ≤25 MB, ≤40 MP,
   JPEG/PNG/WebP), normalizes it (EXIF orientation applied, EXIF
   stripped, long edge capped at 1920 px), stores it under a generated
   UUID name, creates a `pending` scene + job row, enqueues, returns
   `202`.
2. A bounded in-process queue (max 8 pending) feeds **one** inference
   worker thread — predictable CPU/RAM use on the target laptop. Job
   rows are persisted, so state survives inspection; not-yet-started
   jobs can be cancelled. A full queue rejects new work explicitly
   rather than growing unboundedly.
3. The worker runs detection, writes detections + an annotated image,
   and marks the scene `completed` (with `inference_ms`) or `failed`
   (with a structured error code). Retry re-enqueues and replaces
   detections **only on success**, so a failed retry never destroys
   previous results.
4. File writes are staged, then committed with the DB transaction and an
   atomic move. A startup consistency check reports missing/orphan
   files instead of silently corrupting state.

## Data model

SQLite (WAL mode, `busy_timeout`, indexes), versioned migrations via
`schema_meta` + migration steps in code. UUID primary keys, UTC
timestamps, normalized 0..1 box coordinates.

| Table | Contents |
|---|---|
| `scenes` | title, note, captured/created timestamps, status (`pending`/`processing`/`completed`/`failed`/`skipped`), image dimensions, provider/model, demo flag |
| `detections` | scene FK (cascade delete), class label, user display label, confidence, x1/y1/x2/y2, hidden / user-edited flags |
| `tags`, `scene_tags` | user tags, many-to-many with scenes |
| `processing_jobs` | queued/running job state per scene |
| `settings` | confidence threshold, inference size, model variant, theme, reduced motion, max upload |
| `schema_meta` | schema version for migrations |

Indexes cover `captured_at`, class/display label, `scene_id`, and
status — the search and list access paths.

## Storage layout

```
data/                       # WHEREABOUTS_DATA_DIR override; git-ignored
  whereabouts.sqlite3
  library/                  # normalized scene images (UUID names)
  thumbnails/               # ≤480 px list thumbnails
  annotated/                # box-annotated renders
  models/                   # yolox_nano.onnx / yolox_tiny.onnx
  backups/                  # exported backup archives
  cache/                    # disposable; cleanup never touches library/
```

Path-traversal guards (`safe_join`) protect every file access; backup
restore validates manifest, checksums, and paths, stages, then applies.
Original upload bytes are **not** retained — the normalized copy is the
archival image (documented in `PRIVACY.md`).

## Performance strategy

Model loaded once; 416 px inference; thumbnails for lists; pagination on
list/search; bounded queue with one worker; ONNX Runtime threads capped
at `min(4, cores)`; debounced search; lazy routes. Design targets
(measure, don't promise): app shell < 2.5 s, search p95 < 300 ms at
10k detections, warm inference median < 2.5 s (observed ~188 ms on the
build VM), idle RAM < 700 MB excluding the model.

## Security posture

Localhost-only binding, local-only CORS, upload validation
(size/pixels/decode), generated filenames, traversal guards, EXIF
stripping, checksum-verified model download, no secrets required, no
telemetry. The threat model is a single-user local app; it is **not**
hardened for network exposure — do not port-forward it or bind it to
`0.0.0.0` with real data. See [`PRIVACY.md`](PRIVACY.md).

## Extension points

- New detector: implement `DetectionProvider`; API/storage/UI unchanged.
- Semantic search / instance matching: research notes only
  ([`SEMANTIC_SEARCH_RESEARCH.md`](SEMANTIC_SEARCH_RESEARCH.md),
  [`INSTANCE_MATCHING_RESEARCH.md`](INSTANCE_MATCHING_RESEARCH.md)) —
  not implemented, and gated on honesty + CPU budget.
