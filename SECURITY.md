# Security Policy — WHEREABOUTS

WHEREABOUTS is a **local-first, single-user** visual-memory app. It runs
on your own machine, stores everything in a local `data/` directory,
runs object detection (YOLOX ONNX) and optional semantic search (CLIP
ONNX) locally on CPU, and has **no cloud component, no accounts, no
telemetry, and no paid APIs**. This document describes the threat model
that design implies, the boundaries it does and does not defend, and how
to report a vulnerability. For the user-facing version see
[`docs/PRIVACY.md`](docs/PRIVACY.md); for the principles behind the
design see [`ETHICS.md`](ETHICS.md).

## Supported versions

| Version | Supported |
| ------- | --------- |
| Latest `main` / 0.2.x (V2) | ✅ |
| 0.1.x (V1) | ⚠️ Security fixes only where they apply cleanly; please update |
| Anything older | ❌ (please update first) |

## Reporting a vulnerability (responsible disclosure)

Please report security issues **privately** — do not open a public
issue with exploit details, and never attach real photos, videos,
backups, or database files (they contain personal data).

1. Preferred: GitHub **private vulnerability reporting** on this
   repository (Security tab → "Report a vulnerability"), if enabled.
2. Otherwise, contact the maintainer directly through GitHub and ask
   for a private channel before sharing details.

A useful report includes: the affected version/commit, your OS, steps
to reproduce (synthetic images only, please), the impact you observed,
and — if you have one — a suggested fix.

What to expect: this is a small single-maintainer project, so responses
are best-effort. You will get an acknowledgement, a fix or a documented
mitigation where feasible, and credit in the release notes /
[`CHANGELOG.md`](CHANGELOG.md) unless you prefer to stay anonymous.
Please give the maintainer a reasonable window to ship a fix before
public disclosure. Good-faith research against **your own** local
installation is welcome; there is no hosted service to test against,
and no bug-bounty program.

## Threat model

### Assets

- Your photos and videos (normalized images, stored video files,
  thumbnails/poster frames, annotated copies, extracted keyframes) and
  the SQLite database describing them (titles, notes, tags, places,
  detection history, semantic embeddings) under `data/`.
- Semantic embeddings specifically: they are derived from private
  photos and can leak information about them, so they are treated with
  the same sensitivity as the images themselves.
- Backup archives exported from the app — they contain the full
  database and images.
- The integrity of your scene history (detections must never be
  fabricated or silently altered).

### Trust boundaries

WHEREABOUTS assumes **the machine and the OS user account are
trusted**. Concretely:

- The backend binds to **loopback only** (`127.0.0.1:8000` by default;
  the frontend dev server / PWA shell likewise on `127.0.0.1:5173`) and
  has **no authentication**. Anyone or anything that can already make
  requests to that port as your local user — another local process,
  another user on a shared machine, malware running as you — can use
  the full API, including export and delete. Protecting against a
  compromised local account is out of scope; use OS-level account
  separation and full-disk encryption for that.
- **Do not expose the backend to a network** (no port forwarding, no
  `0.0.0.0` bind, no reverse proxy without adding your own
  authentication in front). The app is not designed to be a
  multi-user or internet-facing service. This includes the
  phone-on-Wi-Fi setup: rebinding to a LAN address makes your whole
  library readable and deletable by anyone on that network, because
  there is no login. It is not a supported, hardened mode.
- Data at rest is **not encrypted by the app**. The `data/` directory
  and any exported backup zip are as sensitive as the photos inside
  them; store and share them accordingly.
- The frontend is served locally (Vite dev server on loopback, or a
  local build / installed PWA). CORS allows only
  `http://127.0.0.1:5173` and `http://localhost:5173`, without
  credentials.
- ffmpeg/ffprobe (video import only) run as local subprocesses on
  files you imported. A malicious video file is therefore also an
  input to your installed ffmpeg — keep ffmpeg updated like any other
  media parser. Photos work without ffmpeg installed at all.

### Data flow

```
You ──capture/import──▶ Browser/PWA (127.0.0.1:5173)
                              │ /api proxy (loopback only)
                              ▼
                        FastAPI (127.0.0.1:8000, no auth)
                              │
              ┌───────────────┼────────────────────┐
              ▼               ▼                    ▼
        YOLOX / CLIP     ffmpeg (video        SQLite + data/
        ONNX on CPU      keyframes)           files on disk
        (local files)    (local subprocess)

Only outbound network traffic, ever:
  explicit model install ──▶ github.com/Megvii-BaseDetection/YOLOX
                             (YOLOX weights)
                         ──▶ huggingface.co/Xenova/clip-vit-base-patch32
                             (optional CLIP weights, pinned revision)
```

