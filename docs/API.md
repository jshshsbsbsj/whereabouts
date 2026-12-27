# WHEREABOUTS — API Reference

Base URL (local only): `http://127.0.0.1:8000/api/v1`
The frontend reaches it through the Vite proxy at
`http://127.0.0.1:5173/api/v1`.

Conventions:

- JSON request/response bodies unless noted (multipart uploads, image
  downloads).
- Timestamps are UTC ISO-8601. Detection boxes are normalized `0..1`
  coordinates relative to the scene image.
- No absolute filesystem paths in responses.
- Errors are structured:
  `{"error": {"code": "machine_readable_code", "message": "Human text"}}`
  with an appropriate HTTP status.
- No authentication: this is a single-user localhost service. Do not
  expose it to a network.

## Health & system

### `GET /health`
```json
{ "status": "ok", "version": "0.2.0", "database": "ok", "storage": "ok",
  "model": { "provider": "yolox", "state": "ready", "name": "YOLOX-Nano" } }
```
`database`/`storage`: `"ok" | "error"`. Model `state`:
`"ready" | "not_installed" | "loading" | "error"`.

### `GET /system/info`
```json
{ "version": "0.2.0", "supported_formats": ["jpeg", "png", "webp"],
  "local_only": true, "data_dir_name": "data",
  "categories": ["person", "bicycle", "… 80 COCO labels …"] }
```

## Model

### `GET /model/status`
```json
{ "provider_id": "yolox", "name": "YOLOX-Nano", "state": "ready",
  "detail": "…", "download_size_mb": 3.5, "license": "Apache-2.0" }
```

### `POST /model/install`
Downloads and verifies the weights for the configured variant
(explicit user action — one of the app's only outbound network
requests) and returns the model status. Nano, Tiny, and Small are
all verified against pinned SHA-256 hashes (and must exceed 1 MB
and load as a valid ONNX session). On failure: `503` with code
`model_download_failed`.

`GET /model/status` (V2) also reports the available variants
(`nano` | `tiny` | `small`) with a speed/accuracy note per variant, so
clients can render the Settings picker without hard-coding trade-offs.
Rough measured ordering on the build VM (see `PERFORMANCE.md`): Nano
fastest/least accurate, Tiny in between, Small slowest (640 px input)
and most accurate of the three.

## Scenes

### `POST /scenes` → `202`
Multipart form: `file` (required; JPEG/PNG/WebP, ≤25 MB, ≤40 MP),
optional `title`, `note`, `tags` (comma-separated), `captured_at`,
and (V2) optional `place_id` to file the scene under a place.
Validates and normalizes the image (EXIF stripped, long edge ≤1920 px),
creates a `pending` scene, enqueues detection, returns the scene.
Validation failures: `413` (too large), `415` (unsupported format),
`422` (undecodable/invalid).

**V2 video:** the same endpoint accepts video files (MP4/WebM/MOV,
≤200 MB, ≤10 min) plus the same optional fields including `place_id`.
The scene is created with `media_type: "video"`, keyframes are
extracted locally with ffmpeg (≤60 frames, ≤1280 px, scene-change +
interval sampling), and detection runs per keyframe. Oversize/overlong
videos fail with `413`; undecodable video with `422`. If ffmpeg is not
installed, video import reports that honestly instead of failing
silently. `PATCH /scenes/{id}` also accepts `place_id` (or `null` to
unfile a scene).

### `GET /scenes`
Query: `limit`, `offset`, `q`, `tag`, `status`,
`sort=recent|oldest`. Returns `{ "items": [SceneSummary], "total": n }`.

### `GET /scenes/{id}` → SceneDetail (includes `detections[]`)
### `PATCH /scenes/{id}` — `{ "title"?, "note"?, "tags"? }` → SceneDetail
### `DELETE /scenes/{id}` → `{ "deleted": true }` (files + rows, cascade)
### `POST /scenes/{id}/retry` → `202` SceneDetail
Re-enqueues processing; existing detections are replaced only if the
retry succeeds.
### `GET /scenes/{id}/image?variant=normalized|annotated` → image file
### `GET /scenes/{id}/thumbnail` → image file
### `GET /scenes/{id}/video` → video file (V2, video scenes only; HTTP range supported where feasible so players can seek)
### `GET /scenes/{id}/frame?timestamp_ms=` → keyframe image (V2; the extracted frame nearest that timestamp)

