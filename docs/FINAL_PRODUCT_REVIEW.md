# WHEREABOUTS — Final Product Review (PRD Agent 50, Final Critic)

Date: 2026-12-26 · Reviewer: Batch B-6 · **Method and its limit:** this is a code-inspection
critique. I read the backend (`backend/app`), frontend (`frontend/src`), contracts, and repo
state; I did **not** browse or run the UI, execute tests, or run inference. Visual and
felt-usability scores are therefore inferred from component structure, CSS, and copy in code,
and are marked provisional. Where a score depends on evidence that does not exist yet
(benchmarks, test runs, screenshots), I score the *current state of proof*, not the promise.

## Scores (0–10)

| Dimension | Score | Justification |
|---|---|---|
| Usability | **7.5** (provisional) | The north-star loop is fully wired: capture/import with preview+metadata → 202 + 2 s polling with stage indicator (`CapturePage.tsx`) → memories timeline → search with alias resolution and honest `supported:false` guidance → detail with synced box/list → compare with caveat. Empty/loading/error/unavailable states exist as real components (`EmptyState`, `Skeleton`, `Toast`, `StatusPill`). Deductions: no zoom in the detail viewer (FR-007), no recent-errors diagnostics (FR-016), no choose-data-directory recovery (FR-001), delete has no undo, and first-run still requires a separate model-install step whose friction I cannot feel from code. |
| Visual design | **7** (provisional, lowest-confidence score) | A real design system exists ("Memory Observatory" tokens in `frontend/src/styles/index.css`, per-feature CSS, Lucide icons, system font stack, no remote assets), breakpoints at 900/860/760 px, and `prefers-reduced-motion` honoured in every feature stylesheet. That is well above generic-CRUD. But I have seen zero pixels: contrast ratios, spacing rhythm, overlay label collisions on dense scenes, and 390 px behaviour are all unverified. Score is capped until a screenshot pass exists. |
| Reliability | **7** | Strong failure engineering for a v1: bounded queue (8) with DB-persisted overflow so jobs are never silently dropped, interrupted-job recovery, retry that only replaces detections on success, staged/atomic file writes, cascade deletes, backup restore that validates manifest+SHA-256+paths *before* applying, structured API errors, missing model never blocks startup. Deductions: no test evidence yet (B-1/B-2 in flight — reliability is currently *argued*, not *proven*), nothing committed to git yet, single-process/SQLite ceiling is fine for the target but unproven under a large library. |
| Privacy | **9** | The strongest dimension, and it is structural, not cosmetic: loopback-only binding, loopback-only CORS, EXIF stripped in the normalized copy, explicit-click camera with track cleanup, no telemetry/analytics/remote fonts anywhere in the tree, the only outbound URL in the backend is the user-triggered model download, `data/`+weights+DB gitignored, no facial recognition or identity claims, and copy discipline ("last detected in a saved scene", "not detected ≠ gone") enforced in services and UI. Deductions: backup archives are unencrypted (must be stated loudly in README/UI), original photo bytes are discarded by policy (good for privacy, surprising if undisclosed), and log-redaction is code-reviewed but not log-verified. |
| Performance | **6.5** (architecture 8, evidence 4) | Right shape for an 8 GB iGPU laptop: 3.5 MB nano model loaded once, 416 px inference, single worker thread off the request path, thumbnails+pagination, DB indexes, debounced search, lazy routes. But there is not one measured number in the repo yet — `docs/PERFORMANCE.md` (B-5) does not exist, and the STAGE0 targets (shell <2.5 s, search p95 <300 ms @10k, warm inference <2.5 s) are unmeasured. A performance story without numbers is marketing; score rises the day B-5 lands. |
| Credibility / honesty | **8.5** | Unusually honest for an AI product: real local model (not mocked), fake provider quarantined to tests, unsupported search terms admitted as unsupported, category-vs-identity distinction maintained everywhere, license reasoning documented (`MODEL_LICENSES.md`, Apache-2.0 YOLOX over AGPL Ultralytics), limitations written down in STAGE0/TRACEABILITY. Deductions: nano accuracy (~25.8 mAP) will visibly miss small objects — the UI must keep saying so at the moment of disappointment, not only in docs; and until tests/benchmarks/screenshots exist, external claims would outrun evidence. |

