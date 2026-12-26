# WHEREABOUTS — Accessibility

Goal: WHEREABOUTS is fully usable with keyboard, screen reader, zoom,
and reduced motion — because a memory aid must not itself be hard to
use. Target: **WCAG 2.2 AA** for the web UI. This document is the
commitment and the checklist; report violations as bugs.

## Commitments

### Keyboard
- Every interactive element is reachable and operable by keyboard, in a
  logical order, with a visible focus indicator (accent focus ring,
  never `outline: none` without replacement).
- Detection list rows are focusable/activatable; focusing or selecting
  a row highlights the corresponding box on the image, and overlay
  boxes are not the only way to reach a detection.
- No keyboard traps (menus/dialogs trap focus correctly and release on
  `Esc`); skip-to-content link for the rail navigation.
- Camera capture flow is operable without a pointer, including
  stopping the camera.

### Screen readers & semantics
- Semantic landmarks (`nav`, `main`, headings in order), labeled form
  controls, and descriptive link/button text ("Delete scene 'Desk —
  Monday'", not "Delete").
- Images have meaningful `alt` text (scene title/date/detection
  summary); decorative imagery is hidden from assistive tech.
  Detection overlays are decorative duplicates of the accessible
  detection list — the list is the source of truth.
- Async status (`pending → processing → completed/failed`, model
  install, backup export) is announced via polite live regions;
  errors use assertive announcements plus persistent on-screen text.
- Status, confidence, and compare states are conveyed in text, never
  by color alone (icon + label chips everywhere).

### Visual
- Text and essential UI meet WCAG AA contrast (4.5:1 body text, 3:1
  large text / UI components) against porcelain/ice surfaces; signal
  lime is used for fills/badges with ink text, not as small text on
  white.
- Layout survives 200% zoom and narrow (phone-width) viewports without
  horizontal scrolling or clipped controls; detection boxes stay
  aligned to the image content box at every size.
- Touch/pointer targets are at least ~40 px where practical; no
  hover-only actions.

### Motion
- `prefers-reduced-motion: reduce` disables staggered box reveal,
  entrance animations, and non-essential transitions; an in-app
  reduced-motion setting (Settings) does the same regardless of OS
  preference. No flashing content; processing indicators are calm.

### Forms & errors
- Labels are programmatically associated; validation errors are tied
  to fields (`aria-describedby`), summarized, and move focus
  appropriately. Destructive confirmations (delete scene, type
  `DELETE` to wipe) are fully keyboard/screen-reader operable.

## Known limitations (honest list)

- Detection itself is visual: the accessible representation is the
  detection list (label + confidence + scene context). Box *positions*
  are not described spatially beyond list order; richer spatial
  descriptions are a possible future improvement.
- Camera capture depends on browser/OS camera permission UX, which is
  outside the app's control; file import is the always-available path.
- Contrast of detection boxes over arbitrary user photos can't be
  guaranteed by palette alone; label chips with scrims mitigate this,
  and the list view remains authoritative.

## Testing checklist (per release / UI change)

- [ ] Keyboard-only pass: capture/import, search, open scene, traverse
      detections, compare, settings, delete — no traps, focus visible.
- [ ] Screen-reader smoke test (NVDA/JAWS or VoiceOver): landmarks,
      headings, live-region announcements for processing completion,
      form labels/errors.
- [ ] 200% zoom + narrow viewport: no overlap/clipping; overlays
      aligned.
- [ ] Reduced motion (OS setting and in-app toggle): no stagger or
      entrance animation.
- [ ] Contrast spot-check of new token/component combinations (AA).
- [ ] Automated checks where available (e.g. axe in frontend tests)
      pass; automated tools complement, never replace, the manual pass.

## Reporting

File accessibility issues like bugs: page/flow, assistive tech +
browser, steps, expected vs. actual. They are prioritized as defects,
not enhancements.
