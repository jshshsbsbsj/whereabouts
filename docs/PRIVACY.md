# WHEREABOUTS — Privacy

WHEREABOUTS is built so that your photos of your private spaces stay
yours. This document states exactly what is stored, where, and what —
if anything — ever leaves your device. If the code and this document
ever disagree, that is a bug: please report it.

## The short version

- Everything runs locally. There is no account, no cloud, no telemetry,
  no analytics, no crash reporting, no ads, no paid APIs.
- The **only** outbound network request the application makes is
  downloading the detection model weights, and only when you explicitly
  click *Install model* (or run `python scripts/download_model.py`).
  No image, detection, or usage data is sent with that request — it is a
  plain file download from the official YOLOX GitHub release.
- Both servers bind to `127.0.0.1` (localhost) only. WHEREABOUTS is not
  reachable from your network, let alone the internet, unless you
  deliberately reconfigure it — which you should not do with real data.

## What is stored, and where

All data lives in one folder you own: `data/` in the repo root
(override with `WHEREABOUTS_DATA_DIR`). It is git-ignored and never
committed.

| Location | Contents |
|---|---|
| `data/whereabouts.sqlite3` | Scenes (title, note, tags, timestamps, status), detections (category, confidence, box coordinates, your label edits), processing jobs, settings |
| `data/library/` | Normalized scene images under generated UUID filenames |
| `data/thumbnails/` | Small list thumbnails derived from your images |
| `data/annotated/` | Copies of scene images with detection boxes drawn |
| `data/models/` | Downloaded YOLOX ONNX weights |
| `data/backups/` | Backup archives you explicitly export |
| `data/cache/` | Disposable cache; safe to delete |

Nothing is stored anywhere else by the app: no registry entries, no
hidden profile folders, no browser tracking storage. (Your browser may
cache the local web app's static files as it would any site.)

## Image handling specifics

- **EXIF is stripped.** Imported photos are decoded, orientation is
  applied, and the stored copy contains no EXIF metadata — including no
  GPS location, camera serial, or original timestamps embedded in the
  file. (The scene's `captured_at` is a database field you control, not
  file metadata.)
- **Originals are not retained byte-for-byte.** The stored archival
  image is normalized: long edge capped at 1920 px, re-encoded. If you
  need pristine originals, keep them in your usual photo library;
  WHEREABOUTS is a memory index, not your photo archive.
- **Camera is opt-in, every time.** The browser camera starts only when
  you click to capture, shows the browser's own permission prompt, and
  tracks are stopped when you close capture or leave the page. There is
  no background, scheduled, or continuous capture.
- **No facial recognition.** The model detects 80 everyday-object
  categories (COCO). It does not identify people, faces, or individuals,
  and no biometric data is created or stored. ("person" is a category
  label like "chair"; it carries no identity.)

## What leaves the device

| Action | Network behavior |
|---|---|
| Normal use (capture, detect, search, compare, settings) | None. All local. |
| Install model (explicit click / script) | Downloads `yolox_nano.onnx` (3.5 MB) or `yolox_tiny.onnx` (~20 MB) from `github.com/Megvii-BaseDetection/YOLOX` release assets; verified before use. GitHub sees a normal file-download request (your IP, user agent) as with any download. |
| Installing dependencies (`pip install`, `npm install`) | Standard package downloads from PyPI/npm, as with any dev setup. |
| Backup export | Writes a local archive file. Sending it anywhere is your choice, outside the app. |

There are no update checks, license checks, or "phone home" behaviors.

## Your control over the data

- **Delete a scene:** removes its database rows (detections, tags, jobs
  cascade) and its image/thumbnail/annotated files.
- **Delete everything:** Settings → delete all data (requires typing
  `DELETE`); wipes scenes, files, and rows, keeps only settings.
  Deleting the whole `data/` folder yourself has the same effect.
- **Back up / restore:** export an archive from the app, or simply copy
  the `data/` folder. Restore validates the archive before applying it.
- **Clean cache:** removes cache and orphan thumbnails only, never
  library images.
- **Correct the record:** rename detection labels or hide false
  positives; your edits are stored locally like everything else.

Note on deletion: files are removed from the filesystem normally; as
with any local app, forensic recovery from disk is outside the threat
model. Use full-disk encryption if that matters to you.

## Threat model & honest limits

WHEREABOUTS assumes a single user on their own machine. It has **no
authentication**, because it listens only on localhost — anyone who can
open a browser on your unlocked machine could open the app, just as
they could open your photo folder. Protect it the way you protect your
files: OS account password, disk encryption, screen lock.

Do **not** port-forward the backend, bind it to `0.0.0.0`, or put it
behind a public reverse proxy with real data. It is not hardened for
network exposure.

## Children, workplaces, shared spaces

Only photograph spaces you have the right to photograph. WHEREABOUTS
gives you a searchable memory of what you capture; responsibility for
consent of people whose spaces or belongings appear in your photos is
yours.
