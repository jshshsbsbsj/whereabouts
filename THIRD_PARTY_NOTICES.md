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
| YOLOX-Nano / YOLOX-Tiny ONNX weights (Megvii-BaseDetection) | Apache-2.0 | https://github.com/Megvii-BaseDetection/YOLOX (release `0.1.1rc0`) |

Weights are fetched only on explicit user action, verified (pinned
SHA-256 for Nano; size + ONNX-load check for Tiny), and stored in
`data/models/`. If WHEREABOUTS is ever distributed with weights bundled,
include the Apache-2.0 license text and upstream attribution with them.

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

## Data

- The YOLOX weights were pretrained by upstream on the COCO dataset; see
  upstream/COCO terms for dataset conditions. No COCO images are
  distributed with WHEREABOUTS.
- Demo images, if added under `assets/demo/`, must be original or
  permissively licensed with attribution recorded in
  `assets/demo/README.md`.

## Adding a dependency

New components must be permissively licensed (MIT/BSD/Apache-2.0/ISC/HPND
class); copyleft components are not accepted as defaults. Add a row here
(and to `MODEL_LICENSES.md` for vision components) in the same change.
