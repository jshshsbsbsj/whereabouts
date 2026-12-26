# WHEREABOUTS — Stage 0 Architecture & Swarm Activation Report
Date: 2026-12-26 · Lead: Hannah (CTO/orchestrator) · Owner: Yassin Ayman Said

## 1. Product understanding
Local-first visual memory: user intentionally captures/imports photos of everyday spaces → real local object detection → scenes+detections persisted locally (SQLite + managed files) → searchable history with evidence highlighting → category-level scene comparison → safe delete/backup/settings. Not surveillance, no facial recognition, no cloud, no telemetry, no paid APIs, CPU-only first-class. Honest AI: category observations ≠ physical-object identity; "not detected" ≠ gone; never claim movement/same item.

## 2. Final architecture
- Frontend: React 18 + TypeScript + Vite, React Router, TanStack Query, Lucide icons, custom CSS design-token system ("Memory Observatory": porcelain/ice-blue/cyan/ink, signal-lime ready accent), CSS transitions (transform/opacity), prefers-reduced-motion + app setting. No remote fonts/assets.
- Backend: Python 3.12 (3.11+ supported), FastAPI + Pydantic v2, Uvicorn bound to 127.0.0.1, SQLAlchemy 2 + SQLite (WAL, busy_timeout, indexes), versioned migrations (schema_meta + migration steps in code).
- Vision: provider abstraction; real provider = YOLOX-Nano ONNX via ONNX Runtime (CPU), OpenCV/Pillow preprocessing+annotation; deterministic fake provider ONLY for tests (env-gated, never default).
- Processing: bounded in-process queue (max 8 pending), single inference worker thread, model loaded once, job rows persisted, cancellation for not-yet-started jobs.
- Storage: managed `data/` (library/, thumbnails/, annotated/, cache/, backups/, models/, whereabouts.sqlite3), generated UUID names, atomic writes, path-traversal guards, EXIF stripped in normalized copy (original bytes NOT retained — documented policy; normalized archival image max 1920px).

## 3. 50-role allocation → actual agents/batches
Runtime reality: lead agent (depth1) can spawn depth-2 specialist subagents in parallel batches; children cannot spawn further; shared filesystem, no worktrees → strict file ownership + serialized integration by lead. RAM tight (~1.5GiB available at start) → batches of ≤6 concurrent specialists, memory-aware commands.
- Batch A (foundation+core): A1 Backend core/DB/storage (Agents 06,08,09,35), A2 Vision provider+model (12,13,14,15,16,45), A3 Imaging+ingestion (10,11), A4 Services search/compare/backup/settings (19,23,33,34), A5 Frontend shell+design+overview/capture (04,05,25,26,28), A6 Frontend memories/detail/compare/insights/settings (20,21,22,24,27,29,30).
- Batch B (quality+release): B1 Backend tests+adversarial (36,48,32), B2 Frontend tests+E2E setup (37,38), B3 Docs/README/privacy/licenses/demo (02,03,31,43,44,46,47), B4 Scripts/CI/DX/deps (40,41,42), B5 Performance/benchmark (39), B6 Final review/traceability (01,49,50).
- Lead retains: 01 orchestration/integration, 07 API contract, final verification, git.
All 50 roles covered across batches; no idle agents.

## 4. Actual parallel capacity
Subagents: yes (depth 2 max). Parallel batches ≤6 (RAM). Shell, git, network (PyPI/npm/GitHub) verified. Env: Python 3.12.3, Node v24.22.1, npm 10.9.4, git 2.43, 4 CPUs, 7.8GiB RAM, 142G disk. Target laptop: Windows 11, i5-13th, iGPU, 8GB.

## 5. Dependency & licensing findings
- Ultralytics YOLO (code+weights AGPL-3.0/Enterprise) — REJECTED for default provider: license obligations unsuitable for Yassin's distribution freedom.
- YOLOX (Megvii-BaseDetection): Apache-2.0 code and released ONNX weights; YOLOX-Nano ONNX 3.5MB verified downloadable 2026-12-26, sha256 c789161e…a0b7d. COCO 80 classes. Optional YOLOX-Tiny (~20MB, higher mAP) supported by same adapter.
- ONNX Runtime (MIT), FastAPI (MIT), SQLAlchemy (MIT), Pillow (HPND), OpenCV (Apache-2.0), NumPy (BSD), React/Vite/Router/Query (MIT), Lucide (ISC). Weights never committed; downloaded on explicit setup step with checksum verification.

## 6. Model selection reasoning
YOLOX-Nano: 3.5MB, 416×416 input, ~25.8 COCO mAP (published), CPU-fast, Apache-2.0. Trade-off: modest accuracy on small/occluded objects — communicated honestly in UI/docs; confidence threshold configurable (default 0.35); Tiny variant available for better accuracy. Provider abstraction allows future swap.

## 7. DB & storage design
Tables: scenes, detections, tags, scene_tags, processing_jobs, settings, schema_meta. UUID PKs, UTC timestamps, normalized 0..1 boxes, indexes on captured_at, class_label/display_label, scene_id, status. Cascade delete detections/tags/jobs with scene. Staged file writes → DB transaction → atomic move; startup consistency check reports missing/orphan.

## 8. Frontend design strategy
Memory Observatory: porcelain surfaces, ice-blue/cyan accents, ink text, signal-lime ready state; editorial type scale, system font stack; left rail nav (Overview/Capture/Memories/Compare/Insights/Settings), collapses on narrow; detection overlay mapped to rendered image content box; staggered box reveal after real results; skeleton/empty/error states; keyboard-accessible detection list; WCAG AA contrast targets.

## 9. CPU performance strategy + targets
Model loaded once; 416px inference; thumbnails for lists; pagination; bounded queue, 1 worker; ORT threads capped (min(4,cores)); debounced search; lazy routes. Targets (measure, don't promise): shell <2.5s, search p95 <300ms @10k detections, warm inference median <2.5s (expect ≪), idle RAM <700MB excl. model.

## 10. Risk register
CPU latency variance; nano accuracy limits; category≠identity confusion (copy discipline); model download failure (explicit setup + clear unavailable state, app still usable); SQLite/file inconsistency (staging+checker); Windows path/venv differences (cross-platform scripts, pathlib); RAM pressure during build (batch limits); license drift (pinned, documented).

## 11. File ownership / integration plan
See docs/CONTRACTS.md (API + module contracts, frozen for Batch A) and docs/IMPLEMENTATION_TRACKER.md. Lead integrates, runs gates after each batch.

## 12. Roadmap
Stage1 foundation → Stage2 capture→detect vertical slice → Stage3 memories/search/detail → Stage4 compare/settings/backup/delete → Stage5 polish/responsive/a11y → Stage6 QA/perf/security → Stage7 docs/CI/release prep + clean-clone verify. Executed continuously in this session.

## 13. Acceptance criteria
PRD Part 6 FR-001..020 + Part 13 checklist; traceability in docs/TRACEABILITY.md with test evidence; no fabricated metrics/detections; GitHub push only after Yassin confirms repo name + visibility.
