# Research Note — Semantic Search for WHEREABOUTS

**Status: research proposal. Not implemented.** Nothing in this document
is a shipped feature or a promise. It exists so a future decision is
made with eyes open. (PRD research track 46.)

## Problem

Today search resolves a query to one of the 80 COCO categories (plus
aliases) or reports it unsupported. Users will naturally ask things the
category system cannot answer:

- "the messy desk photo", "scenes that look like my office"
- "red bag", "the shelf with plants" (attributes / combinations)
- "keys" — a category COCO doesn't contain

Tags, titles, and notes cover some of this if the user annotates
diligently, but the point of a visual memory is recall without
bookkeeping.

## Candidate approach: local image embeddings

Compute a compact embedding vector per scene image (and possibly per
detection crop) with a small vision encoder running locally on CPU via
ONNX Runtime — the same runtime already used for YOLOX. Store vectors
in SQLite (or a sidecar file), and answer text queries either by
embedding the query text with a paired text encoder (CLIP-style
dual encoder) or by similarity to a reference scene ("more like this").

Design constraints inherited from the product (non-negotiable):

- **Local-only, CPU-first.** Must run acceptably on the target laptop
  (Windows 11, i5-13th gen, iGPU, 8 GB RAM) alongside YOLOX. Model
  download explicit and checksum-verified; weights never committed.
- **Permissive license.** Code *and* weights MIT/BSD/Apache-2.0 class.
  This is the same filter that rejected Ultralytics YOLO; it will
  reject several popular embedding models whose weights carry
  restrictive or ambiguous terms. License verification is step one,
  before any quality evaluation.
- **Honest results.** Similarity is not detection. Results must be
  labeled "visually similar scenes", with scores shown as similarity,
  never as "found your keys". Semantic search must not become a back
  door for identity claims ("the same mug") — that is the separate,
  harder problem in `INSTANCE_MATCHING_RESEARCH.md`.
- **No silent fallback.** If the embedding model isn't installed,
  semantic search is visibly unavailable; category search keeps
  working.

## What to evaluate

1. **Model candidates:** small CLIP-family or image-only encoders
   exportable to ONNX with permissive weights; record size, input
   resolution, embedding dimension, license evidence.
2. **Cost:** download size, RAM at inference, per-image latency on the
   target-class CPU (measure; compare against YOLOX-Nano's ~188 ms
   warm median on the build VM as a reference point, not a target
   claim), index size per 1k scenes.
3. **Quality:** a small, honest eval set of the maintainer's own demo
   scenes with hand-written queries ("desk with laptop", "couch",
   "kitchen counter"); report top-k hits qualitatively. No cherry-
   picked marketing numbers; if it doesn't beat tags+categories on
   realistic queries, don't ship it.
4. **Indexing:** brute-force cosine over SQLite-stored float vectors is
   likely fine at personal-library scale (thousands of scenes); only
   consider ANN indexes if measurements demand it. Embedding
   computation joins the existing bounded processing queue as a second
   job type, or runs lazily/backfills in background with progress.
5. **Privacy:** embeddings are derived from private photos and can leak
   information about them; they live in `data/` under the same rules
   as images, are included in backup/delete semantics, and are never
   uploaded. Document this in `PRIVACY.md` if shipped.
6. **UX:** separate, clearly labeled mode ("Similar scenes" /
   "Describe it") beside category search, so users always know which
   kind of answer they're getting. Unsupported-category messaging
   updates to offer semantic search as an alternative — without
   implying it detects the object.

## Risks

- **Overclaiming by vibe:** similarity results *feel* like
  understanding. Copy discipline and score transparency are the
  mitigation; user testing should check what people believe a result
  means.
- **Bias/quality variance:** embedding models inherit dataset biases;
  attribute queries ("red bag") may underperform. Evaluate, disclose.
- **Scope creep:** text encoders invite open-vocabulary detection
  claims. Detection remains YOLOX categories unless separately
  researched and gated.
- **Maintenance:** another model, another download, another migration.
  Worth it only if evals show clear user value over tags+categories.

## Decision gate

Ship only if: (a) a permissively licensed model fits the CPU/RAM/size
budget measured on target-class hardware, (b) the honest eval shows
materially better recall than the current search on realistic queries,
and (c) UX copy passes the honesty rules in `UX_FLOWS.md`. Otherwise
keep category search + tags and revisit later.
