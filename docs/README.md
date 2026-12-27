# WHEREABOUTS — Documentation

**Your world, remembered.** Start with the [project README](../README.md)
for the tour and quickstart; this index maps everything else.

## For users

| Doc | What it covers |
|---|---|
| [FAQ.md](FAQ.md) | Common questions, honest answers (phone use, accuracy, privacy, models) |
| [V2_GUIDE.md](V2_GUIDE.md) | Plain-language user guide: word search, video, places, PWA |
| [PRIVACY.md](PRIVACY.md) | What is stored, where, and what leaves the device (almost nothing) |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Common problems and fixes |
| [DEMO_SCRIPT.md](DEMO_SCRIPT.md) | Guided demo walkthrough |
| [ACCESSIBILITY.md](ACCESSIBILITY.md) | Accessibility commitments and checks |

## Policies & project

| Doc | What it covers |
|---|---|
| [../SECURITY.md](../SECURITY.md) | Threat model, trust boundaries, network/storage surface, responsible disclosure |
| [../ETHICS.md](../ETHICS.md) | No facial recognition, consent, accuracy honesty, misuse boundaries |
| [../TERMS.md](../TERMS.md) | Acceptable use, no warranty, liability, model-license summary |
| [../LICENSE](../LICENSE) | MIT License (source code) |
| [../MODEL_LICENSES.md](../MODEL_LICENSES.md) | YOLOX (Apache-2.0) and CLIP (MIT) weights: licenses, hashes, distribution |
| [../THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) | Dependency licenses |
| [../CONTRIBUTING.md](../CONTRIBUTING.md) | Ground rules, dev setup, tests, PR process |
| [../CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md) | Community standards (Contributor Covenant–based) |
| [../CHANGELOG.md](../CHANGELOG.md) | Release history (v0.1.0 V1, v0.2.0 V2) |

## For developers

| Doc | What it covers |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | System design, data model, processing pipeline |
| [API.md](API.md) | HTTP API (`/api/v1`) reference |
| [UX_FLOWS.md](UX_FLOWS.md) | User journeys and copy rules |
| [BRAND.md](BRAND.md) | Brand & design system ("Memory Atlas") |
| [PERFORMANCE.md](PERFORMANCE.md) | Measured performance, method, and caveats |
| [MODEL_SELECTION.md](MODEL_SELECTION.md) | Why YOLOX: trade-offs, license filter, verification |
| [SEMANTIC_MODEL.md](SEMANTIC_MODEL.md) | CLIP semantic model: choice, license evidence, honest limits, rejected alternatives |

## Research notes

These notes explain *why* decisions were made and what was explored
but not shipped; where they disagree with the user/developer docs
above, the docs above win.

| Doc | What it covers |
|---|---|
| [SEMANTIC_SEARCH_RESEARCH.md](SEMANTIC_SEARCH_RESEARCH.md) | Research behind free-text search (implementation: [SEMANTIC_MODEL.md](SEMANTIC_MODEL.md)) |
| [INSTANCE_MATCHING_RESEARCH.md](INSTANCE_MATCHING_RESEARCH.md) | "Is this the same mug?" — research only, not shipped |
| [TRACEABILITY.md](TRACEABILITY.md) | Requirements traceability matrix |

## Screenshots

Real captures from local runs live in [`screenshots/`](screenshots/)
(`v3-*.png` for the current Memory Atlas design; older `v2-*.png`
captures are kept for reference). Never use mockups or stock imagery
presented as the real app.
