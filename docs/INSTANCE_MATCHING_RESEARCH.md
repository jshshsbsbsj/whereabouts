# Research Note — Instance Matching ("Is this the same mug?")

**Status: research proposal. Not implemented.** WHEREABOUTS today
detects categories only and explicitly never claims two detections are
the same physical object. This note explores whether that could ever
change safely. (PRD research track 47.)

## Problem

The most natural user question is instance-level: "where is *my* blue
mug?", "did the charger move from the desk to the shelf?" Category
search answers a weaker question ("where was *a* cup last detected?")
and Compare is category-count only. Closing that gap is tempting — and
dangerous: a wrong "same item" claim is worse than no claim, because
users will trust it and stop looking elsewhere.

## Why it's hard

- **No identity signal in current detections.** A YOLOX box + label +
  confidence says "cup-like region", nothing about *which* cup.
  Appearance varies with viewpoint, lighting, occlusion, and the
  416×416 letterbox throws away fine detail.
- **Lookalikes are normal.** Homes contain near-identical objects
  (matching mugs, cables, books). Any matcher must say "can't tell"
  often — and mean it.
- **Small/occluded objects** are exactly where Nano detection is
  weakest; crops may be tiny, blurry, or partially wrong.
- **Ground truth is scarce.** Evaluating instance matching needs
  labeled same/different pairs across real scenes; synthetic tests
  flatter the method.

## Candidate approaches (to evaluate, not endorse)

1. **Detection-crop embeddings + similarity with abstention.**
   Embed each detection crop with a local image encoder (shared with
   the semantic-search research), compare crops across scenes, and
   surface *candidate* matches above a conservative threshold with an
   explicit "possible match — you decide" UX. User confirms/rejects;
   confirmations become user-asserted links, clearly distinguished
   from model guesses.
2. **User-defined items.** Let users name an item ("blue mug") and tag
   detections as that item manually; the system tracks *user-asserted*
   sightings ("you marked this as Blue Mug on <date>") without any
   model identity claim. Lowest risk, real value, no new model.
   Possibly the right first step regardless of (1).
3. **Classical feature matching** (e.g. ORB/SIFT-style keypoints via
   OpenCV) on crops: no download, CPU-cheap, but brittle under
   viewpoint/lighting change and weak on textureless objects. License
   check required per algorithm/implementation.
4. **Re-identification models** trained for instance retrieval:
   typically larger, dataset-license questions, and domain mismatch
   (products/people/vehicles ≠ household clutter). High bar.

## Non-negotiable guardrails if ever built

- **Language:** "possible match", "looks similar to the cup in
  <scene>", similarity score shown. Never "your mug is here", never
  "it moved". Movement claims additionally require temporal reasoning
  the product does not do.
- **Abstention is a feature:** below threshold or ambiguous (multiple
  similar candidates), the answer is "can't tell from these photos".
- **User confirmation** turns a guess into a user-asserted fact, and
  the UI keeps the two visually distinct forever.
- **Local-only, permissive licenses, CPU budget** — same gates as
  semantic search; embeddings/crops stay in `data/`, covered by
  backup/delete, documented in `PRIVACY.md`.
- **No people.** Instance matching must never be applied to the
  `person` category or become de-facto facial/body recognition.
  Exclude person detections from matching entirely.

## Evaluation plan (before any ship decision)

1. Build a small labeled set from demo scenes: same-item pairs,
   different-item-same-category pairs, hard lookalikes. Report
   precision at the chosen threshold and abstention rate — precision
   matters far more than recall; a matcher that rarely answers but is
   almost always right (and says so) beats an eager one.
2. Measure latency/RAM/index size on target-class hardware (i5-13th
   gen, 8 GB) with the existing queue; crops reuse stored images.
3. Copy test: show candidate-match UI to a few people and ask what
   they believe it claims. If they hear certainty, redesign.
4. Compare against the manual user-defined-items approach (2): if
   manual tagging delivers most of the value at none of the risk,
   ship that and keep model matching in research.

## Recommendation

Start with **user-defined items** (approach 2) if instance-level
tracking is prioritized: honest by construction, no new model, useful
immediately. Treat model-based candidate matching as a later,
evidence-gated experiment. Until then, the current rule stands:
**category ≠ identity**, everywhere, no exceptions.
