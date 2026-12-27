# WHEREABOUTS — User Guide

A plain-language guide to WHEREABOUTS' newer features: searching in
your own words, video memories, places, and installing the app.
Everything runs only on your computer: no cloud, no account, nothing
uploaded.

## 1. Search in your own words (optional, one-time setup)

Before, search only understood the 80 things the detector knows
(book, cup, chair, phone…). Now you can also search the way you
actually think: **"blue notebook"**, **"charger on a desk"**,
**"messy shelf"**.

**One-time setup (needs internet once, about 155 MB):**

1. Open WHEREABOUTS and go to **Settings**.
2. Find the semantic / free-text search model and click **Install**.
   (Or, from a terminal in the project folder:
   `python scripts/download_semantic_model.py`)
3. Wait for the download to finish. It checks the files are genuine
   automatically. After this, no internet is needed ever again.

**How to use it:** just type your words in search like normal.
Results that come from this feature say **"visually similar to …"**.

**Please know the honest limits:**

- It finds photos that *look like* your words. It does not put a box
  around the item and it cannot promise the item is really there.
  Always look at the photo yourself — that's the evidence.
- Small things in a wide room photo are easy for it to miss.
- Tricky wording like "the notebook *without* stickers" or "second
  drawer" usually doesn't work. Short and simple works best:
  "red bag", "keys on table" (even though "keys" is not one of the
  80 detector categories, similarity search can still rank photos).
- Don't want it? Turn it off in Settings (`semantic_enabled`). Your
  normal category search keeps working either way.

Photos you saved *before* installing may need to be re-processed
(Retry on a scene) before they show up in word search — new photos
are included automatically.

## 2. Add a video

You can now save a short video of a room, not just photos — for
example slowly panning across your desk.

1. Go to **Capture** and choose a video file (MP4, WebM, or MOV,
   up to 200 MB and 10 minutes).
2. Give it a title, pick a place if you want (see below), and save.
3. WHEREABOUTS picks the important frames by itself (up to 60),
   looks for objects in each frame, and remembers *when* in the
   video each thing was seen.
4. Open the video memory to play it and jump to moments. Search
   results from videos tell you the timestamp to look at.

One requirement: your computer needs **ffmpeg** installed for video
to work. If it's missing, WHEREABOUTS will tell you instead of
failing quietly — photos keep working regardless. Install ffmpeg
from <https://ffmpeg.org/download.html> (or your OS package manager)
and restart WHEREABOUTS.

Tip: a slow, steady 10–30 second pan works much better than a long
shaky video, and processing is faster too.

## 3. Install WHEREABOUTS like an app (PWA)

On the **same computer** where WHEREABOUTS runs:

1. Open <http://127.0.0.1:5173> in Chrome or Edge.
2. Click the **Install** icon in the address bar (or menu →
   "Install WHEREABOUTS").
3. You get an app icon and a clean app window. It even opens
   offline (you still need the WHEREABOUTS program running on the
   computer for your library and search to work).

**About your phone — honestly:** this is *not* a phone app yet, and
your phone cannot open WHEREABOUTS over Wi-Fi by default. That's on
purpose: the program only listens to your own computer, so nobody
else can reach your private library. There are ways to open it to
your home network, but WHEREABOUTS has no password/login, so anyone
on that network could see and delete everything. Don't do that
unless you fully understand that risk and accept it. A real phone
app is possible future work — not promised, not shipped.

## 4. Create a place

Places are names for your real spaces: **Desk**, **Kitchen shelf**,
**Bedroom drawer**.

1. Go to **Places** and create one (name, and optionally an icon
   and color).
2. When you capture a photo or video, pick its place. You can also
   move an old scene into a place later.
3. Open a place to see: the latest scene, what categories were seen
   there and when, and the change feed (next section).
4. Deleting a place never deletes your photos — they just become
   "no place".

## 5. Read the change feed

Each place shows simple changes between your saved scenes, like:

- **Appeared** — a category (say, "cup") was detected in a newer
  scene of this place but not in the older one.
- **Not detected since** — it was seen before, but not in the
  latest scene.
- **Returned** — it disappeared from detection for a while, then
  was detected again.

**Read these carefully:** this is about *categories in photos*, not
about your actual physical items. "Cup not detected since Tuesday"
does **not** mean your cup is gone — it might be hidden, out of
frame, or simply missed by the detector. The feed is a hint for
where to look, and the photo is always the real evidence.

## 6. Pick a detector size (Settings)

- **Nano** — fastest, smallest download. Good default.
- **Tiny** — a bit slower, notices more.
- **Small** — slowest (about a second per photo on the test
  machine), notices the most of the three.

Switching may ask you to download that size first (each downloads
only when you ask). It applies to new photos; use **Retry** on an
old scene to re-check it with the new size.

## Quick answers

- **Does anything leave my computer?** No. The only downloads are
  the model files you explicitly install. Your photos, videos,
  places, and search history stay in the `data/` folder.
- **Can it recognize my face or my specific mug?** No. No facial
  recognition, and it knows categories ("mug"), not *your* mug.
- **Search found nothing — is my thing gone?** No. It only means
  it wasn't detected/similar in the photos you saved. Check the
  place's latest photo yourself.
- **Something looks broken?** Check the
  [troubleshooting guide](TROUBLESHOOTING.md) and the
  [FAQ](FAQ.md) first. If that doesn't help, open a GitHub issue
  describing what you clicked and what you saw — never attach photos
  or database files from your real library.
