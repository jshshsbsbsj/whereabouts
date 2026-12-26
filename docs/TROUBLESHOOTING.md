# WHEREABOUTS — Troubleshooting

Start with the two health checks; they localize most problems:

- Backend: open <http://127.0.0.1:8000/api/v1/health> — expect
  `"status": "ok"` plus database/storage/model states.
- Model: open <http://127.0.0.1:8000/api/v1/model/status>.

If the backend URL doesn't load at all, the backend isn't running (see
"Servers won't start"). If it loads but the app at
<http://127.0.0.1:5173> doesn't, the frontend isn't running.

## Servers won't start

**`python: command not found` / wrong Python**
Use `py` on Windows or `python3` on macOS/Linux. WHEREABOUTS needs
Python 3.11+. Check with `py --version` / `python3 --version`.

**PowerShell: "running scripts is disabled" when activating the venv**
Allow it for the current terminal only:
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then
`.venv\Scripts\Activate.ps1` again. Or skip activation and call
`.venv\Scripts\python.exe` / `.venv\Scripts\uvicorn.exe` directly.

**`ModuleNotFoundError` (fastapi, onnxruntime, …)**
Dependencies aren't installed in the active environment. Activate the
venv (prompt shows `(.venv)`) and run `pip install -r requirements.txt`
from the repo root.

**Port already in use (8000 or 5173)**
Another WHEREABOUTS instance (or another app) is using the port. Close
the other terminal/process, or find it: Windows
`netstat -ano | findstr :8000`, macOS/Linux `lsof -i :8000`. Don't just
change ports casually: the Vite proxy and CORS allowlist assume
5173 → 8000.

**`npm` errors / frontend won't start**
Confirm Node 20+ (`node --version`), then in `frontend/` run
`npm install` again. If `node_modules` looks corrupted, delete it and
re-run `npm install` (your data in `../data/` is unaffected).

**One-command start fails**
`python scripts/start.py` is a convenience wrapper. Fall back to the
manual two-terminal commands in `README.md` — they show each server's
errors separately, which is easier to diagnose.

## Model problems

**Model state is `not_installed`**
Expected on first run: weights are never bundled. Click **Install
model** in the app or run `python scripts/download_model.py`. The app
remains usable for browsing; detection is unavailable until installed.
It will never invent detections in the meantime.

**Install fails (`model_download_failed`, 503)**
The download needs internet access to GitHub release assets. Check your
connection, firewall, and any proxy, then retry. A partial/corrupt file
is rejected (Nano: pinned SHA-256 mismatch; Tiny: size/ONNX-load check)
rather than used. If you downloaded `yolox_nano.onnx` manually from the
official release, placing it in `data/models/` also works.

**Model state is `error` after install**
The weights file may be truncated or for the wrong variant. Delete
`data/models/*.onnx` and install again. Also confirm the variant in
Settings matches what you installed (`nano` vs `tiny`).

**Detection is slow**
First inference after startup includes model load (~1.2 s cold on the
4-CPU build VM; warm median ~188 ms there). Sustained slowness: lower
`inference_size` in Settings (416 is the default), prefer Nano over
Tiny, and close other heavy apps — inference is CPU-bound by design and
runs one image at a time through a bounded queue.

## Capture & import problems

**Camera doesn't start / permission denied**
Camera starts only on your click and needs browser permission for
`http://127.0.0.1:5173`. Check the browser's site-permission settings.
Importing a file instead always works.

**Upload rejected (413 / 415 / 422)**
413: file over the size limit (25 MB default; see Settings).
415: format not JPEG/PNG/WebP (HEIC from iPhones is a common culprit —
export/convert to JPEG first). 422: file is corrupt or not really an
image, or exceeds 40 MP.

**Scene stuck in `pending`/`processing`**
Check `/api/v1/health`: if the model is `not_installed`/`error`, fix
that first, then use **Retry** on the scene. The queue holds at most 8
pending jobs; a burst of imports drains one at a time. Restarting the
backend is safe — job rows are persisted — then retry the scene.

**Scene `failed`**
The scene detail shows a processing error code. Common causes: model
missing/corrupt, or an image that decoded at upload but fails during
processing. Fix the cause and retry; retry replaces detections only on
success, so previous results are never lost to a failed retry.

## Detection quality

**Missing objects / false positives**
Expected to a degree: YOLOX-Nano is a 3.5 MB model with modest published
accuracy (~25.8 COCO mAP). Try: better light, closer/frontal photos,
lower confidence threshold in Settings (default 0.35) to catch more (at
the cost of more false positives), raise it to suppress noise, increase
`inference_size`, or switch to YOLOX-Tiny. Rename or hide wrong
detections in the scene detail.

**"Unsupported category" in search (keys, wallet, …)**
Correct behavior: the model knows the 80 COCO categories only. Search
reports unsupported terms honestly instead of guessing. Workaround: tag
scenes yourself ("keys on desk") and search by tag/text.

**Compare says something "appeared" / "not detected"**
That's category-count language, not object tracking. "Not detected in
B" can mean missed by the model, occluded, or out of frame — not
necessarily gone. See the caveat in the Compare view and
`UX_FLOWS.md`.

## Data problems

**Where is my data? Can I move it?**
In `data/` at the repo root (or `WHEREABOUTS_DATA_DIR`). Stop the
backend, move/copy the whole folder, restart. Back up by copying the
folder or using in-app export.

**Backup restore rejected**
Restore validates manifest, checksums, and paths before touching
current data. A rejected archive is corrupt, truncated, or not a
WHEREABOUTS backup — re-export from the source and retry. Your current
library is unchanged by a failed restore.

**Storage growing / disk full**
Check Insights for per-folder usage. `POST /storage/cleanup-cache` (or
the Settings action) removes cache + orphan thumbnails only. Library
images are normalized (≤1920 px), but a large history still adds up;
delete scenes you no longer need or move `data/` to a bigger disk.

**I deleted `data/`**
That deletes the entire library (database + images + model). Restore
from a backup archive/folder copy if you have one; reinstall the model
with the install button/script. There is no cloud copy to recover from
— by design.

## Still stuck?

Collect: OS, Python/Node versions, how you started the app,
`/api/v1/health` and `/api/v1/model/status` output, exact steps, and
backend terminal errors. Never attach photos from your real library to
a bug report — reproduce with a demo image (see `assets/demo/README.md`).