Scene status lifecycle: `pending → processing → completed | failed`
(plus `skipped`). Poll `GET /scenes/{id}` while pending/processing
(the frontend polls every 2 s).

## Search

### `GET /search`
Query: `q`, `limit`, `offset`, `min_confidence`, `tag`, `from`, `to`.
```json
{ "query": "phone", "resolved_category": "cell phone", "supported": true,
  "items": [ { "scene": { "…SceneSummary…" },
               "detection": { "…Detection…" },
               "match_reason": "…" } ],
  "total": 1 }
```
`q` is resolved through the alias map to a COCO category. If the query
names a category the model cannot detect (e.g. "keys"), the response
has `"supported": false` and `"resolved_category": null` — the API
reports this honestly instead of guessing. `detection` may be `null`
for scene-level matches (title/note/tag).

**V2 free-text search:** `q` may be any description ("blue notebook",
"charger on a desk"). Each item gains `match_kind`
(`"category" | "semantic" | "open_vocab"`), a nullable `score`, and —
for video scenes — `timestamp_ms` pointing at the matching keyframe.
`semantic` hits come from CLIP embedding similarity (only when the
semantic model is installed and enabled): their `match_reason` says
"visually similar to …" and they are similarity rankings, **not**
detections — no box, no presence confirmation, and `score` is a cosine
similarity (roughly 0.1–0.35 for real matches), never a confidence
percentage. Category hits keep the exact v1 semantics above.

## Compare

### `POST /compare` — `{ "scene_a_id": "…", "scene_b_id": "…" }`
```json
{ "a": { "…SceneSummary…" }, "b": { "…SceneSummary…" },
  "rows": [ { "label": "book", "count_a": 2, "count_b": 1, "delta": -1,
              "state": "decreased",
              "avg_confidence_a": 0.71, "avg_confidence_b": 0.66 } ],
  "summary": "…", "caveat": "Category-level comparison only: …" }
```
Row `state`: `appeared | not_detected_in_b | increased | decreased |
unchanged`. Comparison is **category-count level only** — it does not
identify individual objects or claim movement, and `caveat` must be
shown to the user.

## Detections

### `PATCH /detections/{id}` — `{ "display_label"?, "is_hidden"? }` → Detection
Rename how a detection is displayed, or hide a false positive. The
original `class_label` is preserved; edits set `is_user_edited`.

## Insights

### `GET /insights/summary`
```json
{ "total_scenes": 0, "total_detections": 0, "scenes_this_week": 0,
  "top_categories": [ { "label": "book", "count": 3 } ],
  "recent_categories": [ { "label": "cup", "last_seen_at": "…" } ],
  "storage": { "total_bytes": 0, "library_bytes": 0,
               "thumbnails_bytes": 0, "annotated_bytes": 0,
               "models_bytes": 0, "backups_bytes": 0 },
  "pending_jobs": 0 }
```

## Settings

