## What & why

<!-- What does this change, and why? Link the issue it addresses, if any. -->

## How I verified it

<!-- Tests run (backend pytest / frontend Vitest, typecheck, build) and
     any manual steps. Real screenshots only for UI changes — never
     attach photos, videos, backups, or database files from a real
     library; use demo/synthetic images. -->

- [ ] `python -m pytest` passes
- [ ] `cd frontend && npm test && npm run typecheck && npm run build` passes
- [ ] Manual check done (describe above), or not applicable

## Ground-rules checklist

See [CONTRIBUTING.md](../CONTRIBUTING.md) — these are non-negotiable:

- [ ] **Local-first:** no cloud services, accounts, telemetry, analytics,
      crash reporters, remote fonts/assets, or paid APIs. The only
      network request remains the explicit, user-triggered model download.
- [ ] **No facial recognition, no surveillance.** Capture stays
      intentional and user-initiated (camera on click, stops on close).
- [ ] **Honest AI:** category ≠ identity; no claim that an item moved,
      that two detections are the same object, or that something is gone
      because it was not detected. Semantic results stay labelled
      "visually similar to …".
- [ ] **No fabricated data:** no mock detections or invented metrics in
      production paths; missing model still surfaces as `not_installed`.
- [ ] **Weights never committed;** model downloads stay explicit and
      checksum-verified (or the gap is documented, like YOLOX-Tiny).
- [ ] **Permissive licenses only** for new dependencies/models
      (MIT/BSD/Apache-2.0/ISC/HPND class); notices updated
      (`THIRD_PARTY_NOTICES.md`, `MODEL_LICENSES.md` if vision-related).
- [ ] **CPU-first:** works on the reference laptop class (i5, 8 GB RAM,
      integrated graphics); GPU never required.
- [ ] **Localhost binding** and CORS scope unchanged.

## Change-specific notes

<!-- Delete lines that don't apply; keep the ones that do and fill them in. -->

- New dependency / license:
- Network behavior change:
- Data-format / schema change (migration + `docs/ARCHITECTURE.md` note):
- API change (`docs/API.md` + contracts updated together):
- Docs updated for user-visible behavior:
- Performance claim (machine + method actually measured):
