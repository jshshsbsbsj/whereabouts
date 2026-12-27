# Ethics — WHEREABOUTS

WHEREABOUTS exists to give you a memory of your own spaces without
giving anyone else a window into them. This document states the ethical
commitments built into the product, the responsibilities that remain
yours as the person holding the camera, and the boundaries the project
will not cross. It complements [`docs/PRIVACY.md`](docs/PRIVACY.md)
(what the software does with data), [`SECURITY.md`](SECURITY.md) (what
it defends against), and [`TERMS.md`](TERMS.md) (acceptable use).

## Commitments built into the product

### 1. No facial recognition. No person identification. Ever.

- The detector recognizes 80 everyday-object categories (COCO).
  "person" is a category label like "chair" — it carries no identity,
  and no face template, biometric identifier, or person profile is
  created, stored, or matched.
- The optional CLIP semantic model produces whole-scene similarity
  vectors for search ranking. It is never used to identify, track, or
  profile a person.
- Facial recognition, person re-identification, emotion inference,
  and demographic inference are **explicitly not planned** — not as
  features, not as plugins in the core, not behind a settings toggle.
  A contribution adding them will not be merged (see
  [`CONTRIBUTING.md`](CONTRIBUTING.md) ground rules).

### 2. Intentional capture, never surveillance

- WHEREABOUTS only knows about photos and videos **you chose to save**.
  There is no background, scheduled, continuous, or motion-triggered
  capture; the camera starts only when you click and stops when you
  close it.
- It is a memory aid for your own spaces and belongings — not a
  security camera, not a monitoring tool, and not a way to watch
  other people. See "Misuse boundaries" below.

### 3. Your data stays yours

- Local-first by architecture, not by policy promise: loopback-only
  servers, no account, no cloud, no telemetry, no analytics, no ads,
  no paid APIs. The only network traffic is model downloads you
  explicitly trigger.
- You can inspect, back up, export, and delete everything; deleting
  the `data/` folder deletes the library. There is no lock-in and no
  hostage data.
- EXIF (including GPS) is stripped from imported photos so your
  library doesn't quietly accumulate location metadata.

### 4. Honesty about what the AI can and cannot do

Accuracy honesty is an ethical commitment, not just UX copy:

- **Category ≠ identity.** WHEREABOUTS detects that *a* cup was in a
  scene. It does not know it was *your* cup, and it will never claim
  an item moved, that two detections are the same physical object, or
  that something is gone because it was not detected.
- **"Not detected" ≠ gone.** Small, occluded, unusual, or poorly lit
  objects are missed; false positives happen. The photo is always the
  evidence; the detection is a hint for where to look.
- **Similarity ≠ proof.** Free-text (CLIP) search ranks scenes that
  *look like* your words. A high similarity score does not confirm an
  item is present, and results are labelled "visually similar to …"
  for exactly this reason. Similarity scores are not probabilities
  and are never shown as "confidence %".
- **Small models, modest accuracy.** The default YOLOX-Nano is chosen
  for speed, size, and license freedom on an ordinary CPU laptop; its
  published COCO mAP (~25.8, upstream figure) is modest. Tiny and
  Small trade speed for accuracy. The UI and docs say this plainly
  instead of overselling.
- **No fabricated results.** A missing model reports `not_installed`;
  unsupported categories (keys, wallet — not in COCO) are reported as
  unsupported. The app would rather say "I don't know" than guess.
- **Bias and blind spots.** The models were trained by their upstream
  authors on datasets (COCO for YOLOX; web image–text pairs for CLIP)
  whose coverage is uneven: objects, homes, lighting, and contexts
  underrepresented in that data will be detected and ranked less
  reliably. CLIP-style models are also known to encode social biases
  from their training data. In WHEREABOUTS these models only rank and
  label *your own scenes for you* — but you should still expect
  uneven performance, verify against the photo, and never treat a
  label or ranking as an objective fact about a person or a place.

### 5. Respect for the machine and the planet

- CPU-first: the reference target is an ordinary laptop (i5, 8 GB
  RAM, integrated graphics). No GPU, no datacenter, no per-query
  cloud inference. Models load once and are reused; inference is
  measured in ~100 ms, not minutes.
- Small downloads (3.5 MB default model; the ~155 MB semantic model is
  optional), no always-on background process requirement, and no
  engagement mechanics designed to keep you capturing more than you
  need. The most sustainable photo is the one you didn't have to take
  twice — and the one that never got uploaded.

## Your responsibilities as the person capturing

The software cannot judge consent. You can.

- **Photograph only spaces you have the right to photograph.** Your
  home and belongings are yours to remember. Other people's homes,
  workspaces, desks, and belongings are not — ask first, and respect
  a no.
- **People in frame:** even though WHEREABOUTS never identifies
  anyone, a saved photo or video of a person is still personal data
  about them. Get consent before capturing people — especially
  children, guests, roommates, employees, tenants, and anyone in a
  private space — and delete scenes when someone asks you to.
- **Shared spaces:** in a shared home or workplace, agree on what's
  captured and who can open the library. Remember the app has no
  login: anyone with access to your unlocked machine can browse it,
  just like your photo folder.
- **Sensitive material:** documents, screens, medication, financial
  or medical items, and anything else visible in a scene become
  searchable and are included in backups. Capture deliberately, and
  treat backup files (unencrypted) accordingly.
- **Don't over-trust the memory.** A detection history is not proof
  of possession, presence, or absence — for insurance, disputes,
  accusations, or safety decisions, verify independently. Never use
  "the app didn't detect it" as evidence against another person.

## Misuse boundaries

WHEREABOUTS must not be used to:

- surveil, monitor, stalk, or track people — including partners,
  family members, roommates, tenants, employees, students, or
  customers — with or without their knowledge;
- build a searchable record of someone else's spaces, belongings, or
  habits without their informed consent;
- identify people, infer sensitive attributes about them, or make
  decisions about people based on detections or similarity rankings;
- circumvent the product's safeguards (e.g. exposing the
  unauthenticated backend to a network to watch a space remotely) for
  any of the above;
- present detections or similarity results as proof that an item or
  person was present, absent, moved, or taken.

These boundaries are also stated as acceptable-use terms in
[`TERMS.md`](TERMS.md). The project will not accept features,
documentation, or contributions whose purpose is to enable such use.

## If you find an ethical problem

If you believe the software, its documentation, or its defaults
violate anything in this document — an overclaiming label, a privacy
leak, a harmful default — please raise it. Non-sensitive concerns:
open a GitHub issue. Anything involving a security or privacy
vulnerability: follow the private reporting process in
[`SECURITY.md`](SECURITY.md). Never attach real photos, videos, or
backups to a report.
