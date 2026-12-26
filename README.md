# WHEREABOUTS

**A private, local-first visual memory for your everyday spaces.**

Photograph a desk, a shelf, a room. WHEREABOUTS runs real object detection
**on your own machine**, saves the scene to a searchable local history, and
later helps you answer questions like *"where did I last see a backpack?"* —
with the photo and the highlighted detection as evidence.

No cloud. No account. No telemetry. No paid APIs. No facial recognition.
Your photos and your history never leave your computer.

> **Honest by design:** WHEREABOUTS detects object *categories* (book, cup,
> chair, cell phone …), not individual physical items. Two "book" detections
> in two photos may be different books. It will never claim an item moved,
> that two detections are the same object, or that something is gone just
> because it was not detected. See [Limitations](#honest-limitations).

<!-- Screenshot placeholder: add real screenshots to docs/screenshots/overview.png and
     reference them here, e.g. ![Overview](docs/screenshots/overview.pngoverview.png).
     Do not use mockups or stock imagery presented as the real app. -->
_Screenshots: coming soon — real captures will live in
`docs/screenshots/overview.png`._

## Why

We all lose things in plain sight: the charger that was on the desk
yesterday, the book last seen on the couch. Camera rolls remember photos,
not what's *in* them. Cloud photo search remembers, but at the cost of
uploading your private spaces to someone else's servers.

WHEREABOUTS is the local alternative: intentional capture (you choose what
to photograph — it is not surveillance and never watches in the
background), on-device detection, and a history you fully own, can back
up, and can delete.

## Features

- **Capture & import** — take a photo in the browser (camera starts only
  when you click, and stops when you close it) or import JPEG/PNG/WebP
  images (up to 25 MB / 40 MP). Add a title, note, and tags.
- **Real local detection** — YOLOX-Nano ONNX (Apache-2.0, 3.5 MB) running
  on CPU via ONNX Runtime, recognizing the 80 COCO everyday-object
  categories. Optional YOLOX-Tiny (~20 MB) for higher accuracy.
- **Searchable memory** — search by category (with everyday aliases, e.g.
  "phone" → cell phone), tag, date range, and confidence. Unsupported
  categories (e.g. keys, wallet — not in COCO) are reported honestly as
  unsupported instead of being guessed.
- **Evidence, not just answers** — every result opens the original scene
  with the detection highlighted; detection lists are keyboard-accessible.
- **Scene comparison** — compare two saved scenes at category-count level
  (appeared / not detected in B / increased / decreased / unchanged), with
  the category ≠ identity caveat shown in the UI.
- **Correct the model** — rename a detection's display label or hide a
  false positive; tune the confidence threshold (default 0.35) and
  inference size in Settings.
- **Insights** — scene/detection totals, top and recent categories, and
  local storage usage.
- **Your data, your control** — export/import backups, clean the cache,
  delete single scenes, or wipe all data (with explicit confirmation).
- **Accessible, calm UI** — "Memory Observatory" design system, WCAG AA
  contrast targets, `prefers-reduced-motion` support plus an in-app
  setting, no remote fonts or assets.

## Honest limitations

- **Category ≠ identity.** WHEREABOUTS cannot tell *your* blue mug from
  another mug, and never claims an item moved or is the same item.
- **"Not detected" ≠ gone.** The model misses small, occluded, or unusual
  objects, and occasionally produces false positives.
- **Nano accuracy is modest.** YOLOX-Nano's published COCO mAP is ~25.8
  (upstream figure, not our measurement). It is chosen for speed, size,
  and license freedom on an ordinary CPU laptop; YOLOX-Tiny (~32.8
  published mAP) trades speed for accuracy. See
  [`docs/MODEL_SELECTION.md`](docs/MODEL_SELECTION.md).
- **Fixed vocabulary.** Only the 80 COCO categories can be detected.
  There is no open-vocabulary ("find my red scissors") detection.
- **Photos are moments, not live tracking.** WHEREABOUTS only knows what
  was visible in photos you chose to save, at the time you saved them.
- **Original files are not retained byte-for-byte.** Imports are
  normalized (orientation applied, EXIF stripped, long edge capped at
  1920 px) and that normalized copy is what is stored. Keep your originals
  elsewhere if you need them untouched. See
  [`docs/PRIVACY.md`](docs/PRIVACY.md).

## Quickstart

### Prerequisites

- Python 3.11+ (developed on 3.12)
- Node.js 20+ and npm
- ~500 MB free disk for dependencies, model, and data (grows with your
  library)
- No GPU needed. The reference target is a Windows 11 laptop with an
  Intel i5 (13th gen), integrated graphics, and 8 GB RAM.

### Option A — one command (recommended)

```bash
python scripts/start.py
```

This starts the backend and frontend together. Then open
<http://127.0.0.1:5173>.

### Option B — manual, two terminals

Terminal 1 — backend (FastAPI on `127.0.0.1:8000`):

```powershell
# Windows (PowerShell), from the repo root
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```bash
# macOS / Linux, from the repo root
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Terminal 2 — frontend (React 19 + Vite on `127.0.0.1:5173`, proxying
`/api` to the backend):

```bash
cd frontend
npm install
npm run dev
```

Then open <http://127.0.0.1:5173>.

> Both servers bind to `127.0.0.1` only — WHEREABOUTS is not exposed to
> your network. If PowerShell blocks venv activation, run
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that
> terminal first, or call `.venv\Scripts\python.exe` directly.

### First run: install the model

Model weights are **never committed to git** and are downloaded only when
you explicitly ask. On first launch, use the in-app **Install model**
button, or run:

```bash
python scripts/download_model.py
```

This fetches YOLOX-Nano ONNX (3.5 MB, Apache-2.0) from the official
Megvii-BaseDetection YOLOX release, verifies its pinned SHA-256, and
stores it in `data/models/`. Until the model is installed the app still
opens and your library is browsable; detection simply reports
`not_installed` — it never fabricates results.

## Your data

Everything lives in one local folder, `data/` in the repo root (override
with `WHEREABOUTS_DATA_DIR`):

```
data/
  whereabouts.sqlite3   # scenes, detections, tags, jobs, settings
  library/              # normalized scene images (EXIF stripped)
  thumbnails/           # list thumbnails
  annotated/            # images with detection boxes drawn
  models/               # downloaded ONNX weights
  backups/              # exported backup archives
  cache/                # disposable cache (safe to clean)
```

`data/` is git-ignored. Back it up like any folder you care about, or use
the in-app backup export. Deleting `data/` deletes your entire library.

## Privacy in one paragraph

WHEREABOUTS makes exactly one kind of network request: downloading the
model weights, only when you click install (or run the download script).
Inference, storage, and search are entirely local; there are no accounts,
analytics, crash reporters, or remote fonts/assets. The servers listen on
`127.0.0.1` only. Full details: [`docs/PRIVACY.md`](docs/PRIVACY.md).

## Performance (measured, not promised)

On the 4-CPU build VM, warm YOLOX-Nano inference on a 640×480 photo had a
median of ~188 ms (n=5; cold load + first inference ~1.2 s). Your machine
will differ; the model loads once and is reused by a single inference
worker, so repeat captures avoid the cold cost. No other benchmark claims
are made — see `docs/MODEL_SELECTION.md` for the verification notes.

## Tests

```bash
# Backend (pytest; uses a deterministic fake provider — no model needed)
pip install -r requirements-dev.txt
python -m pytest

# Frontend (Vitest)
cd frontend
npm install
npm test
npm run typecheck
npm run build
```

## Architecture in brief

```
Browser (React 19 + TypeScript + Vite, 127.0.0.1:5173)
   │  /api proxy
FastAPI backend (Python, 127.0.0.1:8000)
   ├─ bounded processing queue → single inference worker
   ├─ vision provider abstraction → YOLOX-Nano/Tiny ONNX (CPU)
   ├─ SQLite (WAL) + managed data/ files, atomic writes
   └─ services: scenes, search, compare, backup, settings, insights
```

Details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) ·
API reference: [`docs/API.md`](docs/API.md) ·
UX flows: [`docs/UX_FLOWS.md`](docs/UX_FLOWS.md)

