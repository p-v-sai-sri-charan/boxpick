# Running & Testing BoxPick

This covers how to run the app locally in dev mode, build the installer, and test everything yourself. It assumes Windows (the only platform this has been built/tested on so far — see the plan doc for macOS status).
cd /d/charan/aiphotoorg/electron && env -u ELECTRON_RUN_AS_NODE ./node_modules/.bin/electron.cmd . 2>&1
## Prerequisites

- **Python 3.12** (not 3.14 — the ML libraries here don't have reliable wheels for it yet). Check with:
  ```
  py -0p
  ```
  If you don't see a `3.12` entry, install it from python.org.
- **Node.js** (v18+; this was built/tested on v24) and npm.
- Windows only for now. If your shell has `ELECTRON_RUN_AS_NODE=1` set (some sandboxed/CI shells do), Electron will silently run as plain Node instead of launching the GUI — unset it before running Electron commands: `set ELECTRON_RUN_AS_NODE=` (cmd) or `Remove-Item Env:ELECTRON_RUN_AS_NODE` (PowerShell).

## One-time setup

The Python venv and ONNX model files aren't committed to git (see `backend/.gitignore`), so on a fresh clone you need to rebuild them once.

```powershell
cd backend
py -3.12 -m venv venv
.\venv\Scripts\pip install -r requirements.txt
```

If `backend/models/*.onnx` files aren't already present, export them (one-time, ~5-10 min, downloads the CLIP checkpoint):
```powershell
.\venv\Scripts\python scripts\export_clip_to_onnx.py
```

If you set up your venv before GPU support was added, `pip install -r requirements.txt` again after pulling -- it now installs `onnxruntime-directml` (Windows) instead of plain `onnxruntime`, which is what actually makes the GPU option in the provider toggle do anything. Re-run in an existing venv if `GET /system/info`'s `available_providers` doesn't include `DmlExecutionProvider` on a machine with a DirectX 12-capable GPU.

Then install the Electron dependencies:
```powershell
cd ..\electron
npm install
```

## Running in dev mode

### Option A: Full app (Electron + backend together) — the normal way to test

```powershell
cd electron
npm start
```

This spawns the Python backend itself (via the venv) and opens the app window. First launch takes ~10-20s while the CLIP model loads. The top-right status only ever shows **Initializing...**, **Ready**, or **Error** now -- no internal "sidecar" language -- with the full provider/platform picture moved into Diagnostics (see below) rather than crammed into the status line. If the backend fails to start at all, a full-screen error card takes over (nothing else works without it) with the raw error, a **Copy report** button, an **Email report** button (opens your default mail client pre-filled -- there's no server to submit to automatically yet), and **Quit**.

**To test:**
1. Click **Folders** in the header to open the folder-management panel: **+ Add folder** to pick and start indexing a folder, see every currently-watched folder with its photo count, and **✕ Remove** any of them (this only unwatches it and hides its photos from the library -- your files are never touched, and re-adding the same folder brings them right back).
2. Watch the progress bar; you can **Pause**/**Resume** while it runs.
3. Type a natural-language query (e.g. *"a dog on a beach"*, *"a screenshot of a chat"*) and hit Enter or click **Search**.
4. Click **Filters** to narrow by date range or place (place only populates once photos with GPS EXIF have been indexed and geocoded).
5. Click any result thumbnail to open it in the in-app viewer (full original file, not the thumbnail) -- &larr;/&rarr; or the on-screen arrows step through the current result set, Esc or clicking outside the image closes it. Right-click a thumbnail (in the grid, a detail view, or the Duplicates view) instead for a small context menu with **Show file location**, which is what used to happen on left-click.
6. Click the **People** tab to see every unique face found across your library. Click a face to see all their photos; type into the "Add name" box under a face to label them -- that name then becomes searchable from the Search tab.
7. Click **Places** for a card per distinct GPS location, **Moods** for a card per auto-detected mood (happy/sad/calm/exciting/romantic/tense/festive/neutral, classified via zero-shot CLIP -- no extra model), and **Documents** for every screenshot/scan/receipt found via on-device OCR (RapidOCR). Clicking a Place or Mood card drills into its photos the same way a Person card does.
8. Search is live as you type (debounced ~350ms, no button/Enter needed) -- typing a person's name, a place, or a mood short-circuits straight to those photos; anything else blends OCR document-text matches with semantic CLIP search.
9. Every card grid (People/Places/Moods/Documents) has a dashed **+ New** card for making your own collection -- give it a name and it starts empty. In any photo grid (search results or a detail view), click **Select** to multi-select photos, then use the bar that appears to **Copy** (or, inside a collection you're viewing, **Move**/**Remove from this collection**) them into a collection of any kind. Custom collections show an orange "Custom" badge and a delete (✕) button on hover; auto-detected people/places/moods/documents have no delete option at all -- only things you created can be removed, and deleting a collection never touches the photos or files themselves.
10. The gear + dropdown next to Folders in the header switches the AI engine between **Auto** (default -- prefers GPU, silently falls back to CPU), **CPU** (forces CPU even if a GPU is available), and **GPU** (forces GPU-capable providers and *tells you* if it had to fall back, via an orange warning in the status line, instead of silently using CPU like Auto does). Takes effect immediately, no restart -- it live-recreates the CLIP model's ONNX sessions. Only affects the CLIP model (semantic search + mood classification); face detection (OpenCV's own DNN backend) and OCR (RapidOCR) aren't wired to this setting yet and always run on CPU.
11. On first launch, a one-time modal asks for your name, email, and (optional) phone number before you can use the app -- stored locally only (`config.json`), never transmitted anywhere (there's no server to send it to yet; see "Known limitations"). A dismissible hint bar also points new users at the **Folders** button until at least one folder is added.
12. **📅 On This Day** shows photos taken on today's date in previous years -- empty until your library has photos from a prior year. **🧬 Duplicates** groups near-identical photos (by image content, not filename) with a suggested keeper and a per-photo **Recycle Bin** button (reversible -- goes to Windows' actual Recycle Bin, not a permanent delete).
13. Selecting photos and opening the bulk-action bar now also has a **📤 Share** button (copies the actual files to the clipboard via PowerShell so you can paste them into Explorer, email, or any chat app), and the header has a standalone **Share** button that opens your default mail client with a pre-filled invite to forward. The small round 🩺 icon at the right end of the tab bar (not the header anymore) opens **Diagnostics**: active AI provider/platform info, open the logs folder, or copy diagnostic text to the clipboard.

