# WHEREABOUTS — UX Flows

Product: local-first visual memory. The user intentionally captures or
imports photos of everyday spaces; the app detects object categories
locally, keeps a searchable scene history with evidence highlighting,
offers category-level comparison, and gives full delete/backup/settings
control.

Navigation (left rail, collapses on narrow screens):
**Overview · Capture · Memories · Compare · Insights · Settings**

## Copy rules (apply everywhere)

These are product requirements, not style preferences:

- Say **"last detected in a saved scene"** — never "your X is here".
- **Category ≠ identity:** never claim two detections are the same
  physical object, that an item moved, or that it was taken/returned.
- **"Not detected" ≠ gone:** absence language is always detection
  language ("not detected in this scene"), never existence language.
- **Unsupported means unsupported:** categories outside the 80 COCO
  classes (keys, wallet, …) get an explicit unsupported message with
  alternatives (tags/text search), never a guessed alias.
- **Confidence is a probability:** show it plainly; don't round it into
  certainty ("detected with 72% confidence", not "found!").
- **No fabricated states:** missing model, failed processing, and empty
  results are shown as themselves, with a next action — never filled
  with placeholder detections or sample data presented as real.
  (Demo scenes, if present, are labeled `is_demo`.)

## Flow 1 — First run

1. User opens `http://127.0.0.1:5173`. Overview loads even with no
   model and no scenes: empty state explains what WHEREABOUTS does and
   that everything stays on this device.
2. Model banner: state `not_installed` → **Install model** button with
   size (3.5 MB), source (official YOLOX release), and license
   (Apache-2.0) stated before the click — the app's only download.
3. Install progress → `ready` (signal-lime ready accent). On failure:
   structured error, retry action, app still browsable.
4. Primary call to action: **Capture your first scene**.

Success criteria: user understands local-only + explicit download
before anything leaves the machine; no dead ends.

## Flow 2 — Capture / import

1. **Capture** page: choose camera or file import.
   - Camera starts only on click (browser permission prompt), preview
     with capture/retake; tracks stop on close, retake-cancel, or
     leaving the page.
   - Import accepts JPEG/PNG/WebP ≤25 MB / ≤40 MP; invalid files get a
     specific error (too large / unsupported format / undecodable),
     not a generic failure.
2. Optional title, note, comma-separated tags; captured-at defaults to
   now and is editable.
3. Submit → scene created `pending`; UI polls status every 2 s through
   `processing` with a skeleton/progress state (no fake boxes).
4. `completed` → navigate to (or offer) the scene detail with real
   detections. `failed` → error code in plain language + **Retry**.
   Queue-full is an explicit message, not a hang.

## Flow 3 — Memories & scene detail (evidence)

1. **Memories**: paginated grid/list with thumbnails, title, date,
   status, top labels, detection count. Filter by text, tag, status;
   sort recent/oldest. Empty states distinguish "no scenes yet" from
   "no matches for this filter".
2. **Detail** (`/memories/:id`, optional `?detection=<id>` highlight):
   normalized image with detection overlays mapped to the rendered
   image content box; staggered box reveal after results load
   (disabled with reduced motion).
3. Detection list beside/below the image: label, confidence; fully
   keyboard-accessible; selecting/focusing a row highlights its box and
   vice versa. Hidden detections are visually distinguished and can be
   unhidden.
4. Correct the model: rename display label, hide false positive
   (original class label preserved). Edit title/note/tags. Retry
   processing (replaces detections only on success). Delete scene
   (confirmation; explains files + records are removed).

## Flow 4 — Search ("where did I last see…?")

1. Search box (Overview + Memories): query resolves via aliases
   ("phone" → `cell phone`); the resolved category is shown so the
   interpretation is transparent.
2. Filters: minimum confidence, tag, date range. Debounced input;
   results paginated.
3. Each result: scene thumbnail, date, match reason, and the matching
   detection; opening it deep-links to the detail with that detection
   highlighted. Framing copy: "last detected in a saved scene on
   <date>".
4. Unsupported query ("keys"): explicit message — the model detects 80
   everyday categories and keys isn't one — plus suggestions (search
   tags/notes, browse recent scenes). Never a silent empty result.

## Flow 5 — Compare two scenes

1. **Compare**: pick scene A and scene B (searchable pickers with
   thumbnails/dates). Same-scene selection is prevented or called out.
2. Results table per category: counts in A/B, delta, state
   (`appeared`, `not detected in B`, `increased`, `decreased`,
   `unchanged`), average confidences; plain-language summary.
3. The category-level caveat is **always visible** with results:
   counts of categories, not tracked objects; "not detected" may mean
   missed/occluded/out of frame.
4. Rows link back to each scene's evidence view.

## Flow 6 — Insights

Totals (scenes, detections, this week), top categories, recently seen
categories with last-detected dates, storage breakdown, pending jobs.
Every number is computed from local data; empty library shows an
inviting empty state, not zeros dressed as data. Category entries link
into search.

## Flow 7 — Settings & data control

- Detection: confidence threshold (default 0.35, explained in plain
  language), inference size, model variant Nano/Tiny (with size and
  accuracy trade-off; installing the other variant is explicit).
- Appearance/accessibility: theme, reduced-motion toggle (in addition
  to honoring `prefers-reduced-motion`).
- Data: storage usage, backup export (download archive), backup
  restore (validate-then-apply; failure leaves data untouched), cache
  cleanup (cache/orphans only), delete all data (type `DELETE` to
  confirm; settings kept).
- About/privacy summary with link-level detail: local-only, model
  license, data folder location.

## Cross-cutting states

Every list/detail view defines: loading (skeleton), empty, error
(structured message + retry), and offline-backend (backend unreachable
→ "start the backend" guidance, not a blank screen). Status changes
(`pending → processing → completed/failed`) are announced politely to
assistive tech. See [`ACCESSIBILITY.md`](ACCESSIBILITY.md) and
[`DESIGN_SYSTEM.md`](DESIGN_SYSTEM.md).
