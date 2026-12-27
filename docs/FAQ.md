# WHEREABOUTS — FAQ

**Your world, remembered.** Honest answers to common questions. For the
plain-language feature walkthrough see [V2_GUIDE.md](V2_GUIDE.md); for
the full privacy and security details see [PRIVACY.md](PRIVACY.md) and
[../SECURITY.md](../SECURITY.md).

## The basics

### What is WHEREABOUTS?

A private, local-first visual memory for your everyday spaces. You
photograph (or film) a desk, shelf, or room; WHEREABOUTS detects
everyday objects on your own machine, saves the scene to a searchable
local history, and later helps you answer "where did I last see a
backpack?" — with the photo as evidence.

### Does anything leave my computer?

No — with one explicit exception: model downloads. The detection model
(YOLOX, from the official GitHub release) and the optional semantic
model (CLIP, from Hugging Face) download only when you click install
or run a download script, and no photo, video, detection, embedding, or
search data goes with them. Inference, storage, and search are entirely
local. No account, cloud, telemetry, analytics, or ads. Details:
[PRIVACY.md](PRIVACY.md).

### Is it free? What license?

Yes. The source code is MIT-licensed ([../LICENSE](../LICENSE)). The
model weights are downloaded separately under their own permissive
licenses: YOLOX is Apache-2.0, CLIP is MIT
([../MODEL_LICENSES.md](../MODEL_LICENSES.md)). Use is also subject to
[../TERMS.md](../TERMS.md). No paid APIs, ever.

### What do I need to run it?

Python 3.11+, Node.js 20+, ~500 MB free disk (more as your library
grows; +~155 MB for the optional semantic model), and no GPU — the
reference machine is a Windows 11 laptop with an Intel i5, integrated
graphics, and 8 GB RAM. Video import additionally needs ffmpeg/ffprobe
installed; photos work without it. Quickstart: [../README.md](../README.md#quickstart).

## Search & accuracy

### What can it detect?

The 80 COCO everyday-object categories (book, cup, chair, cell phone,
backpack, …), boxed in the photo. Things outside COCO — keys and
wallets are the classic examples — cannot be *detected*, and search
says so honestly instead of guessing.

### Can I search in my own words, like "blue notebook"?

Yes, if you install the optional semantic model (CLIP ViT-B/32, MIT,
~155 MB, explicit download, Settings → install, or
`python scripts/download_semantic_model.py`). Free-text search ranks
scenes by *visual similarity* to your words, including concepts outside
the 80 detector categories. It does not box or confirm an item —
results say "visually similar to …", and the photo is the evidence.
Small items in wide shots are easily outranked; negation and counting
("the notebook *without* stickers") don't work reliably. Short, simple
queries work best. See [SEMANTIC_MODEL.md](SEMANTIC_MODEL.md).

### Can it recognize my specific mug / tell me an item moved?

No. WHEREABOUTS knows categories ("mug"), not individual physical
items. It never claims two detections are the same object or that
something moved. Instance matching is research only, gated on evidence
quality ([INSTANCE_MATCHING_RESEARCH.md](INSTANCE_MATCHING_RESEARCH.md)).

### Search found nothing. Is my thing gone?

No. It means the item wasn't detected (or didn't rank as similar) in
the photos you saved. The model misses small, occluded, and unusual
objects, and "not detected" never means "not there". Check the place's
latest photo yourself — that's the real evidence.

### How accurate is it? Which detector size should I pick?

The default YOLOX-Nano is fast and small (3.5 MB) with modest accuracy
(published COCO mAP ~25.8, upstream figure). YOLOX-Tiny (~20 MB,
~32.8 published mAP) and YOLOX-Small (~36 MB) notice more but run
slower (Small ≈ 0.9 s/photo on the test VM). Start with Nano; switch in
Settings if misses bother you. Each variant downloads only when you
install it. Note: Nano, Tiny, Small, and CLIP downloads are all
SHA-256-pinned
(see [../SECURITY.md](../SECURITY.md)).

### Can it recognize faces or identify people?

No — by design, permanently. "person" is a category label like
"chair"; no face templates, biometric data, or person profiles exist.
See [../ETHICS.md](../ETHICS.md).

## Photos, video & places

### What happens to my photos on import?

