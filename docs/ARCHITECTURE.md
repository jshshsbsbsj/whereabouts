# WHEREABOUTS — Architecture

Local-first visual memory: intentional photo capture/import → real local
object detection → scenes + detections persisted locally → searchable
history with evidence highlighting → category-level scene comparison →
safe delete/backup/settings. Not surveillance, no facial recognition, no
cloud, no telemetry, no paid APIs, CPU-only first-class.

Related: [`API.md`](API.md) (HTTP contract),
[`SEMANTIC_MODEL.md`](SEMANTIC_MODEL.md),
[`MODEL_SELECTION.md`](MODEL_SELECTION.md), [`PRIVACY.md`](PRIVACY.md).

## System overview

```
┌──────────────────────────────────────────────────────────────┐
│ Browser / installed PWA — React 19 + TypeScript + Vite       │
│ http://127.0.0.1:5173  (dev server; /api proxied)            │
│ Routes: /  /capture  /memories  /memories/:id  /places       │
│         /places/:id  /compare  /insights  /settings          │
└──────────────────────────┬───────────────────────────────────┘
                           │ HTTP JSON + multipart, /api/v1
┌──────────────────────────▼───────────────────────────────────┐
│ Backend — Python 3.11+ (3.12 dev), FastAPI + Pydantic v2     │
│ Uvicorn bound to 127.0.0.1:8000, CORS: local origins only    │
│                                                              │
│  api/routes.py        thin HTTP layer, structured errors     │
│  services/            scenes · search · compare · places ·   │
│                       video · backup · settings · insights   │
│  processing/          bounded queue (max 8 pending),         │
│                       single inference worker thread         │
│  vision/              provider abstraction                   │
│                         ├─ YoloxProvider (nano/tiny/small)   │
│                         ├─ SemanticEmbedder (CLIP, optional) │
│                         └─ FakeProvider (tests only)         │
│  imaging/             decode/validate/normalize, thumbnails, │
│                       annotation, video probe/keyframes      │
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

Everything runs on one machine. The only outbound network requests in
the whole system are the explicit, user-triggered model-weights
downloads (YOLOX variant and/or CLIP semantic model).

## Frontend

- React 19 + TypeScript + Vite; React Router; TanStack Query for
  server state; Lucide icons; custom CSS design-token system
  ("Memory Atlas" — see [`BRAND.md`](BRAND.md)).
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
- **PWA (V2):** `frontend/public/manifest.webmanifest` + `sw.js` + icons
  make the app installable (standalone display, shortcuts to Capture /
  Memories) with an offline shell and bottom navigation at mobile
  widths; `prefers-reduced-motion` still applies. The PWA is the same
  local web app — the backend still binds `127.0.0.1` only, so a phone
  cannot reach it over Wi-Fi without a host-binding change that removes
  the localhost safety boundary (no auth exists; see README "Using it
  on your phone"). A native shell (Capacitor / React Native) would
  reuse the `/api/v1` contract; none is shipped.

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
  (3.5 MB, Apache-2.0, 416×416 input), YOLOX-Tiny (~20 MB) and
  YOLOX-Small (~36 MB, fixed 640×640 input) opt-in via the
  `model_variant` setting, run on CPU via ONNX Runtime; OpenCV/Pillow for letterbox preprocessing and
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
  shared 4-CPU build VM (640×480 photo, warm p50): Nano ~91–107 ms,
  Tiny ~192–197 ms, Small ~853–915 ms. Target laptop: Windows 11,
  i5-13th gen, iGPU only, 8 GB RAM. See `PERFORMANCE.md`.

### Semantic embeddings (V2, optional)

- `SemanticEmbedder` (`app/vision/semantic.py`): CLIP ViT-B/32
  dynamically-quantized ONNX (MIT, ~155 MB explicit download,
  SHA-256-pinned), 512-d L2-normalized float32 embeddings for images
  and text; pure-Python BPE tokenizer, no new dependencies. Lazy,
  thread-safe load; `health()` never downloads; missing weights →
  `not_installed` and embedding raises — never fake results.
- Stored vectors: whole-scene embedding in `scene_embeddings`, optional
  per-detection crop embedding on `detections.embedding` (float32 LE
  BLOB, 2 KB each, tagged with `model_id` for future invalidation).
  Search embeds the query text once (~12–18 ms p50 measured) and ranks
  by brute-force cosine over stored vectors.
- Honesty boundary: similarity ≠ detection. Semantic hits carry
  `match_kind: "semantic"` and "visually similar to …" wording; cosine
  scores are never shown as confidence %. A true open-vocabulary
  detector was evaluated and rejected on measured CPU cost
  (OWL-ViT ~7.5–8.3 s/image) — see [`SEMANTIC_MODEL.md`](SEMANTIC_MODEL.md).
- Embeddings are derived from private photos: they live in `data/`
  under the same backup/delete rules as images and are never uploaded.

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

### Video pipeline (V2)

`POST /scenes` also accepts MP4/WebM/MOV (≤200 MB, ≤10 min).
`app/imaging/video.py` probes with ffprobe and extracts keyframes with
ffmpeg subprocesses (argument arrays, timeouts, no shell): a
scene-change pass merged with uniform interval sampling, ≤60 frames,
≤1280 px long edge, deduplicated within 250 ms, written to
`data/cache/frames/<scene_id>/<timestamp_ms>.jpg` plus a poster
thumbnail. The coordinator's video job path runs the detector per
keyframe; detections carry `frame_timestamp_ms`, so search and the
detail player can point at a moment in the video
(`GET /scenes/{id}/video`, `GET /scenes/{id}/frame?timestamp_ms=`).
Scene embeddings for video come from keyframes via the same optional
embedder hook. Without ffmpeg/ffprobe, video import fails honestly;
photo flow is unaffected.

## Data model

SQLite (WAL mode, `busy_timeout`, indexes), versioned migrations via
`schema_meta` + migration steps in code. UUID primary keys, UTC
timestamps, normalized 0..1 box coordinates.

| Table | Contents |
|---|---|
| `scenes` | title, note, captured/created timestamps, status (`pending`/`processing`/`completed`/`failed`/`skipped`), image dimensions, provider/model, demo flag; V2: `media_type` (`image`/`video`), `place_id` FK (SET NULL), `duration_ms`, `video_relpath`, `frame_count` |
| `detections` | scene FK (cascade delete), class label, user display label, confidence, x1/y1/x2/y2, hidden / user-edited flags; V2: `frame_timestamp_ms`, `embedding` BLOB, `source` (`detector`/`open_vocab`) |
| `places` (V2) | name, unique `normalized_name`, optional icon/color, timestamps |
| `scene_embeddings` (V2) | scene FK (cascade, PK), whole-scene CLIP embedding BLOB, `model_id`, created_at |
| `tags`, `scene_tags` | user tags, many-to-many with scenes |
| `processing_jobs` | queued/running job state per scene |
| `settings` | confidence threshold, inference size, model variant (`nano`/`tiny`/`small`), V2 `semantic_enabled`, theme, reduced motion, max upload |
| `schema_meta` | schema version for migrations (V2 migration is additive) |

Indexes cover `captured_at`, class/display label, `scene_id`, status,
plus V2 `scenes.place_id`, `scenes.media_type`, and
`detections.frame_timestamp_ms`.

### Places & change feed (V2)

`places_service` provides CRUD plus `place_detail`: latest scene,
per-label presence (last seen, scene count, total detections), a
category-level change feed (`appeared` / `not_detected_since` /
`returned`, each with a caveat string), and suggestions. Deleting a
place never deletes scenes (`place_id` → NULL). All change language is
category-level: a label appearing/disappearing across saved scenes of
one place is not a claim about a specific physical item.

## Storage layout

```
data/                       # WHEREABOUTS_DATA_DIR override; git-ignored
  whereabouts.sqlite3       # incl. places + embeddings (V2)
  library/                  # normalized scene images + stored videos (UUID names)
  thumbnails/               # ≤480 px list thumbnails / video posters
  annotated/                # box-annotated renders
  models/                   # yolox_*.onnx + clip_* (V2, explicit downloads)
  backups/                  # exported backup archives
  cache/                    # disposable; cache/frames/<scene_id>/ = video keyframes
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
- Semantic search: implemented in V2 as CLIP similarity ranking (above);
  background research in
  [`SEMANTIC_SEARCH_RESEARCH.md`](SEMANTIC_SEARCH_RESEARCH.md).
  Instance matching remains research only
  ([`INSTANCE_MATCHING_RESEARCH.md`](INSTANCE_MATCHING_RESEARCH.md)),
  gated on honesty + CPU budget.
- Native phone app: wrap the frontend (Capacitor) or build a React
  Native client against `/api/v1`; needs an auth/sync design first —
  the current localhost-only, no-auth posture must not be exposed
  as-is.
