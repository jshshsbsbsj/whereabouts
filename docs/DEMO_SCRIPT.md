# WHEREABOUTS — Demo Script

A guided walkthrough for showing WHEREABOUTS to someone (or verifying a
fresh install end-to-end). Target length: ~5 minutes. Everything shown
is real: real photos, real local detection, no staged results.

## Before you start

- [ ] App running (`python scripts/start.py`, or the two-terminal
      fallback in `README.md`); open <http://127.0.0.1:5173>.
- [ ] Model installed (Overview/health shows model `ready`). If you
      want to demo first-run honestly, leave it uninstalled and do
      Step 1 live — it downloads 3.5 MB.
- [ ] Two or three demo photos ready: e.g. a desk scene and the same
      desk rearranged, plus one different room. Use your own photos or
      permissively licensed demo images (see `assets/demo/README.md`).
      Pick scenes with COCO-friendly objects: book, cup, laptop,
      cell phone, chair, backpack, bottle, keyboard, mouse.
- [ ] If demoing on a machine with a real library, consider a throwaway
      data dir (`WHEREABOUTS_DATA_DIR`) so private scenes aren't on
      screen.

## The script

### 0. The pitch (30 seconds)
> "WHEREABOUTS is a private visual memory. I photograph my spaces, it
> detects objects locally on this machine — no cloud, no account — and
> later I can search where I last saw something, with the photo as
> evidence. It detects categories, not individual items, and it's
> honest about that."

### 1. First run & model install (if not installed)
Show the `not_installed` state: the app opens, nothing is faked. Click
**Install model**. Point out: this 3.5 MB download from the official
YOLOX release is the only network request the app ever makes; weights
are checksum-verified and stored locally.

### 2. Capture a scene
Go to **Capture**. Import (or photograph) the desk photo. Add a title
("Desk — Monday"), a tag ("office"). Submit and narrate the status:
`pending → processing → completed`, typically well under a second of
inference once warm (~188 ms median measured on the build VM; your
machine may vary — say what you observe, not a promise).

### 3. Evidence view
Open the scene in **Memories**. Boxes overlay the photo; click/tab
through the detection list and watch each box highlight. Note the
confidence scores — probabilities, not certainties. If there's a false
positive, don't hide it: rename or hide it live and explain that
correcting the model is a first-class feature. Mention EXIF stripping
and that the stored copy is normalized (≤1920 px).

### 4. Capture the "after" scene
Import the rearranged-desk photo ("Desk — Friday"). Maybe remove the
cup, add a backpack. Wait for completion.

### 5. Search — the payoff
Search **"backpack"** (or "phone" to show alias resolution to
`cell phone`). Open the result: it lands on the scene with the
detection highlighted — *"last detected in a saved scene"*, with the
date. Then search **"keys"** and show the honest "unsupported category"
response: COCO has no keys, so WHEREABOUTS says so instead of guessing.

### 6. Compare
In **Compare**, pick the two desk scenes. Walk the rows: what
`appeared`, what's `not_detected_in_b`, counts and average confidences.
Read the caveat out loud: category-level only — it doesn't know it's
the *same* book, and "not detected" doesn't mean gone. This honesty is
a feature; land it.

### 7. Insights & control
**Insights**: totals, top categories, storage usage — all computed
locally. **Settings**: confidence threshold, Nano/Tiny variant,
reduced motion, backup export, cache cleanup, delete-all with typed
confirmation. Emphasize: one `data/` folder holds everything; delete
it and it's gone; there is no server copy.

### 8. Close
> "Local-first, honest about its limits, and yours: MIT-licensed code,
> Apache-2.0 model, your data in one folder on your machine."

## If something goes wrong live

- Model not ready → install step (Step 1); browse/search still work.
- A detection misses → that's the honest-limits talking point; lower
  the threshold or retry with a closer photo. Never claim it "usually
  works perfectly."
- Slow first inference → cold model load; subsequent captures are warm.
- See `TROUBLESHOOTING.md` for the rest.

## Recording a demo

Use real captures only (no mockups presented as the app). Save
screenshots to `docs/screenshots/` and reference them from `README.md`.
Scrub personal details: use demo scenes, not your real library, and
check titles/tags/notes before publishing.