No image, video, embedding, detection, search query, or usage data is
sent with those downloads — they are plain file downloads. The
download host sees what any file download reveals (your IP address and
user agent). There are no update checks, license checks, analytics,
crash reporters, remote fonts, or other "phone home" behaviors.

### Network surface

| Surface | Binding | Notes |
|---|---|---|
| Frontend (Vite dev / PWA shell) | `127.0.0.1:5173` | Static local app; service worker caches the app shell for offline launch. Your library still requires the backend running. |
| Backend API (`/api/v1`) | `127.0.0.1:8000` | No authentication — loopback is the security boundary. CORS: only the two local frontend origins above, no credentials. |
| Model download (YOLOX) | outbound HTTPS, explicit action only | Official Megvii-BaseDetection GitHub release assets. Nano, Tiny, and Small are all SHA-256-pinned. |
| Model download (CLIP, optional) | outbound HTTPS, explicit action only | Pinned revision of `Xenova/clip-vit-base-patch32` on Hugging Face; every file SHA-256-pinned. |
| Dependency install (`pip`/`npm`) | outbound, at setup time | Standard PyPI/npm downloads, as with any dev setup; versions pinned. |
| Everything else | — | No listening sockets beyond the two loopback ports; no telemetry, sync, or remote assets at runtime. |

### Storage locations

All application data lives in one folder: `data/` in the repo root
(override with `WHEREABOUTS_DATA_DIR`). It is git-ignored.

| Location | Contents | Sensitivity |
|---|---|---|
| `data/whereabouts.sqlite3` (+ `-wal`/`-shm`) | Scenes (title, note, tags, timestamps, status), detections (category, confidence, boxes, your label edits), places, change-feed inputs, semantic embeddings, jobs, settings | High — your full history + embeddings |
| `data/library/` | Normalized scene images (EXIF stripped, UUID names) + stored video files | High — your photos/videos |
| `data/thumbnails/` | List thumbnails, video poster frames | High (derived imagery) |
| `data/annotated/` | Scene images with detection boxes drawn | High (derived imagery) |
| `data/cache/` (incl. `cache/frames/`) | Disposable cache; extracted video keyframes | High while present; safe to delete |
| `data/models/` | Downloaded ONNX weights (YOLOX, optional CLIP) | Low (public weights) |
| `data/backups/` | Backup archives you explicitly export | **Highest** — full database + images in one file |

Nothing is stored elsewhere by the app: no registry entries, no hidden
profile folders. Your browser may cache the local app's static files
(service worker / HTTP cache) as it would any site; that cache holds
the app shell, and clearing site data for `127.0.0.1:5173` removes it.

### Deletion, export, and backup

- **Delete a scene:** removes its database rows (detections, tags,
  jobs, embeddings cascade) and its image/thumbnail/annotated files
  (and stored video/keyframes for video scenes).
- **Delete a place:** removes only the place; scenes survive as
  "no place".
- **Delete everything:** Settings → delete all data requires an exact
  `{"confirm": "DELETE"}` body; wrong/missing confirmation is rejected
  with data intact. Deleting the whole `data/` folder yourself has
  the same effect.
- **Cache cleanup** removes cache and orphan thumbnails only, never
  library images.
- **Export/backup:** writes a local archive (database + files) to
  `data/backups/` for you to download/copy. **Backups are unencrypted
  zips** — anyone with the file has your photos and history. Encrypt
  before storing off-device, and treat backup files like the library
  itself.
- **Restore** validates the archive before touching live data (see
  below) and rolls back on failure.
- **Deletion is filesystem deletion.** Files are removed normally;
  forensic recovery from disk (especially SSDs, snapshots, synced
  folders) is outside the threat model. Use full-disk encryption if
  that matters to you, and remember copies may exist in backups you
  exported or OS-level backups of `data/`.

### What the app defends against

These behaviours are covered by the backend test suite
(`backend/tests/`, especially `test_security.py` and
`test_backup.py`):

- **Path traversal** — every file-serving route (scene image,
  thumbnail, annotated, backup download) resolves files through a
  single `safe_join` guard inside the managed `data/` subdirectories.
  `../`, absolute paths, backslash traversal, encoded traversal and
  symlinks pointing outside `data/` are rejected; even a poisoned
  database path cannot make the app serve files outside `data/`.
  Upload filenames are ignored for storage — files are written under
  server-generated UUID names.
