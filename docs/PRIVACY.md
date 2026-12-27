# WHEREABOUTS — Privacy

WHEREABOUTS is built so that your photos and videos of your private
spaces stay yours. This document states exactly what is stored, where,
and what — if anything — ever leaves your device. If the code and this
document ever disagree, that is a bug: please report it (see
[`../SECURITY.md`](../SECURITY.md)). The principles behind these choices
are in [`../ETHICS.md`](../ETHICS.md).

## The short version

- Everything runs locally. There is no account, no cloud, no telemetry,
  no analytics, no crash reporting, no ads, no paid APIs.
- The **only** outbound network requests the application makes are
  model-weight downloads, and only when you explicitly click *Install
  model* / install the semantic model (or run the download scripts).
  No image, video, detection, embedding, search, or usage data is sent
  with those requests — they are plain file downloads.
- Both servers bind to `127.0.0.1` (localhost) only. WHEREABOUTS is not
  reachable from your network, let alone the internet, unless you
  deliberately reconfigure it — which you should not do with real data
  (it has no login; see [`../SECURITY.md`](../SECURITY.md)).
- No facial recognition, no person identification, no background or
  continuous capture. The camera starts only when you click.

## What is stored, and where

All data lives in one folder you own: `data/` in the repo root
(override with `WHEREABOUTS_DATA_DIR`). It is git-ignored and never
committed.

| Location | Contents |
|---|---|
| `data/whereabouts.sqlite3` | Scenes (title, note, tags, timestamps, status), detections (category, confidence, box coordinates, your label edits), places, semantic embeddings (if installed), processing jobs, settings |
| `data/library/` | Normalized scene images under generated UUID filenames; stored video files for video scenes |
| `data/thumbnails/` | Small list thumbnails and video poster frames derived from your media |
| `data/annotated/` | Copies of scene images with detection boxes drawn |
| `data/cache/` (incl. `cache/frames/`) | Disposable cache; extracted video keyframes. Safe to delete |
| `data/models/` | Downloaded ONNX weights (YOLOX; optional CLIP) |
| `data/backups/` | Backup archives you explicitly export (**unencrypted**) |

Nothing is stored anywhere else by the app: no registry entries, no
hidden profile folders, no browser tracking storage. (Your browser may
cache the local web app's static files — including the PWA service
worker's offline app shell — as it would any site. Clearing site data
for `127.0.0.1:5173` removes that cache; your library in `data/` is
unaffected.)

A note on **embeddings**: if you install the semantic model,
WHEREABOUTS stores a numeric vector (512 numbers) per scene/crop,
derived from your photo, so free-text search can rank by visual
similarity. Embeddings can leak information about the photos they came
from, so treat the database as sensitively as the images. Embeddings
live only in `data/`, are covered by backup/delete like everything
else, and are never uploaded. Turn semantic search off in Settings
(`semantic_enabled`) if you don't want it used.

## Image and video handling specifics

- **EXIF is stripped.** Imported photos are decoded, orientation is
  applied, and the stored copy contains no EXIF metadata — including
  no GPS location, camera serial, or original timestamps embedded in
  the file. (The scene's `captured_at` is a database field you
  control, not file metadata.)
- **Originals are not retained byte-for-byte.** The stored archival
  image is normalized: long edge capped at 1920 px, re-encoded. If you
  need pristine originals, keep them in your usual photo library;
  WHEREABOUTS is a memory index, not your photo archive.
- **Videos** (MP4/WebM/MOV, ≤200 MB, ≤10 min) are stored in
  `data/library/` so you can play them back and jump to detected
  moments; up to 60 keyframes are extracted locally with ffmpeg into
  `data/cache/frames/` for detection. Video files are stored as
  imported — unlike photos, embedded container metadata is not
  stripped — so treat stored videos as carrying whatever metadata
  your camera wrote. Delete the scene to remove the stored video and
  its keyframes.
- **Camera is opt-in, every time.** The browser camera starts only
  when you click to capture, shows the browser's own permission
  prompt, and tracks are stopped when you close capture or leave the
  page. There is no background, scheduled, or continuous capture.
- **No facial recognition.** The detector recognizes 80
  everyday-object categories (COCO). It does not identify people,
  faces, or individuals, and no biometric data is created or stored.
  ("person" is a category label like "chair"; it carries no
  identity.) The optional CLIP model produces whole-scene similarity
  vectors, not face templates, and is never used to identify anyone.

## What leaves the device

| Action | Network behavior |
|---|---|
| Normal use (capture, import, detect, search, compare, places, settings) | None. All local. |
| Install detection model (explicit click / script) | Downloads YOLOX weights (`yolox_nano.onnx` 3.5 MB, `yolox_tiny.onnx` ~20 MB, or `yolox_s.onnx` ~36 MB) from the official `github.com/Megvii-BaseDetection/YOLOX` release; verified before use (SHA-256-pinned for Nano, Tiny, and Small). GitHub sees a normal file-download request (your IP, user agent) as with any download. |
| Install semantic model (explicit click / script, optional) | Downloads CLIP ViT-B/32 quantized ONNX (~155 MB) from a pinned revision of `huggingface.co/Xenova/clip-vit-base-patch32`; every file SHA-256-verified. Hugging Face sees a normal file-download request. |
| Installing dependencies (`pip install`, `npm install`) | Standard package downloads from PyPI/npm, as with any dev setup. |
| Backup export | Writes a local archive file. Sending it anywhere is your choice, outside the app. |

There are no update checks, license checks, or "phone home" behaviors.
Search queries — including free-text semantic queries — are embedded
and matched locally; they are never sent anywhere.

## Your control over the data

- **Delete a scene:** removes its database rows (detections, tags,
  jobs, embeddings cascade) and its image/thumbnail/annotated files
  (plus stored video and keyframes for video scenes).
- **Delete a place:** removes only the place; its scenes remain,
  unassigned.
- **Delete everything:** Settings → delete all data (requires typing
  `DELETE`); wipes scenes, files, and rows, keeps only settings.
  Deleting the whole `data/` folder yourself has the same effect.
- **Back up / restore:** export an archive from the app, or simply
  copy the `data/` folder. Restore validates the archive before
  applying it. **Backups are unencrypted** — encrypt before storing
  them off-device or sharing them.
- **Clean cache:** removes cache (including video keyframes) and
  orphan thumbnails only, never library media.
- **Correct the record:** rename detection labels or hide false
  positives; your edits are stored locally like everything else.
- **Turn features off:** semantic search can be disabled in Settings;
  category/tag/date search keeps working.

Note on deletion: files are removed from the filesystem normally; as
with any local app, forensic recovery from disk — or copies in
backups you exported, OS snapshots, or synced folders — is outside
the threat model. Use full-disk encryption if that matters to you.

## Threat model & honest limits

WHEREABOUTS assumes a single user on their own machine. It has **no
authentication**, because it listens only on localhost — anyone who
can open a browser on your unlocked machine could open the app, just
as they could open your photo folder. Protect it the way you protect
your files: OS account password, disk encryption, screen lock.

Do **not** port-forward the backend, bind it to `0.0.0.0`, or put it
behind a public reverse proxy with real data — including to reach it
from your phone over Wi-Fi. It is not hardened for network exposure,
and anyone on that network could view and delete your library. Full
threat model: [`../SECURITY.md`](../SECURITY.md).

## Children, workplaces, shared spaces

Only photograph spaces you have the right to photograph. WHEREABOUTS
gives you a searchable memory of what you capture; responsibility for
consent of people whose spaces, belongings, or images appear in your
photos and videos is yours. See [`../ETHICS.md`](../ETHICS.md) for
guidance.
