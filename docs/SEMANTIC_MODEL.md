# Semantic Model — CLIP ViT-B/32 Quantized ONNX (V2 A1)

**Decision:** natural-language search is powered by a CLIP-style dual
encoder (image + text embeddings), not a true open-vocabulary
detector. A detector was evaluated first and rejected on measured
CPU cost (below). Implemented in `backend/app/vision/semantic.py`;
weights download only on explicit action
(`scripts/download_semantic_model.py` or `POST /semantic/install`),
land in `data/models/` (gitignored), and are never committed.

## Chosen model

| | |
|---|---|
| Model | OpenAI CLIP ViT-B/32, dynamically quantized ONNX, separate vision/text graphs |
| `model_id` | `clip-vit-base-patch32-quantized` |
| Embedding | 512-d float32, L2-normalized (cosine = dot product); 2 KB per stored vector |
| Image input | 224×224 (resize shortest edge, center crop, CLIP mean/std) |
| Text input | CLIP BPE, 77-token context, pure-Python tokenizer in `semantic.py` (no new deps) |
| Download | 155.0 MB total: vision 89.1 MB + text 64.5 MB + `vocab.json` 0.9 MB + `merges.txt` 0.5 MB |
| Source | Pinned revision `6b7c5237…` of `Xenova/clip-vit-base-patch32` (ONNX conversion of `openai/clip-vit-base-patch32`), every file SHA-256-pinned in code |
| License | **MIT** (code and weights) |

### License evidence (checked 2026-12-26)

- OpenAI CLIP repository license is MIT:
  <https://github.com/openai/CLIP/blob/master/LICENSE>
- The ONNX conversion used here declares `license: mit` and
  `base_model: openai/clip-vit-base-patch32` in its model card:
  <https://huggingface.co/Xenova/clip-vit-base-patch32>
- No AGPL / non-commercial terms anywhere in the chain. (Contrast
  Ultralytics YOLO-World, rejected below.)

### Measured on this VM (4 vCPU, shared/contended — treat as upper bound)

| Metric | Measured |
|---|---|
| Cold load (both sessions + tokenizer) | ~1.2–2.2 s |
| `embed_image` warm | median ~190–230 ms (range 108–415 ms under parallel load) |
| `embed_text` warm (short query) | median ~15–50 ms |
| Peak RSS (embedder process incl. numpy/Pillow) | ~327 MB |

That fits the target laptop class (i5, 8 GB) alongside YOLOX: ingest
adds ~0.2 s per scene (plus ~0.2 s per detection crop if crops are
embedded), and a search query adds one text embedding (~tens of ms)
plus a brute-force dot product over stored vectors.

### Smoke test (real weights, real photo)

Photo: cat + dog sample image (HF `mishig/sample_images`,
`cat-dog-music.png`). Cosine similarity of image embedding vs text:

| Query | Cosine |
|---|---|
| "a cat and a dog playing music" | **0.351** |
| "a cat" | 0.244 |
| "a dog" | 0.242 |
| "a blue notebook" | 0.205 |
| "charger" | 0.196 |
| "an airplane" | 0.195 |

Correct ordering with a clear margin for the true caption. Note the
absolute scale: CLIP cosines live roughly in 0.1–0.35 for real
matches — they are **not** probabilities and must never be shown as
"confidence %". Rank results; if a floor is needed, tune it on real
scenes (a starting floor around 0.18–0.20 is plausible, not
validated).

## What it can and cannot do (honest limits)

Can:

- Rank whole scenes and detection crops by visual similarity to a
  free-text description ("blue notebook", "charger on a desk",
  "messy shelf") — including concepts outside COCO's 80 categories.
- Power "more like this scene" via image-vs-image cosine.

Cannot:

- **Detect or localize.** No boxes, no presence confirmation. A high
  score means "looks like the description", never "your charger is
  here". UI/API wording must say "visually similar to …"
  (`match_kind: 'semantic'` in the API).
- **Identify instances.** Category/similarity ≠ same physical object.
- **Count, read text reliably, or do fine attribute logic**
  ("the notebook *without* stickers", "second drawer"). CLIP is
  weak at negation, counting, and small-object detail — a small
  charger in a wide room shot may score below a large unrelated
  object. Embedding detection crops (not just whole scenes) helps.
