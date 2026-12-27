# WHEREABOUTS — Brand & Design System (Memory Atlas)

> **WHEREABOUTS**
> *Your world, remembered.*

A memory atlas for the things you love — and lose. Warm layered paper,
ink-navy panels, a red thread tying every memory to its place: contour
lines, polaroids held down with washi tape, rubber stamps
(FOUND / MOVED / LAST SEEN), serif display type, handwritten margin
notes. Playful. Premium. Personal.

System fonts only, zero remote assets — local-first and offline, always.

---

## 1. Identity

| Element | Value |
|---|---|
| Name | **WHEREABOUTS** (one word; serif caps in the wordmark) |
| Slogan | **Your world, remembered.** |
| Title treatment | Serif `WHEREABOUTS` in Ink Navy, slogan beneath in serif, hand-drawn Thread-Red underline that draws itself in |
| Voice | Warm, direct, a little playful. "Ask your world where things are." "Never wonder again." Never surveillance-y, never corporate. |

### The logo mark

A bold **Thread-Red location pin** (where) with a **Paper-Cream heart**
cut out of its body (the things you love) and a **red pupil dot**
glancing sideways inside the heart (the eye that saw it last).
Negative space keeps the silhouette readable at 16px.

Motion: pin drops in with a squash, heart beats gently, pupil glances
around every few seconds; hover = pin hops, heart beats faster, pupil
looks at you. All disabled under reduced motion.

**Assets**

| Asset | Path | Use |
|---|---|---|
| React component | `frontend/src/components/Logo.tsx` | In-app. `<Logo variant="lockup" size={52} tone="cream" />` on ink panels, `tone="ink"` (default) on paper; `variant="mark"` for symbol only. |
| Static SVG | `frontend/public/logo.svg` | README header, docs, splash (`/logo.svg`). Transparent background; heart is cream so it reads on paper and ink. |
| Favicon | `frontend/public/favicon.svg` | Cream paper tile + contour rings + tape + red pin. |
| PWA icons | `frontend/public/icons/icon-192.png`, `icon-512.png`, `icon-maskable-512.png`, `apple-touch-icon.png` (180) | Red pin on cream atlas paper. |
| Slogan constant | `WHEREABOUTS_SLOGAN` from `Logo.tsx` | Never hardcode a variant. |

**Don'ts:** don't recolor the pin (Thread Red is the brand), don't put
it in a circled stock badge, don't add emoji, don't stretch it, don't
place it on busy photography without a paper/ink backing. Clear space =
the pupil dot's diameter.

---

## 2. Color — Paper Cream / Ink Navy / Thread Red

Light theme, but **rich** light: layered warm paper (light pools,
contour rings, grain, vignette), paper-white cards, and Ink-Navy panels
for rhythm. Never flat beige, never dark glassmorphism.

### Tokens (defined in `frontend/src/styles/index.css`)

| Token | Value | Role |
|---|---|---|
| `--paper` | `#F7F1E3` | Page field |
| `--paper-bright` | `#FDF8EC` | Light pools, text on ink/red |
| `--paper-deep` / `--paper-shadow` | `#EFE3CB` / `#E7D9BC` | Recessed paper, tracks |
| `--surface` / `--surface-raised` | `#FFFDF7` / `#FFFFFF` | Card paper / polaroid white |
| `--surface-glass` | cream 86% | Paper bars (topbar, camera bar) |
| `--ink-navy` / `--ink-navy-deep` | `#132338` / `#0C1A2C` | Ink panels, headings, primary buttons |
| `--ink` / `--ink-soft` / `--ink-muted` | `#132338 / #33475F / #5D6F84` | Text primary / secondary / muted |
| `--thread` / `--thread-bright` / `--thread-dark` | `#D9231F / #E5322D / #B90F14` | Brand red: capture, found, stamps, thread |
| `--thread-soft` | red 9% | Red tints |
| `--atlas-blue` | `#1D4E79` | Secondary ink (links, detection boxes, MOVED) |
| `--kraft` / `--tape` | `#C9A86A` / tape tan 78% | Washi tape, tags, warm accents |
| `--sage` / `--sage-soft` | `#5F7A4E` / `#EEF2E2` | Quiet success / local-only |
| `--amber` / `--amber-soft` | `#9A6A12` / `#F7ECD2` | Warning |
| `--danger` / `--danger-soft` | `#B90F14` / red 10% | Error (same family as thread) |
| `--line` / `--line-strong` | `#E2D5BA` / `#CBB98F` | Paper borders, dashed stitching |
| `--grad-brand` | thread-bright → thread → thread-dark | Capture / accent buttons |
| `--grad-ink` | ink gradient | Rail, bottom nav, primary buttons, toasts, `.panel-ink` |
| `--grad-aurora` | navy → atlas-blue → thread → ember | Gradient text (sparing) |
| `--shadow-soft` / `--shadow-lift` | warm brown layered | Paper depth |
| `--shadow-thread` | red glow | Capture / found moments |
| `--ring-focus` | red ring | Focus |

