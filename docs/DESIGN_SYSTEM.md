# WHEREABOUTS — Design System ("Memory Observatory")

The visual language for a calm, trustworthy, local-first visual memory:
an observatory for your own spaces — porcelain surfaces, ice-blue and
cyan light, ink text, and a single signal-lime accent reserved for
"ready / detected" states. Editorial, precise, never gamified; the
user's photos are the color story, the chrome stays quiet.

Implementation: custom CSS design tokens (CSS custom properties), no
UI framework, no remote fonts/assets (system font stack), Lucide icons,
CSS transitions on `transform`/`opacity` only.

## Principles

1. **Evidence first.** Photos and detection overlays are the hero;
   chrome recedes. Boxes, labels, and confidence must read clearly over
   arbitrary photos (scrim/label chips, not bare text on image).
2. **Honest states.** Ready, processing, failed, unsupported, and empty
   each have a distinct, labeled treatment — color never carries the
   meaning alone (icon + text always).
3. **Calm motion.** Short, purposeful transitions; staggered box reveal
   only after real results; everything honors `prefers-reduced-motion`
   and the in-app reduced-motion setting.
4. **Accessible by default.** WCAG AA contrast targets, visible focus,
   keyboard parity for every pointer interaction (see
   `ACCESSIBILITY.md`).

## Color tokens

Semantic tokens (components reference tokens, never raw hex). Values
below are the design intent; the CSS source is the authority if they
drift — update this file in the same change.

| Token | Role | Intent |
|---|---|---|
| `--surface` | App background | Porcelain (warm off-white) |
| `--surface-raised` | Cards, panels, rail | Lighter porcelain / white |
| `--surface-sunken` | Wells, image backdrop | Pale ice |
| `--ink` | Primary text | Near-black blue-ink |
| `--ink-muted` | Secondary text | Slate ink (AA on surfaces) |
| `--accent` | Links, primary actions, focus | Cyan/ice-blue, dark enough for AA text |
| `--accent-soft` | Selected rows, highlights | Pale ice-blue wash |
| `--ready` | Model ready, detection success | Signal lime (fills/badges, paired with ink text + icon) |
| `--warning` | Degraded states (e.g. low confidence) | Amber, with icon + text |
| `--danger` | Errors, destructive actions | Red, with icon + text |
| `--border` | Hairlines, dividers | Cool grey-blue |

Rules: signal-lime is **reserved** for ready/detected semantics — not
decoration. Detection box colors come from a small categorical palette
with sufficient contrast over photos, always paired with a label chip.
Theme setting exists (`theme: "light"` today); tokens are structured
so a dark theme is a token swap, not a redesign.

## Typography

- System font stack only (no webfont downloads — privacy + offline).
- Editorial scale: large, tight display headings for Overview/section
  titles; comfortable 1rem body; small caps/letter-spaced labels for
  metadata (dates, categories, confidence).
- Numerals (counts, confidence, storage) use tabular figures where the
  platform font supports them, so tables don't jitter.

## Layout

- Left rail navigation (Overview / Capture / Memories / Compare /
  Insights / Settings) with icon + label; collapses to a compact bar
  on narrow screens. Content column has a readable max width; scene
  detail uses image + detection-list two-column layout that stacks on
  small screens.
- Consistent spacing scale (4 px base), generous whitespace around
  imagery, hairline borders instead of heavy shadows; elevation is
  subtle and reserved for overlays/menus.
- Responsive down to phone widths; detection overlays map to the
  rendered image **content box** at every size (never the container),
  so boxes stay glued to objects under letterboxing.

## Components

- **Scene card:** thumbnail, title, date, status chip, top-label chips,
  detection count. Status chips: pending/processing (animated only if
  motion allowed), completed, failed, skipped — icon + text.
- **Detection overlay:** box + label chip (label + confidence);
  selected/focused box emphasized, others de-emphasized; hidden
  detections shown muted in the list, omitted or ghosted on image per
  detail-view toggle.
- **Detection list:** rows are buttons/list items reachable by keyboard;
  focus and selection sync with the overlay both ways.
- **Search:** prominent input with resolved-category hint ("phone →
  cell phone"), filter controls (confidence, tag, dates), match-reason
  text on results, explicit unsupported-category panel.
- **Compare table:** category rows with A/B counts, delta, state chip,
  average confidences; caveat banner always visible with results.
- **States:** skeleton loaders (no fake content), empty states with a
  single clear next action, error panels with structured message +
  retry, model-state banner (not installed / loading / ready / error).
- **Forms:** labeled inputs, inline validation messages tied to fields,
  destructive actions require explicit confirmation (delete scene;
  type `DELETE` for wipe-all).
- **Toasts/status:** polite announcements for async completion
  (processing finished, backup exported); never the only record of an
  error.

## Motion

- Transitions: `transform`/`opacity`, ~120–240 ms, ease-out; staggered
  detection-box reveal (small per-box delay) after real results load.
- No motion that implies fake progress: processing indicators reflect
  actual job status polling.
- `prefers-reduced-motion: reduce` **or** the in-app setting disables
  stagger/entrance animation and non-essential transitions.

## Iconography & imagery

Lucide icons (ISC), consistent stroke weight, always with text labels
in navigation and primary actions. No stock photography in the product
UI; demo/screenshot imagery must be real captures (see
`assets/demo/README.md`).
