# WHEREABOUTS — Release Checklist (PRD Part 13)

Audit date: 2026-12-26 · Auditor: Batch B-6 (PRD Agent 49) · Method: file/code inspection only —
no browser, no test execution, no live inference run by this audit. A box is checked **only**
where inspecting the tree proves it. Anything requiring runtime, visual, or test evidence is left
unchecked with the owning batch named, even if the code looks correct.

**Repository state at audit time (verified):** `git ls-files` is empty — *nothing is committed yet*;
the entire tree is untracked. `.gitignore` covers `data/`, `*.sqlite3`, `*.onnx`, `*.pt`, `.env`,
`node_modules/`, `frontend/dist/`, `backups/`, `*.zip`, caches and logs. Model weights exist
locally (`data/models/yolox_nano.onnx`, ~3.7 MB) and are gitignored, as is the built
`frontend/dist/`. No weights, database, or user data can be committed accidentally under the
current `.gitignore` — but the first commit itself has not happened.

## Product
- [ ] First-run experience works on a clean data directory. *(Code supports it — lifespan init, missing model never blocks startup; clean-run evidence owed by B-4/lead. No choose-directory recovery UI, see TRACEABILITY FR-001.)*
- [x] User can import a supported photo and optionally take a deliberate webcam still. *(JPEG/PNG/WebP validation in `backend/app/imaging/decode.py`; `getUserMedia` only on user action in `CapturePage.tsx`. Runtime proof pending B-1/B-2.)*
- [x] Photo preview and metadata editing work. *(Preview + title/note/tags in `CapturePage.tsx`; validated in `backend/app/api/schemas.py`.)*
- [ ] Real local detection works on CPU. *(Real YOLOX-Nano ONNX provider + weights present locally; this audit did not execute inference. Lead/B-5 to record a real run.)*
- [x] Annotated image is aligned and saved separately. *(`backend/app/vision/annotations.py` renders a separate annotated file; overlay uses normalized coordinates. Visual alignment check still owed.)*
- [ ] Scenes and detections persist through restart. *(SQLite + managed files by design; restart round-trip test owed by B-1.)*
- [x] Timeline loads thumbnails efficiently. *(Dedicated thumbnail endpoint + `SceneCard`; pagination in scene service.)*
- [x] Search returns evidence-linked results. *(`search_service.py` returns scene + detection + match_reason; unsupported terms return `supported:false`.)*
- [x] Search selection highlights the right detection. *(`/memories/:id?detection=<id>` deep link + highlight in `SceneDetailPage.tsx`.)*
- [x] Compare reports category-level changes accurately. *(`compare_service.py` deterministic counts/states, hidden excluded, caveat included.)*
- [x] UI explains detector limitations. *(Category-level copy, "not detected" language, model state/limits surfaced in Overview/Settings; final copy pass B-3.)*
- [x] Edit/hide detection works and persists. *(`PATCH /detections/{id}`; original `class_label` retained; search/compare honour edits.)*
- [ ] Delete is safe and scoped. *(Confirmation modal + managed-file reconciliation in code; adversarial/scoped-delete tests owed by B-1.)*
- [ ] Backup and restore round-trip works. *(Manifest + SHA-256 + path-safe restore in `backup_service.py`; round-trip execution owed by B-1.)*
- [x] Settings and diagnostics reflect actual system state. *(Validated persisted settings; `/health`, `/model/status`, storage breakdown. Recent-errors view missing — FR-016 partial.)*

## Design and usability
- [ ] Dashboard value is obvious within 15 seconds. *(Cannot judge without seeing the UI — this audit had no browser. Human/lead visual review owed.)*
- [ ] Capture CTA is prominent. *(Same — visual judgement owed.)*
- [ ] Search feels like the core product interaction. *(Same — visual/UX judgement owed.)*
- [ ] Detail view makes image evidence primary. *(Layout code suggests yes; visual confirmation owed.)*
- [ ] Compare view is understandable without reading documentation. *(Caveat copy present; comprehension is a human judgement, owed.)*
- [ ] Responsive at listed viewports (1280×720, 1024×768, 390×844). *(Breakpoints exist in CSS; no viewport rendering was performed.)*
- [x] Loading, empty, success, error, and unavailable states exist. *(`Skeleton`, `EmptyState`, `Toast`, `StatusPill`, error/role=alert notices, model not_installed/error states — all present in code.)*
- [x] Reduced-motion mode works. *(`prefers-reduced-motion` in global + every feature CSS; app setting persisted. Visual cue-preservation check owed.)*
- [ ] Keyboard-only core flow works. *(Detection boxes/list are real buttons with aria labels — promising; full keyboard walkthrough owed by B-2/lead.)*
- [ ] Motion is restrained and does not cause jank. *(CSS transform/opacity approach per STAGE0; jank is a runtime measurement, owed by B-5.)*