Legacy aliases (kept working, prefer atlas names in new code):
`--porcelain(-deep)` = paper, `--bg(-0/1/2)` = paper scale,
`--accent` = thread, `--cyan(-bright/-dark)` = atlas-blue scale,
`--ice(-deep)` = pale blue tint, `--lime*` = sage scale,
`--violet*` = muted plum, `--muted`, `--border`, `--on-accent` = cream.
**Semantic rule:** `--ink` is dark text on paper; cream text belongs on
`--ink-navy` / `--thread` surfaces only. Never hardcode dark-glass
surfaces or white-on-cream text.

### Typography (system stack only — no downloads, ever)

- Display: `--font-display` (Iowan Old Style / Palatino / Georgia serif,
  Fraunces-like feel, tight tracking) — `.hero-title`, `.page-title`,
  `.section-title`, wordmark, slogan, card titles, stat values.
  Italic `<em>` inside a title = Thread Red.
- Interface: `--font` (system sans) — body, buttons, nav, labels.
- Hand: `--font-hand` ("Segoe Script" / "Bradley Hand" / cursive) —
  `.annotation`, margin notes, "found! tuesday". **Sparing**: one or two
  per screen, never body copy, never essential information alone.
- Mono: `--font-mono` — detection labels/confidences (`.chip-detect`,
  `.detection-box-label`, `.det-conf`): the "machine saw this" voice.
- Eyebrows: `.eyebrow` (pulsing red pin dot + dashed thread rule).

---

## 3. Atlas details (the signature layer)

- **Stamps** — `.stamp` (red), `.stamp-navy`, `.stamp-sage`; add
  `.stamp-in` / `.anim-stamp` to slam in rotated. FOUND = red,
  MOVED = navy, LAST SEEN = red. `mix-blend-mode: multiply` so they
  feel inked onto paper.
- **Washi tape** — `.tape` element (position it yourself) or built into
  `.scene-card::before`, `.dropzone::before`, `.modal::before`,
  `.rail-foot::before`.
- **Polaroids** — `.scene-card` is a taped polaroid: white frame,
  resting tilt (`--tilt` alternates in `.scene-grid`), straightens and
  lifts on hover. `.polaroid-tilt` does the same for any element.
- **Red thread** — `.thread-line` dashed divider; `.ambient-thread`
  route across the page top (marching dashes); slogan underline;
  `.annotation-underline` for hand notes.
- **Contours** — `.ambient-contours` rings behind the page,
  `.panel-ink::before`, status-tile corners, hero halo.
- **Ink panels** — `.panel-ink` for rhythm sections (navy + red glow +
  etched contours); text inside must be cream (`--paper-bright`,
  muted `#B9C7D8`).
- **Paper cards** — `.card` / `.paper-card` (warm gradient paper),
  `.glass` (translucent paper), `.panel-aurora` (ink-to-thread stitched
  border). Status tiles (`.status-tile`) get coloured atlas tabs:
  thread / ink / kraft / sage by position.

---

## 4. Motion — fast, springy, alive

Transform/opacity only (60fps on an i5/8GB iGPU); entrances ≤ ~650ms
with stagger; hover = lift + slight rotation with overshoot
(`--ease-spring`); press = quick squash. Signature moves: pin drop,
heart beat, stamp slam, thread draw/march, polaroid straighten,
nav-indicator glide, button shine sweep.

