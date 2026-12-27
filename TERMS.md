# Terms of Use — WHEREABOUTS

These terms govern your use of the WHEREABOUTS software. They
**supplement, and do not replace,** the open-source license under which
the source code is provided. If anything here conflicts with that
license regarding your rights in the source code, the license governs
those rights; these terms govern acceptable use of the software as a
product.

This document is written in plain language for a free, local-first,
single-maintainer open-source project. It is not legal advice.

## 1. License

- WHEREABOUTS source code is licensed under the **MIT License** — see
  [`LICENSE`](LICENSE). Copyright © 2026 Yassin Ayman Said. The MIT
  License grants you broad rights to use, copy, modify, merge,
  publish, distribute, sublicense, and/or sell copies of the software,
  subject to preserving the copyright and permission notices.
- Model weights are **not** part of this repository and are not
  licensed by the MIT License above. They are downloaded separately,
  only at your explicit request, under their own terms (summary in
  §5; full record in [`MODEL_LICENSES.md`](MODEL_LICENSES.md)).
- Third-party dependencies remain under their own licenses; see
  [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## 2. What WHEREABOUTS is

WHEREABOUTS is a local-first visual-memory application that runs on
your own computer. It has no hosted service, no account system, and no
cloud component operated by the maintainer. There is nothing to
subscribe to and no service-level commitment of any kind. The
maintainer does not receive, process, or have access to your photos,
videos, detections, embeddings, or any other data you store with the
software — it never leaves your machine except through downloads you
initiate from third-party hosts (model weights, packages) and actions
you take outside the app (e.g. sharing a backup file yourself).

## 3. Acceptable use

You may use WHEREABOUTS for lawful personal (and, subject to the
licenses in §1/§5, commercial) purposes, in particular remembering
your own spaces and belongings. You agree **not** to use WHEREABOUTS
to:

1. surveil, monitor, stalk, or track any person, or build a
   searchable record of another person's spaces, belongings, or
   habits without their informed consent;
2. photograph or record spaces or people you do not have the right to
   photograph or record, or retain such material after consent is
   withdrawn;
3. identify people or infer sensitive attributes about them
   (WHEREABOUTS provides no facial recognition or person
   identification; do not bolt such use onto its outputs);
4. present detections, change-feed entries, or similarity rankings as
   proof that an item or person was present, absent, moved, or taken;
5. rely on WHEREABOUTS as a security camera, safety device, medical
   device, or inventory system of record;
6. expose the unauthenticated local backend to a network in a way
   that endangers other people's data, or use the software to access
   data you are not entitled to access;
7. violate applicable law, including privacy, recording-consent,
   workplace-monitoring, and data-protection law in your jurisdiction.

The ethical reasoning behind these boundaries is in
[`ETHICS.md`](ETHICS.md). Responsibility for consent, lawful capture,
and lawful use rests with you, the operator.

## 4. Your data and your responsibilities

- Your library lives in a local `data/` directory under your control.
  You are responsible for securing your machine and OS account
  (password, screen lock, disk encryption), for backups, and for the
  consequences of sharing backup archives — which are **unencrypted**
  and contain your full database and media.
- WHEREABOUTS has **no authentication** and binds to `127.0.0.1` only
  by design. If you reconfigure it to be reachable over a network,
  you do so at your own risk; anyone who can reach it can view and
  delete the library. Network-exposed deployment is unsupported.
- Original photo files are normalized on import (EXIF stripped, long
  edge capped at 1920 px) and originals are not retained
  byte-for-byte. Keep originals elsewhere if you need them.

## 5. Model and dependency licenses (summary)

| Component | License | How you get it |
|---|---|---|
| WHEREABOUTS source | MIT ([`LICENSE`](LICENSE)) | This repository |
| YOLOX-Nano / Tiny / Small weights (Megvii-BaseDetection) | Apache License 2.0 | Explicit download from the official GitHub release; never bundled |
| CLIP ViT-B/32 quantized ONNX weights (OpenAI; ONNX conversion by Xenova) | MIT | Optional explicit download from Hugging Face (pinned revision); never bundled |
| ONNX Runtime | MIT | Pinned dependency |
| OpenCV (`opencv-python-headless`) | Apache License 2.0 | Pinned dependency |
| Pillow | HPND (MIT-style) | Pinned dependency |
| NumPy | BSD-3-Clause | Pinned dependency |
| Other Python/JS dependencies | As recorded in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) | Pinned dependencies |

Apache-2.0 and MIT both permit use, modification, and redistribution
(including commercially) subject to their notice conditions. If you
redistribute WHEREABOUTS **with model weights bundled**, you must
include the weights' license texts and upstream attributions. The
upstream license texts govern; this table is a summary, not legal
advice. Full details: [`MODEL_LICENSES.md`](MODEL_LICENSES.md).

## 6. No warranty

WHEREABOUTS is provided **"AS IS"**, without warranty of any kind,
express or implied, including but not limited to the warranties of
merchantability, fitness for a particular purpose, and
noninfringement — as stated in the MIT License. In particular, and
without limiting the foregoing:

- Detection and similarity results are best-effort outputs of small
  machine-learning models. They may be wrong, incomplete, or
  misleading. "Not detected" does not mean "not there"; a similarity
  match does not prove presence. Always verify against the photo.
- No guarantee is made that the software is error-free, that data
  will not be lost or corrupted, or that any feature (including
  roadmap items such as a native phone app) will be delivered.
- Performance figures in the documentation are measurements on
  specific hardware, not promises about yours.

## 7. Limitation of liability

In no event shall the authors or copyright holders be liable for any
claim, damages, or other liability, whether in an action of contract,
tort, or otherwise, arising from, out of, or in connection with the
software or the use or other dealings in the software — as stated in
the MIT License. This includes loss of data, loss of or damage to
property, and consequences of decisions made in reliance on
detections, rankings, or change-feed entries. Back up your `data/`
directory; the maintainer cannot recover it for you.

## 8. Changes

These terms may be updated as the project evolves; the version in the
repository at the time you obtain the software applies to that copy.
Material changes will be noted in [`CHANGELOG.md`](CHANGELOG.md).
Continued use after an update constitutes acceptance of the updated
terms for that updated copy. The MIT License rights in copies you
already hold are not revoked by changes to this document.

## 9. Contact

Questions about these terms: open a GitHub issue on this repository.
Security or privacy vulnerabilities: report privately per
[`SECURITY.md`](SECURITY.md) — never attach real photos, videos,
backups, or database files.