They're decoded, orientation is applied, EXIF (including GPS) is
stripped, the long edge is capped at 1920 px, and that normalized copy
is stored in `data/library/`. Originals are **not** retained
byte-for-byte — keep pristine originals in your usual photo library.

### How does video memory work?

Import MP4/WebM/MOV (≤200 MB, ≤10 min). ffmpeg extracts up to 60
keyframes locally, detection runs per keyframe, and search results can
point at the timestamp where something was seen. A slow, steady
10–30 second pan works best. Without ffmpeg, video import reports the
missing dependency honestly and photos keep working.

### What are places and the change feed?

Places are names for your real spaces ("Desk", "Kitchen shelf").
Attach scenes to a place to see what's been detected there and a
category-level change feed (appeared / not detected since / returned).
Read it as a hint: "cup not detected since Tuesday" does **not** mean
your cup is gone. Deleting a place never deletes its scenes.

## Phone & access

### Is there a phone app?

Not a native one. WHEREABOUTS is a local web app with an installable
PWA shell: on the same computer, Chrome/Edge "Install app" gives you an
app window, icon, and offline shell (the backend still needs to be
running for your library). There is no app-store download.

### Can I open it on my phone over Wi-Fi?

Not out of the box, deliberately: both servers bind to `127.0.0.1`
(this computer only). Rebinding to your LAN address would expose the
library to everyone on that network, because WHEREABOUTS has **no
login**. Only do that on a network you fully trust, and turn it off
afterwards — it is not a supported, hardened mode. A native phone
shell reusing the `/api/v1` contract is future work, gated on a real
authentication/sync answer. See the README's
[honest phone section](../README.md#using-it-on-your-phone-honest-version).

### Why is there no login/password?

Because the security boundary is your machine: loopback-only binding
plus your OS account. Anyone who can open a browser on your unlocked
computer could open the app — just as they could open your photo
folder. Protect it with an OS password, screen lock, and disk
encryption. Full threat model: [../SECURITY.md](../SECURITY.md).

## Data, backup & deletion

### Where is my data? How do I back it up?

Everything is in `data/` in the repo root (override with
`WHEREABOUTS_DATA_DIR`): the SQLite database, library media,
thumbnails, annotated copies, models, cache, and backups. Back up by
copying `data/` or using the in-app backup export. **Backup archives
are unencrypted** — encrypt before storing them off-device.

### How do I delete things?

Delete a scene (removes its rows, files, video, keyframes, and
embeddings), delete a place (scenes survive), clean the cache
(keyframes/orphan thumbnails only), or delete all data in Settings
(requires typing `DELETE`). Deleting the `data/` folder yourself also
removes everything. Deletion is normal filesystem deletion; copies in
exported backups or OS snapshots are yours to manage.

### What are embeddings? Should I worry about them?

If you install the semantic model, each scene gets a 512-number vector
derived from the photo, used only for local similarity ranking.
Embeddings can leak information about the photos they came from, so
they're stored in `data/` under the same rules as images, covered by
backup/delete, and never uploaded. You can disable semantic search in
Settings (`semantic_enabled`).

## Problems & contributing

### The model isn't installed / detection says `not_installed`. Now what?

Click **Install model** in the app or run
`python scripts/download_model.py` (3.5 MB, checksum-verified). Until
then the library is browsable and detection honestly reports
`not_installed` — it never fabricates results. More fixes:
[TROUBLESHOOTING.md](TROUBLESHOOTING.md).

### Something's broken. How do I report it?

Check [TROUBLESHOOTING.md](TROUBLESHOOTING.md), then open a GitHub
issue with your OS, Python/Node versions, how you started the app,
model variant/state, and exact steps. **Never attach photos, videos,
backups, or database files from your real library** — reproduce with a
demo/synthetic image. Security issues: report privately per
[../SECURITY.md](../SECURITY.md).

### Can I contribute?

Yes — read [../CONTRIBUTING.md](../CONTRIBUTING.md) first. The ground
rules are non-negotiable: local-first, no telemetry/accounts/paid APIs,
no facial recognition or surveillance, honest AI (category ≠ identity),
no fabricated data, permissive licenses only, CPU-first, localhost
binding. Be kind: [../CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md).