**Reduced motion is a kill switch, twice over:** OS
`prefers-reduced-motion` *and* the in-app setting
(`html[data-reduced-motion="true"]`) disable ambient drift, thread
march, staggers, stamps, tilts, and springs. Cover any new animation in
those blocks.

### Class contract for feature pages

Entrance (custom stagger via `style={{ '--i': 2 } as CSSProperties}`):
`.anim-rise` · `.anim-pop` · `.anim-fade` · `.anim-slide` ·
`.anim-stamp` · `.stagger > *` · `.delay-1…6`. Page blocks cascade via
`.main-inner > *`; `.scene-grid`, `.chip-row`, `.status-band`,
`.detection-list` children stagger automatically — don't double-animate.

Interaction / decoration: `.hover-lift` · `.pressable` ·
`.polaroid-tilt` · `.float-slow` · `.gradient-text` · `.stamp*` ·
`.tape` · `.annotation` / `.annotation-red` / `.annotation-underline` ·
`.hand` · `.thread-line` · `.panel-ink` · `.paper-card` · `.glass` ·
`.panel-aurora` · `.tabular`.

Components: `Logo` / `LogoMark` (§1); `AnimatedCounter`
(`components/AnimatedCounter.tsx`, counts up, snaps under reduced
motion).

### Shared primitives (names unchanged from V2)

`.btn` (`-primary` ink navy, `-accent` thread red, `-ghost` paper,
`-danger`, `-sm`, `-lg`) · `.chip` (`-lime` sage, `-violet`, `-amber`,
`-neutral`, `-detect`/`.detection-chip` ink tag + red dot) · `.card` /
`.card-pad` / `.card-hover` · `.status-pill` + variants · `.scene-grid`
/ `.scene-card*` (polaroid) · `.empty-state` (logo mark default) ·
`.alert-*` · `.skeleton` (paper shimmer) · `.modal*` / `.icon-btn` ·
`.toast*` (ink panel, red spine) · `.detection-overlay` /
`.detection-box*` (atlas-blue boxes, thread-red selection) ·
`.field*` / `.input` / `.textarea` / `.select` · `.eyebrow` /
`.hero-title` / `.page-title` / `.lede` / `.section-head` /
`.section-title` · overview/capture: `.hero`, `.search-prompt`
(ink-bordered pill, red focus), `.status-band` / `.status-tile`,
`.dropzone` (taped, dashed), `.preview-img` (polaroid frame),
`.stage-*`, `.detection-row`, `.view-toggle`.

Shell: `.shell`, `.ambient*`, `.rail*` (ink spine, cream lockup),
`.nav-link`, `.nav-indicator` (paper pill, red pin bar),
`.rail-capture` (thread red), `.topbar` (paper), `.local-pill`,
`.bottom-nav*` (floating ink, red Capture orb), `.wa-lockup` /
`.wa-wordmark` / `.wa-slogan` / `.wa-lockup-cream`.

---

## 5. Shell, splash, PWA

- **Rail:** ink-navy atlas spine — cream lockup, thread-red Capture,
  sliding paper nav indicator, taped local-only assurance card.
  Tablet = slim icon rail; phone = paper top bar (lockup + Local only
  pill) + floating ink bottom nav with raised red Capture orb.
- **Ambient:** contour rings breathing in two corners + dashed
  red-thread route marching across the top + paper grain.
- **Splash:** `index.html` — taped paper, pin drop, serif lockup,
  thread underline draw, handwritten "never wonder again".
- **PWA:** manifest name `WHEREABOUTS — Your world, remembered.`,
  theme/background `#F7F1E3`, service worker precaches shell + logo
  (never `/api`).

## 6. Accessibility & perf guardrails

- Ink Navy on Paper Cream ≈ 12.6:1; muted `#5D6F84` on cream ≈ 4.9:1;
  cream on Thread Red ≈ 4.6:1 (large/bold button text); cream on Ink
  Navy ≈ 12.6:1. Handwritten text is decorative reinforcement only.
- Focus: 2.5px thread-red outline + ring; skip link is a red pill.
- Touch targets ≥ 44px (coarse-pointer bumps on `.btn-sm`, chips).
- No webfonts, no remote images, no layout-property keyframes,
  backdrop blur only on static paper bars.
- Both reduced-motion switches must kill every animation (§4).