- **Hostile uploads** — only JPEG/PNG/WEBP images are accepted
  (sniffed from content, not filename or content-type). Byte-size
  (default 25 MB, configurable 1–100 MB) and decoded-pixel (40 MP)
  ceilings are enforced, the pixel ceiling from the image header
  before decoding, as a decompression-bomb guard. Video import is
  capped (≤200 MB, ≤10 min, ≤60 keyframes). Corrupt/truncated files
  are rejected with structured errors and nothing is stored.
- **Metadata leakage** — EXIF orientation is applied, then all
  EXIF/metadata (camera, timestamps, GPS if present) is stripped by
  re-encoding from decoded pixels. Original uploaded bytes are not
  retained; appended payloads (polyglot files) do not survive
  normalization.
- **Malicious backups** — restore validates, before touching live
  data: zip structure, entry paths (no traversal, absolute paths,
  backslashes, symlinks, duplicates, or unexpected files), manifest
  schema version, and a SHA-256 + size check for every file against
  the manifest, plus SQLite integrity and required tables on the
  staged database. Entry-count and uncompressed-size caps guard
  against zip bombs. A rejected archive leaves live data untouched;
  a failed swap rolls back to the previous data.
- **Accidental destruction** — deleting *all* data requires the exact
  confirmation above. Cache cleanup never touches the image library.
  A failed re-processing (retry) never destroys previous detections.
- **Information leakage in API responses** — responses contain no
  absolute filesystem paths, and structured errors
  (`{"error": {"code", "message"}}`) do not echo submitted content.
- **Injection** — database access is parameterized (SQLAlchemy);
  user text (titles, notes, tags, search queries) is stored and
  returned as inert JSON strings.
- **Model supply chain** — weights are downloaded only on explicit
  user action (model install), never silently, and never committed to
  git. YOLOX-Nano, YOLOX-Small, and every CLIP file are verified
  against pinned SHA-256 hashes before being moved into place; a
  failed or tampered download is discarded and existing weights are
  untouched. The deterministic fake provider exists for tests only
  (`WHEREABOUTS_PROVIDER=fake`), is never the default, and is
  labelled as not-a-real-model wherever it appears. A missing model
  surfaces as an honest `not_installed` state — detections are never
  fabricated.
- **Honest AI surface** — detections are category observations in a
  saved scene; semantic results are labelled "visually similar to …",
  never as detections. Search reports unsupported categories as
  unsupported instead of guessing, and comparison/change-feed never
  claim physical-object identity or movement.

### Known limitations / residual risks

- **No authentication** (see trust boundaries above). This is a
  deliberate local-only design, not a hardening oversight — but it
  means network exposure is unsafe. Anyone with access to your
  unlocked OS account can open the app, just as they could open your
  photo folder.
- **Drive-by requests from websites:** CORS prevents other websites
  from *reading* API responses, and non-simple requests (PATCH,
  DELETE — including delete-all) are blocked by preflight. However, a
  malicious page in your browser could still *send* simple requests
  to the loopback backend (e.g. upload junk scenes, trigger a backup
  export or model install) while the app is running. It cannot read
  your data back this way. A future hardening step is an Origin/Host
  check or a local token on mutating requests; until then, treat
  "app running + untrusted browsing" as a small residual risk.
- **Backups are unencrypted zips.** Anyone with the file has your
  photos and history. Encrypt before storing off-device.
- **Data at rest is unencrypted.** Protect `data/` with OS account
  separation and full-disk encryption.
- **Dependency and local-file risk:** the app pins its Python/JS
  dependencies, but — like any local app — a compromised dependency,
  a compromised ffmpeg, or a model file placed in `data/models/` by
  another local process is outside its control.
- **Embeddings can leak.** Semantic embeddings are derived from your
  photos; anyone who obtains the database may be able to infer things
  about scene content from them. They are covered by the same
  backup/delete semantics as images and are never uploaded.
- Detection accuracy is limited (small CPU models): "not detected"
  never means "not there", and a similarity match is not proof of
  presence. Do not rely on WHEREABOUTS as a security camera,
  inventory system of record, or safety device. It performs **no
  facial recognition** and no person identification.

## Scope

In scope: the backend API and services, imaging/video ingestion,
backup export/restore, model download/verification, frontend handling
of API data, and the local storage layout.

Out of scope: attacks requiring an already-compromised local account
or physical access, network-exposed deployments (unsupported),
third-party model accuracy, and social engineering.

Thank you for helping keep WHEREABOUTS safe and honest.