**Overall: ~7.6/10 as it stands; a credible 8.5+ once Batch B evidence lands.** The gap between
those numbers is almost entirely proof, not product.

## What is genuinely good

1. **The honesty architecture.** Most visual-memory demos quietly imply instance identity.
   WHEREABOUTS refuses at every layer — schema (`class_label` vs `display_label`), compare
   states (`not_detected_in_b`, never "removed"), search (`supported:false`), and copy. This is
   the product's defensible core.
2. **Privacy by construction.** Local-only is enforced by binding, CORS, dependency choices, and
   the absence of network code — not by a settings toggle a future feature can forget.
3. **Failure-path engineering.** Queue overflow, interrupted jobs, corrupt backups, oversized
   uploads, missing model, permission denial — each has a designed state. That is senior-level
   completeness for a first release.
4. **Licensing discipline.** Rejecting Ultralytics AGPL for Apache-2.0 YOLOX, never committing
   weights, checksum-verified explicit install: distribution freedom preserved.

## Top 5 improvements (ranked by user impact)

1. **Land the evidence: tests, benchmark, screenshots (B-1/B-2/B-5 + visual pass).** Nothing
   else on this list matters if the first real user hits an untested path. Specifically: backend
   adversarial suite (path traversal, backup restore, delete scoping), one recorded real CPU
   inference run with timing on modest hardware, viewport screenshots at 1280×720/1024×768/
   390×844, and a keyboard-only walkthrough. This converts every "implemented" in
   TRACEABILITY.md into "verified".
2. **Detail-viewer zoom + dense-scene label handling.** FR-007's acceptance explicitly includes
   zoom; it is the one missing core interaction. Add zoom/pan (transform-based, reduced-motion
   safe) and test overlay labels against a cluttered desk scene — label collision is where
   detection UIs usually fall apart visually.
3. **First-run and model-install friction.** The gap between "app opens" and "first detection"
   is where local-AI products lose people. Make the Overview readiness state a guided path
   (install model → try a sample/import → first result), add the choose-data-directory recovery
   for write failures (FR-001), and state the originals-discarded + unencrypted-backup policies
   at the moment they first matter, not only in docs.
4. **Diagnostics completeness (FR-016).** Add a recent non-sensitive errors view (code + time +
   scene id, no note/image content) so "it didn't work" is self-diagnosable, and verify log
   redaction against real log output in B-1.
5. **Commit, CI, clean-clone proof (B-4 + lead).** At audit time the entire tree is untracked
   and `.github/workflows/` is empty. First commit to the private repo, CI running backend +
   frontend tests + typecheck/build, and a scripted clean-clone setup run (ideally simulating
   the Windows laptop path) are release blockers disguised as housekeeping.

## Risks the owner should keep in view

- **Expectation gap on nano accuracy.** Users will photograph a desk, miss the keys (unsupported
  category *and* small object), and judge the product. The unsupported-category guidance in
  search is the right mitigation; consider surfacing the 80 supported categories in Capture too,
  before disappointment.
- **"Where did my original photo go?"** Normalized-only storage is defensible; undisclosed, it
  feels like data loss. README + capture-flow microcopy must own this choice.
- **Backup = plaintext archive of a private library.** Fine for Release 1 if labelled honestly;
  encryption is the obvious Release 2 candidate.
- **Single-machine ceiling.** SQLite + in-process queue is correct for the target laptop; do not
  let a future multi-device idea quietly break the local-only promise that makes this product
  trustworthy.

## Verdict

WHEREABOUTS is a real product, not a demo shell: real model, real persistence, real search and
compare, honest language, and privacy that holds up to code inspection. It is **not yet a
release** — the remaining work is proof (tests, benchmarks, visual QA, CI, first commit), and
the team structure already has owners for each piece. Ship when RELEASE_CHECKLIST.md's evidence
boxes are checked by execution, not by reading code. — Batch B-6, 2026-12-26
