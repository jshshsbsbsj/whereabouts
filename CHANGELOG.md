# Changelog — WHEREABOUTS

All notable changes to WHEREABOUTS are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
(pre-1.0: minor versions may include breaking changes, noted explicitly).

## Unreleased

### Added

- Repository completeness pass: showcase README (logo, badges, feature
  tour, architecture diagram), [`ETHICS.md`](ETHICS.md),
  [`TERMS.md`](TERMS.md), [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md),
  this changelog, a [docs index](docs/README.md),
  [`docs/FAQ.md`](docs/FAQ.md), and a pull-request template.
- Design refresh in progress (brand: **WHEREABOUTS** — *"Your world,
  remembered."*), including a new logo at `frontend/public/logo.svg`
  and updated `v3-*.png` screenshots.

### Changed

- [`SECURITY.md`](SECURITY.md) and [`docs/PRIVACY.md`](docs/PRIVACY.md)
  brought up to date for V2: CLIP semantic model and Hugging Face
  download, video storage/keyframes, places, embeddings sensitivity,
  storage-location and network-surface tables, deletion/export/backup
  semantics.

## 0.2.0 — 2026-12-26 (V2)

### Added

- **Free-text semantic search (optional):** CLIP ViT-B/32 quantized
  ONNX (MIT, ~155 MB, explicit download only, every file
  SHA-256-pinned, from a pinned Hugging Face revision). Search in your
  own words ("blue notebook", "messy shelf"); results are ranked by
  visual similarity and labelled "visually similar to …" — similarity,
  not detection. Toggle in Settings (`semantic_enabled`). See
  [`docs/SEMANTIC_MODEL.md`](docs/SEMANTIC_MODEL.md).
- **Video memory:** import MP4/WebM/MOV (≤200 MB, ≤10 min); up to 60
  keyframes extracted locally with ffmpeg, per-keyframe detection, and
  search results that point at the timestamp inside the video.
  Requires ffmpeg/ffprobe; photos work without it.
- **Places & change feed:** name places, attach scenes, per-place
  presence and a category-level change feed (appeared / not detected
  since / returned, always with the "not detected ≠ gone" caveat).
  Deleting a place never deletes scenes.
- **Installable PWA:** web app manifest + service worker (offline app
  shell), bottom navigation on mobile widths. Still a local web app —
  not a native phone app; see the README's honest phone section.
- **YOLOX-Small** detector option (~36 MB, SHA-256-pinned) alongside
  Nano and Tiny, selectable in Settings.
- Plain-language V2 guide ([`docs/V2_GUIDE.md`](docs/V2_GUIDE.md)),
  V2 benchmarks (`scripts/benchmark_v2.py`), and V2 screenshots.

### Changed

- Search now blends exact category/tag/date filtering with optional
  semantic similarity ranking.
- Schema extended for places, video scenes, and semantic embeddings
  (stored in the same local SQLite database, covered by
  backup/delete).

### Notes

- A true open-vocabulary detector was evaluated and rejected on
  measured CPU cost and licensing (OWL-ViT 7.5–8.3 s/image;
  YOLO-World AGPL) — see [`docs/SEMANTIC_MODEL.md`](docs/SEMANTIC_MODEL.md).
  To be revisited only if a permissively licensed model measures
  <~3 s/image on target-class CPU.
- YOLOX-Tiny weights are SHA-256-pinned like Nano, Small, and CLIP.

## 0.1.0 — 2026-12-26 (V1)

Initial release: a private, local-first visual memory for everyday
spaces. React 19 + TypeScript + Vite frontend and FastAPI backend,
both bound to `127.0.0.1` only; SQLite (WAL) + managed `data/` files;
no cloud, account, telemetry, paid APIs, or facial recognition.

### Added

- **Capture & import:** browser camera (starts only on click, stops on
  close) and JPEG/PNG/WebP import (≤25 MB / 40 MP), with title, note,
  and tags. EXIF stripped, orientation applied, long edge capped at
  1920 px; originals not retained byte-for-byte.
- **Local detection:** YOLOX-Nano ONNX (Apache-2.0, 3.5 MB,
  SHA-256-pinned, explicit download only) on CPU via ONNX Runtime —
  80 COCO categories. Optional YOLOX-Tiny (~20 MB) in Settings.
  Missing model reports `not_installed`; results are never fabricated.
- **Searchable memory:** category search with everyday aliases
  ("phone" → cell phone), tag, date range, and confidence filters;
  unsupported categories reported honestly as unsupported.
- **Evidence-first results:** every result opens the scene with the
  detection highlighted; keyboard-accessible detection lists.
- **Scene comparison** at category-count level with the
  category ≠ identity caveat in the UI.
- **Corrections & settings:** rename detection labels, hide false
  positives, confidence threshold (default 0.35), inference size.
- **Insights:** scene/detection totals, top and recent categories,
  local storage usage.
- **Data control:** backup export/import with validated restore
  (manifest + per-file SHA-256, traversal/zip-bomb guards, rollback),
  cache cleanup, single-scene delete, delete-all with explicit
  `DELETE` confirmation.
- **Security hardening:** loopback-only binding, CORS limited to the
  local frontend origins, `safe_join` path-traversal guard on every
  file route, content-sniffed uploads with size/pixel ceilings,
  parameterized queries, no absolute paths in API responses.
- **Accessibility:** WCAG AA contrast targets,
  `prefers-reduced-motion` support plus in-app setting, no remote
  fonts or assets.
- One-command start (`python scripts/start.py`), backend (pytest,
  fake provider — no model needed) and frontend (Vitest) test suites,
  CI, and documentation (architecture, API, privacy, model selection,
  performance, troubleshooting).

