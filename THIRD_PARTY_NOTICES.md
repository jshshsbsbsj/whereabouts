# Third-Party Notices

WHEREABOUTS is MIT-licensed (see `LICENSE`). It depends on the
third-party components below, each under its own license. This file is a
summary for convenience, not legal advice; the upstream license texts
govern. Model-specific detail is in `MODEL_LICENSES.md`.

Versions are pinned in `requirements.txt` / `requirements-dev.txt`
(backend) and `frontend/package.json` + `frontend/package-lock.json`
(frontend). Each installed package ships its full license text in its
package metadata.

## Model weights (downloaded separately, never committed)

| Component | License | Source |
|---|---|---|
| YOLOX-Nano / YOLOX-Tiny / YOLOX-Small ONNX weights (Megvii-BaseDetection) | Apache-2.0 | https://github.com/Megvii-BaseDetection/YOLOX (release `0.1.1rc0`) |
| CLIP ViT-B/32 quantized ONNX weights (OpenAI CLIP; ONNX conversion by Xenova) | MIT | https://github.com/openai/CLIP · https://huggingface.co/Xenova/clip-vit-base-patch32 (pinned revision) |

Weights are fetched only on explicit user action, verified against
pinned SHA-256 checksums (all YOLOX variants and every CLIP file),
and stored in `data/models/`. If WHEREABOUTS is ever distributed with
weights bundled, include the Apache-2.0 (YOLOX) and MIT (CLIP)
license texts and upstream attribution with them. See
`MODEL_LICENSES.md` for hashes and detail.

**Not used:** Ultralytics YOLO code/weights (AGPL-3.0 / paid Enterprise)
— rejected as the default provider; see `docs/MODEL_SELECTION.md`.

## Backend runtime dependencies

| Component | Role | License |
|---|---|---|
| FastAPI | HTTP API framework | MIT |
| Uvicorn | ASGI server | BSD-3-Clause |
| SQLAlchemy | ORM / SQLite access | MIT |
| Pydantic | Data validation | MIT |
| python-multipart | Multipart upload parsing | Apache-2.0 |
| ONNX Runtime (`onnxruntime`) | CPU inference of ONNX weights | MIT |
| OpenCV (`opencv-python-headless`) | Image resize / letterbox preprocessing | Apache-2.0 |
| Pillow | Image decode, annotation rendering | HPND (MIT-style) |
| NumPy | Tensor/array math, NMS, decoding | BSD-3-Clause |
| SQLite (via Python stdlib) | Embedded database | Public domain |
| Python | Runtime / standard library | PSF License |

Transitive dependencies (e.g. Starlette, AnyIO, typing helpers) are
installed per the pinned requirements and carry their own permissive
licenses in their package metadata.

## Frontend runtime dependencies

| Component | Role | License |
|---|---|---|
| React / React DOM | UI library | MIT |
| React Router (`react-router-dom`) | Routing | MIT |
| TanStack Query (`@tanstack/react-query`) | Server-state fetching/caching | MIT |
| Lucide (`lucide-react`) | Icons | ISC |

## Development / build / test dependencies

| Component | Role | License |
|---|---|---|
| Vite + `@vitejs/plugin-react` | Dev server / bundler | MIT |
| TypeScript | Type checking | Apache-2.0 |
| Vitest | Frontend tests | MIT |
| Testing Library (`@testing-library/react`, `jest-dom`) | Component tests | MIT |
| jsdom | DOM test environment | MIT |
| pytest | Backend tests | MIT |
| httpx | HTTP client for tests | BSD-3-Clause |

Transitive development-only dependencies worth disclosing explicitly
(installed via the frontend toolchain, never shipped in the app):
`lightningcss` (MPL-2.0, via Vite) and `lru-cache` (BlueOak-1.0.0).
They are build/test-time only; the MPL-2.0 file-level copyleft applies
to lightningcss's own files, which WHEREABOUTS does not modify or
redistribute.

## External tools (not bundled)

| Tool | Role | License |
|---|---|---|
| ffmpeg / ffprobe | Video keyframe extraction (optional; photos work without it) | LGPL-2.1-or-later for the core libraries; many distributed builds enable GPL components and are therefore GPL-licensed as a whole — check your build |

ffmpeg is **not bundled** with WHEREABOUTS and is never downloaded by
it: if present on the user's PATH, WHEREABOUTS invokes it as a
separate external process. Its license obligations rest with the
build the user installed.

## Data

- The YOLOX weights were pretrained by upstream on the COCO dataset; see
  upstream/COCO terms for dataset conditions.
- The screenshots under `docs/screenshots/` are demo captures of the
  app; some contain a COCO val2017 test image (`000000039769`, two
  cats) that was used as a demonstration scene during development.
  That image is part of those captures only — it is not part of the
  software distribution, and no dataset images are bundled with or
  required by WHEREABOUTS itself.
- Demo images, if added under `assets/demo/`, must be original or
  permissively licensed with attribution recorded in
  `assets/demo/README.md`.

## Adding a dependency

New components must be permissively licensed (MIT/BSD/Apache-2.0/ISC/HPND
class); copyleft components are not accepted as defaults. Add a row here
(and to `MODEL_LICENSES.md` for vision components) in the same change.
