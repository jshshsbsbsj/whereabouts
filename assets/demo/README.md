# Demo Assets

This folder holds demo images used for walkthroughs
(`docs/DEMO_SCRIPT.md`), screenshots (`docs/screenshots/`), tests, and
bug-report reproduction — **never** photos from anyone's real library.

## Rules for adding demo images

1. **Rights:** only images you created yourself, or images under a
   permissive license (e.g. CC0 / CC BY) with attribution recorded in
   the table below. No scraped, stock-watermarked, or "found on the
   internet" images. No images of identifiable people without their
   consent; prefer object scenes (desk, shelf, kitchen counter).
2. **Privacy:** strip EXIF (especially GPS) before committing — the app
   strips EXIF on import, but files committed here are raw. Check for
   readable documents, screens, addresses, or reflections.
3. **Usefulness:** choose scenes with COCO-category objects WHEREABOUTS
   can actually detect (book, cup, laptop, cell phone, chair, couch,
   backpack, bottle, keyboard, mouse, plant…). A "before/after" pair
   of the same space with a few objects changed is ideal for the
   Compare demo.
4. **Size:** keep files reasonably small (long edge ≤1920 px, JPEG
   quality ~80) so the repo stays light. Model weights and real user
   data never belong here (`*.onnx` and `data/` are git-ignored).
5. **Honesty:** demo scenes imported into the app are labeled as demo
   (`is_demo`). Screenshots must be real captures of the running app
   using these or your own scenes — no mockups presented as the
   product.

## Contents

_No demo images committed yet. Add rows as images land:_

| File | Description | Source / license | Attribution |
|---|---|---|---|
| _(none yet)_ | | | |

Suggested starter set:

- `desk-before.jpg` / `desk-after.jpg` — same desk, a few objects
  added/removed (Capture → Search → Compare demo).
- `shelf.jpg` — bookshelf with books/plant (search + insights demo).
- `kitchen-counter.jpg` — cup, bottle, bowl (category variety).

## Using demo images

Import them through the Capture page like any photo, or follow
`docs/DEMO_SCRIPT.md`. For a clean demo on a machine with a real
library, run the backend with a throwaway data directory
(`WHEREABOUTS_DATA_DIR`) so private scenes are never on screen.