App data (the SQLite index + thumbnails + face crops) lives at `%APPDATA%\BoxPick\`. Delete that folder to reset to a totally clean state. (If you're upgrading from before the BoxPick rename -- previously "AI Photo Org" -- your existing library at `%APPDATA%\aiphotoorg-electron\` is picked up automatically on next launch instead of starting over; see the comment in `sidecar-manager.js`'s `resolveAppDataDir()`.)

### Option B: Backend only, via curl/Postman

Useful for testing the API directly without the UI.

```powershell
cd backend
$env:AUTH_TOKEN = "devtoken"
.\venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8756
```

Then in another terminal:
```powershell
curl http://127.0.0.1:8756/health -H "Authorization: Bearer devtoken"

curl -X POST http://127.0.0.1:8756/index/start -H "Authorization: Bearer devtoken" -H "Content-Type: application/json" -d "{\"folders\": [\"C:/Users/you/Pictures\"]}"

curl http://127.0.0.1:8756/jobs/status -H "Authorization: Bearer devtoken"

curl -X POST http://127.0.0.1:8756/search -H "Authorization: Bearer devtoken" -H "Content-Type: application/json" -d "{\"query\": \"a sunset\", \"limit\": 10}"
```

Full endpoint list: `/health`, `/system/info`, `/system/settings`, `/system/provider` (POST `{provider_mode: "auto"|"cpu"|"gpu"}`), `/system/profile` (GET, POST `{name, email, phone?}` -- local-only, see "Known limitations"), `/system/diagnostics`, `/index/start`, `/jobs/status`, `/jobs/pause`, `/jobs/resume`, `/folders` (GET), `/folders/{id}` (DELETE), `/search`, `/places`, `/places/{name}/photos`, `/people`, `/people/{id}/photos`, `/people/{id}/name`, `/moods`, `/moods/{mood}/photos`, `/documents`, `/on-this-day`, `/duplicates`, `/photos/{id}` (DELETE, soft-delete only), `/collections` (GET `?kind=people|places|moods|documents`, POST), `/collections/{id}` (DELETE), `/collections/{id}/photos` (GET, POST to add), `/collections/{id}/photos/remove` (POST), `/shutdown`, `/license/status` (GET), `/license/activate` (POST `{email}`), `/license/checkout` (POST `{email, plan: "monthly"|"annual"}` -> `{url}`) -- see `LICENSING.md`.

In this mode, app data defaults to `backend/data/` (gitignored) instead of Electron's userData path.

### Option C: Backend only, via CLI (no server at all)

Good for quickly sanity-checking the ML pipeline in isolation.

```powershell
cd backend
.\venv\Scripts\python index.py "C:\Users\you\Pictures"
.\venv\Scripts\python search.py "a dog on a beach" -k 10
```

## Building the installer

```powershell
cd backend
.\venv\Scripts\python -m PyInstaller pyinstaller.spec --noconfirm
cd ..\electron
npm run dist:win
```

Output lands in `electron/release/BoxPick-Setup-<version>.exe` (~650MB, unsigned — see "Known limitations" below). `electron/release/win-unpacked/` also has the packaged app if you want to run it directly without installing.

Note: if this is your first `dist:win` on this machine, electron-builder downloads a tooling archive that needs Windows Developer Mode on (Settings → Privacy & security → For developers → Developer Mode) or an elevated shell — otherwise it fails with a symlink-permission error.

## Things worth testing yourself

- **Resumability**: start indexing a large folder, close the app (or kill `boxpick-backend.exe`/the uvicorn process) partway through, reopen — it should pick up exactly where it left off, not restart or duplicate.
- **Soft-delete**: move a photo out of an indexed folder, click Add Folder on that same folder again (or restart indexing) — it should disappear from search. Move it back and reindex — it should reappear.
- **Pause/Resume**: click Pause mid-index, confirm the counter stops moving, click Resume, confirm it continues.
- **HEIC/iPhone photos**: if you have any, worth specifically checking these decode correctly (this is flagged in the plan as a packaging risk area).
- **GPU provider**: with `onnxruntime-directml` installed (see setup above), `GET /system/info` should show `DmlExecutionProvider` for `text_provider` on any DirectX 12-capable GPU. `image_provider` is a different story: this build's CLIP image encoder (ViT-B/32's patch-embed/attention Reshape ops) fails on DirectML at actual inference time on every onnxruntime-directml version tried (1.20.1, 1.24.4) -- confirmed not fixable from the export side either (tried opset 17 vs 18, dynamic vs fully static batch shape, and onnx-simplifier constant-folding every Reshape's target shape; all hit the identical DML kernel error). `ClipEngine._run_with_fallback()` in `clip_model.py` catches this at first real `embed_images()` call and drops just that session to CPU -- so GPU mode still works end-to-end (search gets accelerated, indexing quietly runs on CPU) rather than crashing. Worth testing on a real GPU machine: confirm indexing still completes normally in GPU mode (no crash), and that `/system/info`'s `gpu_fallback` is `true` with `image_provider: CPUExecutionProvider` / `text_provider: DmlExecutionProvider` after the first photo is indexed. If a future onnxruntime-directml release fixes this upstream, image encoding will silently start using the GPU too -- no code change needed, since it always attempts DML first.
- **Face clustering quality**: clustering is a simple greedy nearest-match against each existing person's first-seen face embedding (not a full re-clustering pass), so it's a reasonable v1 approximation, not perfect -- expect occasional split clusters (same person as two "people") on very different angles/lighting, and note that a face-like photo inside a scanned ID/document image will get clustered like any other face.
- **Re-indexing a changed photo** clears and re-detects its faces (no duplicates), and re-clusters into people fresh each time -- so a person's face_count can shift slightly across reruns even without new photos, which is expected.
- **OCR noticeably slows indexing** (RapidOCR runs on every photo) -- expect a few seconds per photo on CPU for image-heavy screenshots, vs sub-second for the rest of the pipeline. This is the dominant cost for large libraries; worth watching if you index tens of thousands of photos.
- **"Document" classification** is based on OCR region count (>=6 distinct text regions), not raw character count -- a bare camera timestamp/watermark won't count, but a photo of a whiteboard, chart, or handwritten page will. Expect a text-heavy photo library (lots of screenshots/memes/notes) to classify a large fraction of photos as documents; that's not a bug.
- **Mood labels** are a fixed 8-word zero-shot CLIP classification (happy/sad/calm/exciting/romantic/tense/festive/neutral) picked by whichever label the photo's embedding is closest to -- it's a coarse vibe tag, not a rigorous sentiment model, and skews heavily toward whatever mood word best matches your library's general content.
- **CLIP text encoder is batch-size-1 only** at inference (a latent export artifact discovered while adding mood classification) -- if you extend `embed_text()` to ever be called with multiple strings at once, it will error with an ONNX reshape failure. Every current caller (search queries, mood prompts) already embeds one string at a time for this reason.
- **Custom collections**: create one via any "+ New" card, or straight from the bulk-action bar while selecting photos. Only ever delete-able if you made it -- there's no delete route for auto-detected people/places/moods/documents at all, at the API level, not just hidden in the UI. Deleting a collection removes only the DB association, never the photo file. Worth testing: select photos in a collection you're viewing and use **Move to** a different collection -- it should disappear from the one you moved it out of.
- **Provider toggle (Auto/CPU/GPU)**: switching applies immediately without restarting the app — it live-recreates the CLIP model's ONNX sessions in place. Try switching to GPU on a machine without a usable GPU EP: the status line should turn orange with an explicit "GPU requested but unavailable -- using CPU" message rather than quietly running on CPU like Auto does. Run a search right after switching to confirm the new session actually works, not just that the dropdown updated.
- **Folder management**: click Folders, remove a folder that's currently indexed -- its photos should immediately drop out of every tab and out of search (soft-deleted, not re-scanned). Add that same folder back and it should reindex fresh (or, if you re-add before the soft-delete would've been pruned, revive instantly without a full re-embed). Removing a folder never touches files on disk.
- **`window.prompt()` doesn't work in Electron's renderer** (discovered while building collection-naming) -- it exists as a function but silently returns null with no dialog shown, unlike `alert()`/`confirm()` which do work. If you add more naming/input flows, reuse the `showNamePrompt()` modal in `renderer.js` rather than reaching for `prompt()`.
- **First-run profile modal**: only appears once -- delete `profile` from `%APPDATA%\BoxPick\config.json` (or wipe the whole app-data folder) to see it again. Name and a validly-formatted email are required; phone is optional. Nothing is sent over the network -- there's no server for it yet (see "Known limitations").
- **Duplicate detection** is brute-force cosine similarity over every indexed CLIP embedding (chunked numpy matmul, not per-photo SQL calls) -- fine up to tens of thousands of photos; a real ANN index would be needed well beyond that. Threshold is 0.97, tuned for re-saves/re-crops/burst shots rather than "merely similar-looking." Sending a photo to the Recycle Bin from this view is a real `shell.trashItem` call (reversible from the Recycle Bin) followed by a DB soft-delete -- if the trash step fails (locked file, etc.) the photo correctly stays visible rather than vanishing from the library while the file remains on disk.
- **On This Day** is a straight SQLite `strftime` match on `date_taken`'s month/day against every indexed photo -- empty results are expected until your library actually has photos from a previous year on today's date.
- **Grid "virtualization"** is CSS `content-visibility: auto` (+ the pre-existing `loading="lazy"` on `<img>`), not a custom DOM-recycling virtualizer -- Chromium skips paint/layout for off-screen cards natively. This solves the actual perf problem for very large grids with a 3-line CSS change and zero risk to the existing selection/detail-view logic, at the cost of not being "true" windowed virtualization; revisit only if it proves insufficient at real 50k+ photo scale.
- **Share Photos** shells out to PowerShell's `Set-Clipboard -LiteralPath` to place real files on the OS clipboard (paste-able into Explorer/email/chat apps) -- Windows-only, consistent with everything else in this app so far. **Share App** just opens your default mail client with a pre-filled invite; there's no real distribution link yet, so it doesn't include one -- forward the installer manually until there's somewhere real to point people at.
- **Auto-update** (`electron-updater`) is wired into `main.js` (`maybeCheckForUpdates()`, packaged-mode only) but is a deliberate no-op until a real publish target (GitHub Releases / S3 / generic server) is added to `electron-builder.yml`'s `publish:` block -- it fails silently and logs to `electron.log` rather than erroring, so turning it on later is just adding config, not new code.
- **Rebrand migration**: renaming from "AI Photo Org" to BoxPick changes the userData folder Electron uses by default (from `aiphotoorg-electron` to `BoxPick`, via `app.setName('BoxPick')` in `main.js`). `sidecar-manager.js`'s `resolveAppDataDir()` checks for an existing library under the old folder name and points `APP_DATA_DIR` at it instead of starting fresh -- worth testing on a machine that already has data under the old name (rename should not appear to "lose" the library).
- **In-app viewer (lightbox)**: opens the *original* file via a `file://` URL, not the thumbnail -- large RAW/HEIC-adjacent files may take a moment to decode in Chromium's `<img>`. Prev/Next walk the exact result array that was on screen when you opened it (search results, a detail view, or a Duplicates group), so the ordering matches what you clicked into, not some global photo order.
- **Right-click context menu**: only wired on individual photo thumbnails (grid cards and Duplicates images), not on the category cards in People/Places/Moods/Documents (those are click-to-drill-in, not photos themselves). Left-click now opens the viewer where it used to reveal-in-Explorer directly -- that action moved to right-click -> Show file location (also still available as a button inside the viewer itself).
- **Startup error overlay**: trigger it for real by testing with a broken venv (rename `backend/venv` temporarily) or just call `showStartupError('test message')` from the renderer devtools console -- exercised that way while building it. Gotcha worth remembering for any future full-screen overlay: don't combine the generic `.hidden` utility class (`display: none !important`) with a component's own `.visible`-toggle CSS pattern (`#id { display: none; } #id.visible { display: flex; }`) -- `!important` beats the visible rule's higher specificity outright, so the overlay silently never appears despite every DOM/class check looking correct. Caught this only by checking `getComputedStyle` directly, not by trusting `classList.contains('visible')`.
- **Bar alignment**: header, tab nav, search panel, progress bar, every toolbar hint row, the detail-header, and the bulk-action bar all now share one centering rule (`max-width` + `margin: auto`) so their left/right edges line up on any window width. Several of these previously used a fixed-gutter margin that (via CSS specificity beating the shared `.page` class on ID-selector rules) silently pinned them to the viewport edge instead of centering -- only visible on windows meaningfully wider than 1448px (`--page-max` + gutters), which is why it wasn't obvious at smaller sizes. Worth re-checking after any future bar/toolbar addition that it picks up this same centering rather than reintroducing a one-off margin.

