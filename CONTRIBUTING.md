# Contributing to WHEREABOUTS

Thanks for helping build a private, local-first visual memory. This guide
covers setup, the rules that keep the product honest, and how changes are
reviewed.

## Ground rules (non-negotiable)

These come from the product definition. A change that breaks one will not
be merged, however polished it is:

1. **Local-first.** No cloud services, accounts, telemetry, analytics,
   crash reporters, remote fonts/assets, or paid APIs. The only network
   request the app makes is the explicit, user-triggered model download.
2. **No facial recognition, no surveillance.** Capture is always
   intentional and user-initiated. Camera starts on click only and stops
   on close/unmount.
3. **Honest AI.** Category ≠ identity. Never claim an item moved, that two
   detections are the same physical object, or that something is gone
   because it was not detected. UI copy says "last *detected* in a saved
   scene". Unsupported categories are reported as unsupported, not
   guessed.
4. **No fabricated data.** No mock detections, invented metrics, or
   placeholder results in production paths. The deterministic fake
   provider is for tests only, env-gated, and never a silent fallback:
   a missing model surfaces as `not_installed`.
5. **Weights are never committed.** `*.onnx` and `data/` are git-ignored.
   Model downloads are checksum-verified (Nano) or size + ONNX-load
   checked (Tiny).
6. **License freedom.** New dependencies and models must be permissively
   licensed (MIT/BSD/Apache-2.0/ISC/HPND class). Copyleft (GPL/AGPL)
   components — including model weights — are not accepted as defaults.
   Record every new dependency in `THIRD_PARTY_NOTICES.md` (and
   `MODEL_LICENSES.md` for vision components).
7. **CPU-first.** The reference machine is a Windows 11 laptop, i5-13th
   gen, integrated graphics, 8 GB RAM. Features must work there; GPU may
   accelerate but never be required.
8. **Bind localhost.** Servers listen on `127.0.0.1` only; CORS is limited
   to the local frontend origins.

## Development setup

Prerequisites: Python 3.11+, Node.js 20+ with npm, git.

```bash
git clone <your-fork-url> whereabouts
cd whereabouts

# Backend
python -m venv .venv            # Windows: py -m venv .venv
source .venv/bin/activate       # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt

# Frontend
cd frontend && npm install && cd ..
```

Run it (one command, or the two-terminal fallback in `README.md`):

```bash
python scripts/start.py
# then open http://127.0.0.1:5173
```

Install the real model for manual testing (explicit download, 3.5 MB):

```bash
python scripts/download_model.py
```

For backend tests you do **not** need the model: tests use the fake
provider. Never point tests at your real `data/` directory — use a
temporary data dir (`WHEREABOUTS_DATA_DIR`).

## Running tests and checks

```bash
# Backend
python -m pytest

# Frontend
cd frontend
npm test
npm run typecheck
npm run build
```

All of the above should pass before you open a pull request. Add tests
for behavior you change: backend logic in `backend/tests/`, frontend
components/logic alongside the source with Vitest.

## Code conventions

- **Backend:** Python 3.11+, FastAPI + Pydantic v2, SQLAlchemy 2.
  Follow the module contracts in `docs/CONTRACTS.md` (frozen API shapes:
  normalized 0..1 boxes, UTC ISO-8601 timestamps, no absolute paths in
  API responses, structured errors `{"error": {"code", "message"}}`).
  Use `pathlib` everywhere; guard every file path against traversal
  (`safe_join`). Writes are staged then atomically moved.
- **Frontend:** React 19 + TypeScript + Vite, React Router, TanStack
  Query, Lucide icons, custom CSS design tokens (see
  `docs/DESIGN_SYSTEM.md`). No remote assets. Respect
  `prefers-reduced-motion` and the in-app reduced-motion setting.
  Keep detection overlays mapped to the rendered image content box.
- **Copy:** follow the copy rules in `docs/UX_FLOWS.md`. When in doubt,
  under-claim.
- **Dependencies:** pin versions (`requirements.txt`, `package.json` /
  lockfile). Justify new dependencies in the PR description and update
  the notices files.
- **Docs:** user-visible behavior changes update the relevant doc in
  `docs/` in the same PR. Performance claims require a measurement you
  actually ran, with machine and method stated — otherwise don't claim.

## Pull requests

1. Branch from `main`; keep PRs focused on one change.
2. Describe what changed, why, and how you verified it (tests run,
   manual steps). Screenshots for UI changes are welcome — real captures
   only.
3. Note any new dependency, license, network behavior, or data-format
   change explicitly.
4. Database schema changes need a versioned migration step and a note in
   `docs/ARCHITECTURE.md`.
5. API changes update `docs/API.md` and `docs/CONTRACTS.md` together.

## Reporting bugs

Include: OS and versions (Python, Node), how you started the app, model
variant and state (`GET /api/v1/model/status`), exact steps, expected vs.
actual behavior, and relevant backend log lines. **Never attach photos
from your real library** — reproduce with a demo or synthetic image (see
`assets/demo/README.md`) and redact anything personal.

Security issues (e.g. path traversal, accidental network exposure):
report privately to the maintainer rather than in a public issue, and do
not include exploit details beyond what's needed to reproduce locally.

## License of contributions

By contributing, you agree your contributions are licensed under the
project's MIT License (see `LICENSE`).
