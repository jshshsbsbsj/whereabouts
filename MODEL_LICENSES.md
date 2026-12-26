# WHEREABOUTS — Model & Vision Dependency Licenses

This file records the licenses of the detection model and the vision
runtime libraries WHEREABOUTS depends on. It is a summary for
convenience, not legal advice; the upstream license texts govern.

## Model weights (not committed to this repository)

| Item | Detail |
|---|---|
| Model | YOLOX-Nano / YOLOX-Tiny (Megvii-BaseDetection), ONNX format |
| Upstream | https://github.com/Megvii-BaseDetection/YOLOX |
| Release used | `0.1.1rc0` official release assets (`yolox_nano.onnx`, `yolox_tiny.onnx`) |
| License | **Apache License 2.0** (upstream code and released weights) |
| Training data | Pretrained by upstream on the COCO dataset; see upstream/COCO terms for dataset conditions |
| Distribution here | **Weights are never committed to git** (`*.onnx`, `data/` are git-ignored). They are downloaded from the official upstream release only on explicit user action, verified (pinned SHA-256 for Nano; size + ONNX-load check for Tiny), and stored locally in `data/models/`. |
| Nano SHA-256 | `c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d` |

Apache-2.0 permits use, modification, and redistribution (including
commercially) subject to its conditions, notably preserving copyright
and license notices and marking significant changes. If WHEREABOUTS is
ever distributed with weights bundled, include the Apache-2.0 license
text and upstream attribution with them.

## Explicitly not used

- **Ultralytics YOLO** code/weights (AGPL-3.0 / paid Enterprise):
  rejected as the default provider to keep WHEREABOUTS free of
  copyleft obligations and paid-license requirements. See
  `docs/MODEL_SELECTION.md`.
- No cloud vision APIs, no paid inference services, no telemetry SDKs.

## Vision runtime dependencies

| Dependency | Role | License |
|---|---|---|
| ONNX Runtime (`onnxruntime`) | CPU inference of the ONNX weights | MIT |
| OpenCV (`opencv-python-headless`) | Image resize / letterbox preprocessing | Apache-2.0 |
| Pillow | Image decode, annotation rendering | HPND (MIT-style) |
| NumPy | Tensor/array math, NMS, decoding | BSD-3-Clause |

Versions are pinned in `requirements.txt`. Each dependency's full
license text ships with its installed package metadata.

## WHEREABOUTS itself

WHEREABOUTS source is MIT-licensed (see `pyproject.toml`). Using the
Apache-2.0 YOLOX weights does not change the license of WHEREABOUTS
source code; the weights remain under their own Apache-2.0 terms as
described above.