### `GET /settings`
```json
{ "confidence_threshold": 0.35, "inference_size": 416,
  "model_variant": "nano", "semantic_enabled": true, "theme": "light",
  "reduced_motion": false, "max_upload_mb": 25 }
```
### `PATCH /settings` — partial, validated → updated settings
`model_variant`: `"nano" | "tiny" | "small"` (V2 adds `small`;
switching may require installing that variant's weights).
`semantic_enabled` (V2, bool) turns free-text similarity search on/off
without uninstalling the semantic model. `inference_size` is a
multiple of 32.

## Backup & data control

### `POST /backup/export` → `{ "filename", "size_bytes", "created_at" }`
Creates an archive in `data/backups/`.
### `GET /backup/download/{filename}` → archive file
### `POST /backup/restore` (multipart `file`) → `{ "restored_scenes": n }`
Validates manifest, checksums, and paths; stages, then applies.
Invalid archives are rejected without modifying current data.
### `POST /storage/cleanup-cache` → `{ "removed_bytes": n }`
Removes cache and orphan thumbnails only — never library images.
### `DELETE /data/all` — body `{ "confirm": "DELETE" }` → `{ "deleted": true }`
Wipes scenes, files, and DB rows; settings are kept. The exact
confirmation string is required.

## Object shapes

**SceneSummary**
```json
{ "id": "uuid", "title": "Desk", "note": "", "tags": ["office"],
  "captured_at": "2026-12-26T10:00:00Z", "created_at": "…",
  "status": "completed", "detection_count": 4,
  "top_labels": ["book", "cup"], "width": 1920, "height": 1280,
  "provider_id": "yolox", "model_name": "YOLOX-Nano", "is_demo": false,
  "media_type": "image", "place_id": null, "place_name": null,
  "duration_ms": null, "frame_count": 0 }
```
V2 fields: `media_type` (`"image" | "video"`), `place_id`/`place_name`
(nullable), `duration_ms` (video only, else `null`), `frame_count`
(extracted keyframes; 0 for images).

**SceneDetail** = SceneSummary +
`{ "detections": [Detection], "processing_error_code": null,
   "inference_ms": 188 }`, plus for video scenes (V2)
`"frames": [{ "timestamp_ms": 0, "detection_count": 3 }, …]`.

**Detection**
```json
{ "id": "uuid", "scene_id": "uuid", "class_label": "cell phone",
  "display_label": "cell phone", "confidence": 0.72,
  "x1": 0.10, "y1": 0.20, "x2": 0.35, "y2": 0.60,
  "is_hidden": false, "is_user_edited": false,
  "frame_timestamp_ms": null, "source": "detector" }
```
V2 fields: `frame_timestamp_ms` (keyframe time for video detections,
`null` for photos) and `source` (`"detector" | "open_vocab"`).

## Places (V2)

### `GET /places` → `{ "items": [Place] }`
### `POST /places` — `{ "name", "icon"?, "color"? }` → `201` Place
Names are unique case-insensitively (`normalized_name`); a duplicate
name is rejected with a structured error rather than silently merged.
### `PATCH /places/{id}` — `{ "name"?, "icon"?, "color"? }` → Place
### `DELETE /places/{id}` → `{ "deleted": true }`
Scenes are **kept**; their `place_id` becomes `null`.
### `GET /places/{id}` → Place +
```json
{ "latest_scene": { "…SceneSummary…" },
  "presence": [ { "label": "book", "last_seen_at": "…",
                  "scene_count": 3, "total_detections": 5 } ],
  "changes": [ { "label": "cup", "kind": "appeared", "at": "…",
                 "scene_id": "uuid", "caveat": "…" } ],
  "suggestions": [ { "kind": "…", "label": "book",
                     "message": "…", "last_seen_at": "…" } ] }
```
**Place** = `{ "id", "name", "icon", "color", "scene_count",
"last_scene_at", "created_at" }` (`icon`/`color` nullable).
Change `kind`: `"appeared" | "not_detected_since" | "returned"` —
**category-level only**, every event carries a `caveat`, and
`not_detected_since` never means the item is gone. `latest_scene` may
be `null` for an empty place.

## Semantic model (V2)

### `GET /semantic/status`
```json
{ "state": "not_installed", "model_id": "clip-vit-base-patch32-quantized",
  "name": "CLIP ViT-B/32 (quantized ONNX)", "license": "MIT",
  "download_size_mb": 155.0, "detail": "…" }
```
`state`: `"ready" | "not_installed" | "error"`. Reading status never
downloads or loads the model.
### `POST /semantic/install`
Explicit user action: downloads the ~155 MB CLIP weights, verifies
every file against pinned SHA-256 hashes, stores them in
`data/models/`, and returns the status above. On failure: structured
error, no partial model is reported as ready. See
[`SEMANTIC_MODEL.md`](SEMANTIC_MODEL.md) for license evidence and
honest capability limits.

Example values above are illustrative shapes, not recorded data.
