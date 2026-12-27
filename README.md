<div align="center">

<img src="docs/assets/hero.svg" alt="WHEREABOUTS — Your world, remembered. A private, local-first visual memory for your everyday spaces." width="100%" />

# WHEREABOUTS

### Your world, remembered.

**A private, local-first visual memory for your everyday spaces.**

Photograph a desk, a shelf, a room. WHEREABOUTS runs real object detection
**on your own machine**, saves the scene to a searchable local history, and
later helps you answer *"where did I last see a backpack?"* — with the photo
and the highlighted detection as evidence.

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![React 19](https://img.shields.io/badge/React-19-61dafb.svg)](https://react.dev/)
[![TypeScript 7](https://img.shields.io/badge/TypeScript-7-3178c6.svg)](https://www.typescriptlang.org/)
[![Local-first](https://img.shields.io/badge/local--first-no%20cloud-brightgreen.svg)](docs/PRIVACY.md)
[![Privacy](https://img.shields.io/badge/privacy-no%20telemetry%20%C2%B7%20no%20account-brightgreen.svg)](docs/PRIVACY.md)
[![No facial recognition](https://img.shields.io/badge/facial%20recognition-never-red.svg)](ETHICS.md)

**No cloud. No account. No telemetry. No paid APIs. No facial recognition.**
Your photos, videos, and history never leave your computer.

[Quickstart](#quickstart) · [Feature tour](#feature-tour) ·
[How it works](#how-it-works) · [Privacy](docs/PRIVACY.md) ·
[Security](SECURITY.md) · [Ethics](ETHICS.md) · [Terms](TERMS.md) ·
[FAQ](docs/FAQ.md) · [Docs](docs/README.md) ·
[Changelog](CHANGELOG.md) · [Code of Conduct](CODE_OF_CONDUCT.md)

</div>

> **Honest by design:** WHEREABOUTS detects object *categories* (book, cup,
> chair, cell phone …), not individual physical items. Two "book" detections
> in two photos may be different books. It will never claim an item moved,
> that two detections are the same object, or that something is gone just
> because it was not detected. See [Honest limitations](#honest-limitations)
> and [ETHICS.md](ETHICS.md).

![WHEREABOUTS overview — your local visual memory at a glance](docs/screenshots/v2-overview.png)

*Real screenshot from a local run. Memory Atlas design (v3) —
captures being refreshed.*

## Why

We all lose things in plain sight: the charger that was on the desk
yesterday, the book last seen on the couch. Camera rolls remember photos,
not what's *in* them. Cloud photo search remembers, but at the cost of
uploading your private spaces to someone else's servers.

WHEREABOUTS is the local alternative: intentional capture (you choose what
to photograph — it is not surveillance and never watches in the
background), on-device detection, and a history you fully own, can back
up, and can delete.

## Feature tour

### 🔍 Search in your own words *(V2, optional)*

Install the semantic model (CLIP ViT-B/32 quantized ONNX, MIT license,
~155 MB, explicit download only) and search with free text like
"blue notebook" or "messy shelf" — including things outside the 80
detector categories. Honest limit: this ranks scenes by *visual
similarity* to your words. It does not detect, box, or confirm that an
item is present, and results are labelled "visually similar to …", never
as a found item. See [`docs/SEMANTIC_MODEL.md`](docs/SEMANTIC_MODEL.md).

![Free-text search with visually-similar results](docs/screenshots/v2-search.png)

### 🎬 Video memory *(V2)*

Import MP4/WebM/MOV clips (≤200 MB, ≤10 min). WHEREABOUTS extracts up to
60 keyframes locally with ffmpeg, runs detection per keyframe, and search
results can point at the moment (timestamp) inside the video.
Requires ffmpeg/ffprobe on the machine; photos work without it.

![Video memory detail with timestamped detections](docs/screenshots/v2-video-detail.png)

### 📍 Places & change feed *(V2)*

Name places ("Desk", "Kitchen shelf"), attach scenes to them, and see
per-place presence plus a category-level change feed
(appeared / not detected since / returned — always with the
"not detected ≠ gone" caveat).

![Places list](docs/screenshots/v2-places.png)

![A single place with its change feed](docs/screenshots/v2-place-detail.png)

### 📸 Capture & import

Take a photo in the browser (camera starts only when you click, and stops
when you close it) or import JPEG/PNG/WebP images (up to 25 MB / 40 MP).
Add a title, note, and tags. EXIF — including GPS — is stripped on import.

### 🧠 Real local detection

YOLOX-Nano ONNX (Apache-2.0, 3.5 MB) running on CPU via ONNX Runtime,
recognizing the 80 COCO everyday-object categories. Optional YOLOX-Tiny
(~20 MB) or YOLOX-Small (~36 MB) for higher accuracy at lower speed
(choose in Settings; each variant downloads only when you install it).

### 🗂️ Searchable memory, with evidence

Search by category (with everyday aliases, e.g. "phone" → cell phone),
tag, date range, and confidence. Unsupported categories (e.g. keys,
wallet — not in COCO) are reported honestly as unsupported instead of
being guessed. Every result opens the original scene with the detection
highlighted; detection lists are keyboard-accessible.

### 🔀 Scene comparison

Compare two saved scenes at category-count level (appeared / not detected
in B / increased / decreased / unchanged), with the category ≠ identity
caveat shown in the UI.

### ✏️ Correct the model

Rename a detection's display label or hide a false positive; tune the
confidence threshold (default 0.35) and inference size in Settings.

### 📊 Insights

Scene/detection totals, top and recent categories, and local storage
usage — computed locally, shown only to you.

### 📱 Installable PWA *(V2)*

Install WHEREABOUTS as an app from the browser (manifest + service
worker, offline shell, bottom navigation on mobile widths). It is still
the same local web app — **not** a native iOS/Android app. See
[Using it on your phone](#using-it-on-your-phone-honest-version).

![WHEREABOUTS shell on desktop](docs/screenshots/v2-shell-desktop.png)

![WHEREABOUTS shell at mobile width](docs/screenshots/v2-shell-mobile.png)

### 🔐 Your data, your control

Export/import backups, clean the cache, delete single scenes, or wipe all
data (with explicit confirmation). Accessible, calm UI: WCAG AA contrast
targets, `prefers-reduced-motion` support plus an in-app setting, no
remote fonts or assets.

## How it works

```mermaid
flowchart LR
    subgraph Device["Your computer — nothing leaves it"]
        UI["Browser / installed PWA<br/>React 19 + TypeScript + Vite<br/>127.0.0.1:5173"]
        API["FastAPI backend<br/>127.0.0.1:8000 · /api/v1"]
        Q["Bounded processing queue<br/>single inference worker"]
        YOLOX["YOLOX Nano/Tiny/Small ONNX<br/>80 COCO categories · CPU"]
        CLIP["CLIP ViT-B/32 quantized ONNX<br/>optional · similarity only"]
        FF["ffmpeg<br/>video keyframes (≤60)"]
        DB[("SQLite (WAL)<br/>scenes · detections · places<br/>embeddings · settings")]
        FS[("data/ files<br/>library · thumbnails<br/>annotated · models · backups")]
        UI -->|"/api proxy"| API
        API --> Q
        Q --> YOLOX
        Q --> CLIP
        Q --> FF
        API --> DB
        API --> FS
    end
    DL["Model downloads — explicit click only,<br/>SHA-256 pinned*"] -.->|"YOLOX: GitHub release<br/>CLIP: Hugging Face"| FS
```

\* Nano, Tiny, Small, and every CLIP file are SHA-256-pinned
(see [SECURITY.md](SECURITY.md)).

- **Search** combines exact category/tag/date filtering over detections
  with, if installed, CLIP cosine-similarity ranking over scene (and crop)
  embeddings. Similarity results are labelled as such and are never
  presented as detections.
- **Video** is stored locally; ffmpeg extracts keyframes into
  `data/cache/frames/`, each keyframe is detected like a photo, and
  detections carry their timestamp so search can point into the clip.
- **Places** group scenes; the change feed compares category presence
  across a place's scenes over time — category-level hints, not item
  tracking.

Details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) ·
API: [`docs/API.md`](docs/API.md) · UX flows: [`docs/UX_FLOWS.md`](docs/UX_FLOWS.md)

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
- **Fixed detector vocabulary.** Only the 80 COCO categories can be
  *detected* (boxed). V2 free-text search is similarity ranking, not
  open-vocabulary detection: "red scissors" can rank scenes that look
  like red scissors, but nothing is boxed or confirmed, small items in
  wide shots are easily outranked, and negation/counting ("the notebook
  *without* stickers") does not work reliably.
- **Photos are moments, not live tracking.** WHEREABOUTS only knows what
  was visible in photos you chose to save, at the time you saved them.
- **Original files are not retained byte-for-byte.** Imports are
  normalized (orientation applied, EXIF stripped, long edge capped at
  1920 px) and that normalized copy is what is stored. Keep your originals
  elsewhere if you need them untouched. See
  [`docs/PRIVACY.md`](docs/PRIVACY.md).
- **No authentication.** The app is safe because it binds to `127.0.0.1`
  only. Exposing it to a network exposes your library — see
  [SECURITY.md](SECURITY.md).

## Quickstart

### Prerequisites

- Python 3.11+ (developed on 3.12)
- Node.js 20+ and npm
- ffmpeg + ffprobe on PATH (only needed for V2 video import; photos work
  without it)
- ~500 MB free disk for dependencies, model, and data (grows with your
  library; +~155 MB if you install the semantic model)
- No GPU needed. The reference target is a Windows 11 laptop with an
  Intel i5 (13th gen), integrated graphics, and 8 GB RAM.
- **Windows note:** development and testing so far ran on Linux; the
  Windows install path (`start.bat`, PowerShell steps below) is not
  yet verified on a real Windows machine. Reports welcome.

### 1. Clone and start

```bash
git clone https://github.com/jshshsbsbsj/whereabouts.git
cd whereabouts
python scripts/start.py
```

This starts the backend and frontend together. Then open
<http://127.0.0.1:5173>.

<details>
<summary>Manual start (two terminals)</summary>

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

</details>

> Both servers bind to `127.0.0.1` only — WHEREABOUTS is not exposed to
> your network. If PowerShell blocks venv activation, run
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that
> terminal first, or call `.venv\Scripts\python.exe` directly.

### 2. Install the detection model (first run)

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

### 3. Optional: install the semantic (free-text search) model

Free-text search needs a second, larger model — also explicit-download
only, never fetched silently. Use the in-app install action in Settings,
or run:

```bash
python scripts/download_semantic_model.py
```

This downloads CLIP ViT-B/32 quantized ONNX (~155 MB total, MIT license),
verifies every file against a pinned SHA-256, and stores it in
`data/models/`. Without it, category/tag/date search works exactly as
before and free-text similarity is simply unavailable (reported honestly,
never faked). You can also turn semantic search off in Settings
(`semantic_enabled`) after installing.

### Using it on your phone (honest version)

WHEREABOUTS is a local web app with an installable PWA shell — **it is
not a native iOS/Android app**, and there is no app-store download.

- **Same computer:** open <http://127.0.0.1:5173> in Chrome/Edge and use
  "Install app" — you get an app window, icon, and offline shell. This
  works today with zero extra setup.
- **Your phone on the same Wi-Fi:** this does **not** work out of the
  box. Both servers bind to `127.0.0.1` (this computer only) by design,
  so your phone cannot reach them. Making it reachable means changing
  the backend/frontend host binding to your LAN address (e.g.
  `0.0.0.0`) — and that has a real security implication: WHEREABOUTS has
  **no login**, so anyone on that network who finds the port could view
  and delete your library. Only do this on a network you fully trust,
  and turn it off afterwards. It is not a supported, hardened mode.
- **Path to a real phone app:** the backend API (`/api/v1`, see
  [`docs/API.md`](docs/API.md)) is the contract a native shell would
  reuse — e.g. wrapping this frontend with Capacitor, or a React Native
  client talking to the same API. That is future work, not something
  shipped or promised today.

## Your data

Everything lives in one local folder, `data/` in the repo root (override
with `WHEREABOUTS_DATA_DIR`):

```
data/
  whereabouts.sqlite3   # scenes, detections, tags, jobs, settings, places, embeddings
  library/              # normalized scene images (EXIF stripped) + stored videos
  thumbnails/           # list thumbnails (video poster frames included)
  annotated/            # images with detection boxes drawn
  models/               # downloaded ONNX weights (YOLOX + optional CLIP)
  backups/              # exported backup archives
  cache/                # disposable cache; cache/frames/ holds video keyframes
```

`data/` is git-ignored. Back it up like any folder you care about, or use
the in-app backup export. Deleting `data/` deletes your entire library.
Backups are **unencrypted** — see [SECURITY.md](SECURITY.md).

## Privacy in one paragraph

WHEREABOUTS makes exactly one kind of network request: downloading model
weights (YOLOX from the official GitHub release and/or the optional CLIP
semantic model from Hugging Face), only when you click install (or run a
download script). Inference, storage, and search are entirely local; there
are no accounts, analytics, crash reporters, or remote fonts/assets. The
servers listen on `127.0.0.1` only. Full details:
[`docs/PRIVACY.md`](docs/PRIVACY.md) · threat model:
[`SECURITY.md`](SECURITY.md) · principles: [`ETHICS.md`](ETHICS.md)

## Performance (measured, not promised)

Measured on the shared 4-CPU build VM (contended — treat as upper
bounds; your machine will differ). Warm inference on a 640×480 photo,
p50: YOLOX-Nano ~91–107 ms, YOLOX-Tiny ~192–197 ms, YOLOX-Small
~853–915 ms (640 px input). Semantic embeddings: image ~191–193 ms p50,
text query ~12–18 ms p50. Extracting keyframes from a generated 10 s
640×480 clip: ~0.57–0.59 s p50. Models load once and are reused by a
single inference worker. Full method and caveats:
[`docs/PERFORMANCE.md`](docs/PERFORMANCE.md) (reproduce with
`scripts/benchmark.py` and `scripts/benchmark_v2.py`).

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

## Documentation

Start at the [docs index](docs/README.md). Highlights:

| Doc | What it covers |
|---|---|
| [`docs/FAQ.md`](docs/FAQ.md) | Common questions, honest answers |
| [`docs/V2_GUIDE.md`](docs/V2_GUIDE.md) | Plain-language guide to the V2 features |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | System design, data model, processing |
| [`docs/API.md`](docs/API.md) | HTTP API (`/api/v1`) reference |
| [`docs/SEMANTIC_MODEL.md`](docs/SEMANTIC_MODEL.md) | Free-text search model: choice, license, limits |
| [`docs/PRIVACY.md`](docs/PRIVACY.md) | What is stored, what leaves the device (almost nothing) |
| [`SECURITY.md`](SECURITY.md) | Threat model, trust boundaries, disclosure |
| [`ETHICS.md`](ETHICS.md) | No facial recognition, consent, accuracy honesty |
| [`TERMS.md`](TERMS.md) | Acceptable use, no warranty, model licenses |
| [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) | Common problems and fixes |
| [`MODEL_LICENSES.md`](MODEL_LICENSES.md) / [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) | Model & dependency licenses |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) · [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) · [`CHANGELOG.md`](CHANGELOG.md) | Contributing, conduct, releases |

## Roadmap

Near-term, in rough order — no dates promised:

1. Refreshed `v3-*.png` screenshots with real data and a short demo recording.
2. Instance-level matching ("is this the same mug?") — research only;
   high risk of overclaiming, gated on evidence quality
   ([`docs/INSTANCE_MATCHING_RESEARCH.md`](docs/INSTANCE_MATCHING_RESEARCH.md)).
3. Revisit a true open-vocabulary detector if a permissively licensed
   model measures <~3 s/image on target-class CPU (OWL-ViT measured
   7.5–8.3 s/image and was rejected — see
   [`docs/SEMANTIC_MODEL.md`](docs/SEMANTIC_MODEL.md)).
4. Packaging polish for the Windows target laptop (one-click start,
   fewer manual steps).
5. A native phone shell (Capacitor / React Native) reusing the `/api/v1`
   contract — only with a real answer for authentication and sync;
   not promised.

Explicitly **not** planned: cloud sync, accounts, facial recognition,
background/continuous capture, telemetry, paid APIs.

## Contributing & support

Contributions are welcome — read [`CONTRIBUTING.md`](CONTRIBUTING.md)
first (the ground rules there are non-negotiable: local-first, honest AI,
no facial recognition, permissive licenses only) and
[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md). For help, check the
[FAQ](docs/FAQ.md) and [troubleshooting guide](docs/TROUBLESHOOTING.md),
then open a GitHub issue — **never attach photos, videos, backups, or
database files from your real library**; reproduce with a synthetic/demo
image. Security issues: report privately per [SECURITY.md](SECURITY.md).

## License

WHEREABOUTS source code is MIT-licensed — see [`LICENSE`](LICENSE).
Copyright © 2026 Yassin Ayman Said. Use is also subject to
[`TERMS.md`](TERMS.md), which supplements (does not replace) the MIT
License.

The YOLOX model weights are Apache-2.0 (Megvii-BaseDetection) and the
optional CLIP semantic weights are MIT (OpenAI); both are downloaded
separately, never bundled in this repo; see
[`MODEL_LICENSES.md`](MODEL_LICENSES.md) and
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

<div align="center">

**WHEREABOUTS — Your world, remembered. Privately.**

</div>