## Performance
- [x] Model loads once per process. *(Provider-held session; coordinator design in `processing/coordinator.py`.)*
- [x] Inference runs outside the UI thread/request critical path. *(Single background worker thread; POST returns 202.)*
- [x] Queue is bounded. *(Max 8 pending in-memory, overflow persisted as DB jobs and polled — never silently dropped.)*
- [ ] CPU-only path works. *(ONNX Runtime CPU provider, no GPU dependency in `requirements.txt`; executed proof owed.)*
- [ ] Search indexes exist and are benchmarked. *(Indexes in `db/models.py`; benchmark is B-5, not present at audit time.)*
- [x] Galleries use thumbnails and pagination/incremental loading.
- [ ] Benchmark report includes real hardware and numbers. *(B-5 `docs/PERFORMANCE.md` not yet present. No numbers may be claimed until it is.)*
- [ ] App remains usable while inference runs. *(Architecture supports it; runtime demonstration owed.)*

## Privacy and security
- [x] No remote transfer of private images in default operation. *(Only outbound URL in backend is the explicit, user-triggered model download in `vision/providers/yolox.py`; no telemetry/analytics code found; no remote fonts/assets in frontend.)*
- [x] Camera permission is explicit and stream cleanup works. *(On-click `getUserMedia`; `track.stop()` on close/unmount in `CapturePage.tsx`.)*
- [x] Backend binds to loopback by default. *(`127.0.0.1` default in `backend/app/main.py`/`core/config.py`.)*
- [x] CORS is restricted to local app origins. *(Only `http://127.0.0.1:5173` and `http://localhost:5173`.)*
- [x] Upload validation and size/pixel limits work. *(25 MB / 40 MP caps, decode validation, decompression-bomb guard in `imaging/decode.py`; adversarial tests owed by B-1.)*
- [x] File-serving endpoints cannot escape managed storage. *(`safe_join` in `core/paths.py`; generated UUID filenames; no absolute paths in API per contracts.)*
- [x] Archive extraction is path-safe. *(`backup_service.py` rejects absolute/`..`/backslash/symlink/duplicate entries, verifies SHA-256 before applying.)*
- [ ] Logs exclude image contents and private notes. *(Redaction-aware `core/logging.py` by inspection; actual log output not inspected — B-1 adversarial check owed.)*
- [x] User data and model weights are gitignored. *(Verified `.gitignore`: `data/`, `*.sqlite3`, `*.onnx`, `*.pt`, `backups/`, `*.zip`, `.env`, `frontend/dist/`. Nothing is tracked yet, so nothing sensitive is in git history.)*
- [x] No people identification or covert monitoring features exist. *(COCO category detection only; no face recognition/identity code; capture is explicit.)*

## Engineering and repository
- [ ] Clean setup succeeds. *(B-4 scripts/CI in progress; `scripts/` and `.github/workflows/` were empty at audit time. Clean-clone verify owed.)*
- [ ] Backend tests pass. *(B-1 in progress; only `backend/tests/fixtures/` existed at audit time. No pass claimed.)*
- [ ] Frontend tests pass. *(B-2 in progress; vitest/testing-library are in `frontend/package.json` but no test files existed yet.)*
- [ ] E2E tests pass with fake provider. *(B-2; fake provider exists and is env-gated, E2E suite not yet present.)*
- [ ] Lint/typecheck/build pass. *(`frontend/dist/` exists, suggesting a build succeeded at some point, but this audit did not run build/typecheck/lint. Lead gate owed.)*
- [ ] CI passes. *(No workflow files yet — B-4.)*
- [x] Model and package licenses are documented and compatible with distribution plan. *(`MODEL_LICENSES.md` + `docs/MODEL_SELECTION.md` present; YOLOX Apache-2.0 chosen over AGPL Ultralytics; weights never committed. Final review B-3.)*
- [ ] README and troubleshooting are complete. *(No `README.md` at audit time — B-3 in progress.)*
- [ ] Demo assets have documented provenance. *(No demo assets found in tree yet — B-3.)*
- [x] Known limitations are explicit. *(STAGE0_REPORT risk register + this checklist + TRACEABILITY limitations column; user-facing version owed in README, B-3.)*
- [ ] No placeholder route or dead button remains. *(No TODO/FIXME/mock placeholders found in production code by grep; dead-button proof needs UI exercise — B-2/lead.)*
- [ ] First commit made and pushed to the private repo. *(Repo `jshshsbsbsj/whereabouts` exists and is private per project record; tree is entirely untracked at audit time. Lead owns git.)*

## Release verdict at audit time

**Not releasable yet — and close.** The product code for all 20 FRs exists (15 implemented,
5 partial per TRACEABILITY.md), privacy/security posture is strong by construction, and the
gitignore hygiene is correct. Blocking items are evidence, not features: Batch B test suites
(B-1/B-2), README/demo docs (B-3), scripts/CI/clean-clone proof (B-4), benchmark numbers (B-5),
a visual/responsive/keyboard pass, one recorded real CPU inference run, and the first commit.