## Known limitations (see the plan doc for full detail)

- Unsigned installer — Windows SmartScreen will warn on install.
- No macOS build yet (needs an actual Mac; PyInstaller doesn't cross-compile).
- Face recognition/naming, mood tagging, and OCR/document search are all built now. Remaining roadmap: nothing from the original plan's face/mood/OCR list is outstanding.
- **Licensing/trial gating (M7) is built** -- 14-day trial then a $4.99/mo or $44.99/yr Stripe subscription, fully documented in `LICENSING.md`. It fails open (nothing gated) until `LICENSING_SERVICE_URL` is actually set, which it isn't in this dev environment, so the app runs unrestricted here. The `trial-service/` Cloudflare Worker it depends on hasn't been deployed to a real Cloudflare/Stripe account -- see `LICENSING.md` and `trial-service/README.md` before flipping it on for real.
- The first-run name/email/phone profile (collected separately from licensing -- see `LICENSING.md`) is stored **locally only** (`config.json`).
- Auto-update is wired but inert (no publish target configured yet -- see above).
- Duplicate detection and "Share Photos" haven't been verified beyond a personal-library scale (hundreds to low thousands of photos); the duplicate scan in particular is O(n²) and would need a real ANN index at 100k+ scale (see the "Duplicate detection" testing note above).
- GPU acceleration only actually covers the text encoder (search queries) on Windows right now -- the image encoder (the throughput-critical part for indexing large libraries) falls back to CPU on every onnxruntime-directml version tried, due to an upstream DirectML kernel limitation with this CLIP model's Reshape ops, not a bug in this app's code. See the "GPU provider" testing note above for what was tried and the runtime mitigation in place.
- The PyInstaller build hasn't been re-run since the `onnxruntime` -> `onnxruntime-directml` swap or the lightbox/context-menu/alignment changes -- none of these are packaging-risk changes (no new native binaries beyond the already-present onnxruntime DLLs, no new bundled resources), but a fresh `pyinstaller` build is still owed before the next installer release to be sure DirectML.dll bundles correctly in the frozen app (a new risk category worth a one-time verification, same spirit as the plan's M4 "confirm GPU EP actually loads in the frozen build" step).