## Documentation

| Doc | What it covers |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System design, data model, processing |
| [`docs/API.md`](docs/API.md) | HTTP API (`/api/v1`) reference |
| [`docs/PRIVACY.md`](docs/PRIVACY.md) | What is stored, what leaves the device (almost nothing) |
| [`docs/UX_FLOWS.md`](docs/UX_FLOWS.md) | User journeys and copy rules |
| [`docs/DESIGN_SYSTEM.md`](docs/DESIGN_SYSTEM.md) | Memory Observatory design tokens |
| [`docs/ACCESSIBILITY.md`](docs/ACCESSIBILITY.md) | Accessibility commitments and checks |
| [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) | Common problems and fixes |
| [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) | Guided demo walkthrough |
| [`docs/MODEL_SELECTION.md`](docs/MODEL_SELECTION.md) | Why YOLOX, trade-offs, verification |
| [`MODEL_LICENSES.md`](MODEL_LICENSES.md) / [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) | Model & dependency licenses |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to contribute |

Research notes (proposals, **not** shipped features):
[`docs/SEMANTIC_SEARCH_RESEARCH.md`](docs/SEMANTIC_SEARCH_RESEARCH.md),
[`docs/INSTANCE_MATCHING_RESEARCH.md`](docs/INSTANCE_MATCHING_RESEARCH.md).

## Roadmap

Near-term, in rough order — no dates promised:

1. Pin a verified SHA-256 for YOLOX-Tiny (Nano is already pinned).
2. Real screenshots in `docs/screenshots/overview.png` and a short demo recording.
3. Semantic search over scenes (local embeddings) — research first, see
   the research note; only if it stays CPU-friendly and honest.
4. Instance-level matching ("is this the same mug?") — research only;
   high risk of overclaiming, gated on evidence quality.
5. Packaging polish for the Windows target laptop (one-click start,
   fewer manual steps).

Explicitly **not** planned: cloud sync, accounts, facial recognition,
background/continuous capture, telemetry, paid APIs.

## License

WHEREABOUTS source code is MIT-licensed — see [`LICENSE`](LICENSE).
Copyright © 2026 Yassin Ayman Said.

The YOLOX model weights are Apache-2.0 (Megvii-BaseDetection) and are
downloaded separately, never bundled in this repo; see
[`MODEL_LICENSES.md`](MODEL_LICENSES.md) and
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
