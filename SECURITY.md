# Security Policy — WHEREABOUTS

WHEREABOUTS is a **local-first, single-user** visual-memory app. It runs
on your own machine, stores everything in a local `data/` directory,
runs object detection locally (YOLOX ONNX on CPU), and has **no cloud
component, no accounts, no telemetry, and no paid APIs**. This document
describes the threat model that design implies, the boundaries it does
and does not defend, and how to report a vulnerability.

## Supported versions

| Version | Supported |
| ------- | --------- |
| Latest `main` / 0.1.x | ✅ |
| Anything older | ❌ (please update first) |

## Reporting a vulnerability

Please report security issues **privately** — do not open a public
issue with exploit details, and never attach real photos, backups, or
database files (they contain personal data).

1. Preferred: GitHub **private vulnerability reporting** on this
   repository (Security tab → "Report a vulnerability"), if enabled.
2. Otherwise, contact the maintainer directly through GitHub and ask
   for a private channel before sharing details.

A useful report includes: the affected version/commit, your OS, steps
to reproduce (synthetic images only, please), the impact you observed,
and — if you have one — a suggested fix. This is a small
single-maintainer project, so responses are best-effort; you will get
an acknowledgement and, once a fix lands, credit in the release notes
unless you prefer to stay anonymous.

## Threat model

### Assets

- Your photos (normalized copies, thumbnails, annotated copies) and
  the SQLite database describing them (titles, notes, tags, detection
  history) under `data/`.
- Backup archives exported from the app — they contain the full
  database and images.
- The integrity of your scene history (detections must never be
  fabricated or silently altered).

### Trust boundaries

WHEREABOUTS assumes **the machine and the OS user account are
trusted**. Concretely:

- The backend binds to **loopback only** (`127.0.0.1:8000` by default)
  and has **no authentication**. Anyone or anything that can already
  make requests to that port as your local user — another local
  process, another user on a shared machine, malware running as you —
  can use the full API, including export and delete. Protecting
  against a compromised local account is out of scope; use OS-level
  account separation and full-disk encryption for that.
- **Do not expose the backend to a network** (no port forwarding, no
  `0.0.0.0` bind, no reverse proxy without adding your own
  authentication in front). The app is not designed to be a
  multi-user or internet-facing service.
- Data at rest is **not encrypted by the app**. The `data/` directory
  and any exported backup zip are as sensitive as the photos inside
  them; store and share them accordingly.
- The frontend is served locally (Vite dev server on loopback, or a
  local build). CORS allows only `http://127.0.0.1:5173` and
  `http://localhost:5173`, without credentials.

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
- **Hostile uploads** — only JPEG/PNG/WEBP are accepted (sniffed from
  content, not filename or content-type). Byte-size (default 25 MB,
  configurable 1–100 MB) and decoded-pixel (40 MP) ceilings are
  enforced, the pixel ceiling from the image header before decoding,
  as a decompression-bomb guard. Corrupt/truncated files are rejected
  with structured errors and nothing is stored.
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
- **Accidental destruction** — deleting *all* data requires an exact
  `{"confirm": "DELETE"}` body; wrong/missing confirmation is
  rejected with data intact. Cache cleanup never touches the image
  library. A failed re-processing (retry) never destroys previous
  detections.
- **Information leakage in API responses** — responses contain no
  absolute filesystem paths, and structured errors
  (`{"error": {"code", "message"}}`) do not echo submitted content.
- **Injection** — database access is parameterized (SQLAlchemy);
  user text (titles, notes, tags, search queries) is stored and
  returned as inert JSON strings.
- **Model supply chain** — weights are downloaded only on explicit
  user action (model install), never silently. YOLOX-Nano is verified
  against a pinned SHA-256 before being moved into place; a failed or
  tampered download is discarded and existing weights are untouched.
  The deterministic fake provider exists for tests only
  (`WHEREABOUTS_PROVIDER=fake`), is never the default, and is
  labelled as not-a-real-model wherever it appears. A missing model
  surfaces as an honest `not_installed` state — detections are never
  fabricated.
- **Honest AI surface** — detections are category observations in a
  saved scene. Search reports unsupported categories as unsupported
  instead of guessing, and comparison never claims physical-object
  identity or movement.

### Known limitations / residual risks

- **No authentication** (see trust boundaries above). This is a
  deliberate local-only design, not a hardening oversight — but it
  means network exposure is unsafe.
- **Drive-by requests from websites:** CORS prevents other websites
  from *reading* API responses, and non-simple requests (PATCH,
  DELETE — including delete-all) are blocked by preflight. However, a
  malicious page in your browser could still *send* simple requests
  to the loopback backend (e.g. upload junk scenes, trigger a backup
  export or model install) while the app is running. It cannot read
  your data back this way. A future hardening step is an Origin/Host
  check or a local token on mutating requests; until then, treat
  "app running + untrusted browsing" as a small residual risk.
- **YOLOX-Tiny checksum:** unlike Nano, the Tiny weights have no
  pinned SHA-256 in the app (rather than guessing one); downloads are
  verified by size and by successfully loading as an ONNX model.
  Prefer Nano if checksum pinning matters to you.
- **Backups are unencrypted zips.** Anyone with the file has your
  photos and history. Encrypt before storing off-device.
- **Dependency risk:** the app pins its Python/JS dependencies, but —
  like any local app — a compromised dependency or model file placed
  in `data/models/` by another local process is outside its control.
- Detection accuracy is limited (small CPU model): "not detected"
  never means "not there". Do not rely on WHEREABOUTS as a security
  camera, inventory system of record, or safety device. It performs
  **no facial recognition** and no person identification.

## Scope

In scope: the backend API and services, imaging/ingestion, backup
export/restore, model download/verification, frontend handling of API
data, and the local storage layout.

Out of scope: attacks requiring an already-compromised local account
or physical access, network-exposed deployments (unsupported),
third-party model accuracy, and social engineering.

Thank you for helping keep WHEREABOUTS safe and honest.