- Queries truncate at 77 BPE tokens (~50–60 English words).

Quantization note: dynamic int8 quantization is what makes this
155 MB / ~0.2 s instead of ~606 MB fp32. Scores above are from the
quantized graphs actually shipped.

## Alternatives evaluated and rejected

| Candidate | License | Size (quantized ONNX) | Verdict |
|---|---|---|---|
| **OWL-ViT base-patch32** (true open-vocab detector) | Apache-2.0 (Google) | 155.4 MB single graph | **Downloaded and run here: 7.5–8.3 s/image** at its native 768×768 on this VM (cold load 4.3–6.2 s), top score for "a cat" on the cat/dog photo only 0.108. Fails the <~3 s/image bar by ~3×; fp32 is 612 MB. Also cannot be indexed — queries are unknown at ingest, so every search would re-run it over every scene. Rejected. |
| Grounding DINO tiny | Apache-2.0 | 203.8 MB quantized (718.8 MB fp32) | Over the ~200 MB budget before tokenizer; Swin + BERT + decoder at ~800 px is heavier than OWL-ViT on CPU. Not downloaded; rejected on size + architecture cost. |
| OWLv2 base | Apache-2.0 | larger than OWL-ViT (patch16) | Strictly heavier than the already-too-slow OWL-ViT. Rejected. |
| YOLO-World | Ultralytics implementation AGPL-3.0; upstream weights/text-encoder story unclear | — | License fails the permissive filter; dynamic text queries also don't fit a static ONNX graph cleanly. Rejected. |
| SigLIP base-patch16-224 | Apache-2.0 (Google) | 99.5 MB vision + 111.5 MB text = 211 MB quantized | Over budget, patch16@224 = 4× the vision tokens of ViT-B/32 (slower), SentencePiece tokenizer is harder to implement dependency-free. CLIP B/32 wins on size/speed/simplicity. Rejected. |
| MobileCLIP (Apple) | Apple sample-code style terms, not clearly MIT/Apache for weights | small | License ambiguity fails the filter. Rejected. |
| CLIP ViT-B/32 fp32 / fp16 | MIT | 606 MB / 304 MB combined | Same model, 2–4× the download and slower CPU inference for a modest quality gain. Quantized chosen. |

Revisit a true detector only if a permissively licensed model
measures <~3 s/image on target-class CPU (e.g. a future small
OWL/YOLO-World-style export with clean licensing) — and even then as
a complement to, not replacement for, indexed embeddings.

## Interface (for coordinator integration)

```python
from app.vision.semantic import SemanticEmbedder, MODEL_ID, EMBEDDING_DIM

embedder = SemanticEmbedder(paths)   # DataPaths | data root | models dir | None
embedder.health()   # {"state": "ready"|"not_installed"|"error",
                    #  "model_id", "name", "license",
                    #  "download_size_mb": 155.0, "detail"}
                    #  — exactly the GET /semantic/status shape
embedder.install()  # explicit download + SHA-256 verify -> health dict
                    # raises ProviderError on download/verify failure
embedder.embed_image(pil_image)  # -> np.ndarray float32 (512,), L2-normalized
embedder.embed_text("blue notebook")  # -> same; ValueError on empty text
embedder.embed_texts([...])      # -> (n, 512) batch variant
```

- Lazy + thread-safe load; `health()` never downloads or loads.
- Missing weights: `health()` → `not_installed`, embedding raises
  `ModelNotInstalledError` (from `app.vision.base`). No fake results.
- Store vectors as float32 little-endian BLOBs
  (`vec.astype('<f4').tobytes()`, 2048 bytes) with `model_id` so a
  future model swap can invalidate/re-embed. Cosine = `float(a @ b)`.
- There is deliberately **no** `providers/open_vocab.py`: no
  open-vocabulary detector met the size/latency/license bar, and
  shipping one that takes ~8 s/image would be dishonest UX.

## Privacy

Embeddings are derived from private photos and can leak information
about them. They live in `data/` under the same rules as images,
must be covered by backup/delete semantics, and are never uploaded.
Inference is fully local; the only network use is the explicit,
checksum-verified model download.
