# WHEREABOUTS — Model Selection

Date: 2026-12-26 · Decision owner: project maintainer · Implemented in
`backend/app/vision/providers/yolox.py`

## Decision

**YOLOX (Megvii-BaseDetection), ONNX weights, run locally on CPU via
ONNX Runtime.** Default variant **YOLOX-Nano**; **YOLOX-Tiny** is
supported by the same adapter as an opt-in higher-accuracy variant.
Weights are downloaded only on explicit user action
(`POST /api/v1/model/install`), verified, and stored in `data/models/`.
Weights are **never committed** to this repository (`*.onnx` and `data/`
are git-ignored) and no image ever leaves the device for inference.

| Variant | File | Download size | Input | Published COCO mAP* | Role |
|---|---|---|---|---|---|
| YOLOX-Nano | `yolox_nano.onnx` | 3.5 MB (verified) | 416×416 | ~25.8 | Default: fastest, smallest |
| YOLOX-Tiny | `yolox_tiny.onnx` | ~20 MB | 416×416 | ~32.8 | Opt-in: better accuracy, slower |
| YOLOX-Small | `yolox_s.onnx` | ~36 MB | 640×640 | highest of the three (upstream) | Opt-in: most accurate, slowest |

\* mAP figures are the upstream YOLOX project's published COCO
val2017 numbers, not measurements by this project. Our own check is a
smoke test (below), not a benchmark.

Source (official release `0.1.1rc0`):
`https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_{nano,tiny}.onnx`

All three variants are SHA-256-pinned (verified against the
downloaded files on 2026-12-26): Nano
`c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d`,
Tiny `427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7`,
Small `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063`.
The installer also requires the download to exceed 1 MB **and** load
as a valid ONNX session before accepting it.

## Why YOLOX

- **License freedom.** YOLOX code and released weights are Apache-2.0,
  so WHEREABOUTS can be used, modified, and distributed (including
  commercially, later) without copyleft obligations. See
  `MODEL_LICENSES.md` (repo root).
- **CPU-first fit.** Nano is a 3.5 MB model at 416×416 input. On the
  build VM (4 vCPU) we measured ~1.2 s cold (load + first inference)
  and ~120–220 ms warm per image (median ~188 ms, n=5) on a 640×480
  photo. The target laptop (Windows 11, i5-13th gen, iGPU only, 8 GB
  RAM) should be comfortably in the same class; the model loads once
  and is reused by a single inference worker.
- **No cloud, no paid API, no telemetry.** ONNX Runtime (MIT) runs the
  weights entirely on-device, matching the local-first product rules.
- **80 COCO categories** cover the everyday-object scope of the
  product (book, cup, backpack, cell phone, chair, couch, …).
  Categories COCO does not contain (keys, wallet, …) are reported
  honestly as unsupported in search rather than guessed via aliases.
- **Provider abstraction.** `DetectionProvider`
  (`backend/app/vision/base.py`) isolates the model, so a future swap
  (newer detector, different weights) does not touch API, storage, or
  UI code. The deterministic fake provider exists for tests only and
  is never a silent fallback: a missing model surfaces as
  `not_installed` with an explicit install step.

## Rejected: Ultralytics YOLO

Ultralytics YOLO (v5/v8/v11 family) is technically strong, but its code
**and** pretrained weights are **AGPL-3.0** (with a paid Enterprise
license as the alternative). Shipping it as the default provider would
impose AGPL obligations on WHEREABOUTS distribution or require paid
licensing — both against the project's bootstrapped, no-spending,
keep-distribution-freedom constraints. It was therefore rejected as
the default provider despite its popularity. (Nothing here is legal
advice; the point is simply that Apache-2.0 YOLOX avoids the question.)

## Trade-offs and honest limits

- **Accuracy is modest, especially Nano.** ~25.8 published mAP means
  small, occluded, or unusual objects will sometimes be missed, and
  occasional false positives will occur. Mitigations: configurable
  confidence threshold (default 0.35), the Tiny variant, user-editable
  display labels / hide-detection, and UI copy that says "last
  *detected* in a saved scene" — never "your keys are here", never
  identity or movement claims. "Not detected" ≠ "gone".
- **Category ≠ identity.** Two "book" detections in two scenes may be
  different books. Comparison is category-count level only.
- **Fixed 80-class vocabulary.** No open-vocabulary detection; that
  would need a much larger model and is out of scope for a CPU-first,
  8 GB-laptop product.
- **416×416 letterbox** trades small-object detail for speed;
  `inference_size` is configurable (multiples of 32) for users who
  prefer accuracy over latency.

## Verification performed (2026-12-26)

Real inference with the downloaded Nano weights on a local COCO test
photo (640×480, two cats on a couch; test file not committed):

- `cat` 0.747, box (0.511, 0.070, 0.973, 0.795)
- `cat` 0.716, box (0.000, 0.102, 0.510, 0.842)
- `couch` 0.390 (plus a full-frame `bed` 0.555 — a plausible-surface
  false positive, exactly the kind of limit described above)
- Cold load + inference ~1,227 ms; warm median ~188 ms (n=5)
- Blank image → zero detections; missing weights →
  `not_installed` health + `ModelNotInstalledError`, no fabrication

Pre/post-processing follows the reference YOLOX demo: letterbox with
grey-114 padding, BGR, raw 0–255 float32 (no mean/std normalization),
stride 8/16/32 grid decode with `exp` box sizes, objectness × class
scoring, class-aware NMS at IoU 0.45, mapping back through the
letterbox ratio to normalized 0..1 coordinates.
