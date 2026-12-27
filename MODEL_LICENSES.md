# WHEREABOUTS — Model & Vision Dependency Licenses

This file records the licenses of the detection model and the vision
runtime libraries WHEREABOUTS depends on. It is a summary for
convenience, not legal advice; the upstream license texts govern.

## Model weights (not committed to this repository)

| Item | Detail |
|---|---|
| Model | YOLOX-Nano / YOLOX-Tiny / YOLOX-Small (Megvii-BaseDetection), ONNX format |
| Upstream | https://github.com/Megvii-BaseDetection/YOLOX |
| Release used | `0.1.1rc0` official release assets (`yolox_nano.onnx`, `yolox_tiny.onnx`, `yolox_s.onnx`) |
| License | **Apache License 2.0** (upstream code and released weights, all three variants) |
| Training data | Pretrained by upstream on the COCO dataset; see upstream/COCO terms for dataset conditions |
| Distribution here | **Weights are never committed to git** (`*.onnx`, `data/` are git-ignored). They are downloaded from the official upstream release only on explicit user action, verified (pinned SHA-256 for Nano, Tiny, and Small), and stored locally in `data/models/`. |
| Nano SHA-256 | `c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d` |
| Tiny SHA-256 | `427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7` |
| Small SHA-256 | `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063` |

Apache-2.0 permits use, modification, and redistribution (including
commercially) subject to its conditions, notably preserving copyright
and license notices and marking significant changes. If WHEREABOUTS is
ever distributed with weights bundled, include the Apache-2.0 license
text and upstream attribution with them.

## Semantic model weights (V2, optional, not committed)

| Item | Detail |
|---|---|
| Model | OpenAI CLIP ViT-B/32, dynamically quantized ONNX (separate vision/text graphs), `model_id: clip-vit-base-patch32-quantized` |
| Upstream | https://github.com/openai/CLIP (model); ONNX conversion: `Xenova/clip-vit-base-patch32` on Hugging Face, pinned revision |
| License | **MIT** (code and weights). Evidence: OpenAI CLIP repo `LICENSE` is MIT; the conversion's model card declares `license: mit` and `base_model: openai/clip-vit-base-patch32`. Checked 2026-12-26; full notes in `docs/SEMANTIC_MODEL.md`. |
| Download | ~155.0 MB total (vision 89.1 MB + text 64.5 MB + tokenizer files), only on explicit user action (`POST /semantic/install` or `scripts/download_semantic_model.py`), every file SHA-256-pinned in code, stored in `data/models/`, never committed. |
| Role | Free-text similarity search embeddings only — not detection, no boxes, no identity claims. |

MIT permits use, modification, and redistribution (including
commercially) subject to preserving the copyright and permission
notices. If WHEREABOUTS is ever distributed with these weights bundled,
include the MIT license text and OpenAI attribution with them.

## Explicitly not used

- **Ultralytics YOLO / YOLO-World** code/weights (AGPL-3.0 / paid
  Enterprise): rejected to keep WHEREABOUTS free of copyleft
  obligations and paid-license requirements. See
  `docs/MODEL_SELECTION.md` and `docs/SEMANTIC_MODEL.md` (which also
  records why OWL-ViT/Grounding DINO/SigLIP/MobileCLIP were rejected
  for the semantic role — measured CPU cost, size, or license clarity).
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
Apache-2.0 YOLOX weights or the MIT CLIP weights does not change the
license of WHEREABOUTS source code; each set of weights remains under
its own terms as described above.
