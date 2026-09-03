# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**BoxPick** — a fully local, offline-first desktop app that indexes photos anywhere on disk and makes them searchable by natural language, faces, places, moods, time, and document text, using on-device AI only. No photo data, filename, or metadata ever leaves the device. The one exception is licensing/billing (M7): an occasional network call to check trial/subscription status, which transmits only a hashed device ID and (once subscribed) an email — never anything about the photos.

Three independently runnable pieces in this repo:
- **`electron/`** — the desktop shell (Electron main/preload/renderer). What the user actually launches.
- **`backend/`** — the Python "sidecar": a FastAPI server doing all indexing/ML/DB work, spawned by Electron as a child process and talked to over localhost HTTP with a per-launch bearer token.
- **`trial-service/`** — a small Cloudflare Worker + D1 database. The only server infrastructure the product needs (trial tracking + a thin Stripe **and Razorpay** checkout/webhook relay — India→Razorpay/INR, rest→Stripe/USD, or the single configured provider). Provider-neutral to the app. See `trial-service/BILLING.md`. Deploys independently of the other two.

Full narrative history and every design decision behind this is in **`RUNNING.md`** (dev/build/test guide, exhaustive "things worth testing yourself" notes on every non-obvious gotcha) and **`LICENSING.md`** (M7 architecture + deployment). **`PRODUCTION_READINESS.md`** is the current pre-launch checklist — read it before assuming anything here is ready to ship. Start with those three before this file if you need the *why*, not just the *what*.

## Commands

There is no automated test suite in this project (no pytest, no JS test runner) — everything has been verified manually via curl (backend) and Chrome DevTools Protocol scripts (full app). See RUNNING.md for the exact manual test flow per feature.

### Run the full app in dev mode
```powershell
cd electron
npm start
```
Spawns the Python backend via its venv automatically. If your shell has `ELECTRON_RUN_AS_NODE=1` set, unset it first — Electron silently runs as plain Node otherwise (`Remove-Item Env:ELECTRON_RUN_AS_NODE` in PowerShell).

### One-time setup (fresh clone)
```powershell
cd backend
py -3.12 -m venv venv                          # 3.12 specifically -- ML deps lack 3.14 wheels
.\venv\Scripts\pip install -r requirements.txt
.\venv\Scripts\python scripts\export_clip_to_onnx.py   # regenerates the 2 large CLIP weight files git excludes
cd ..\electron
npm install
```

### Backend alone (no Electron) — for API-level iteration
```powershell
cd backend
$env:AUTH_TOKEN = "devtoken"
.\venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8756
```
Then `curl http://127.0.0.1:8756/health -H "Authorization: Bearer devtoken"` etc. Full endpoint list in RUNNING.md. App data defaults to `backend/data/` in this mode instead of Electron's userData path.

### Backend alone, no server at all — for ML pipeline sanity checks
```powershell
cd backend
.\venv\Scripts\python index.py "C:\path\to\photos"
.\venv\Scripts\python search.py "a dog on a beach" -k 10
```

### Build the installer
```powershell
cd backend
.\venv\Scripts\python -m PyInstaller pyinstaller.spec --noconfirm   # must be re-run after any backend dependency change
cd ..\electron
npm run dist:win
```
Output: `electron/release/BoxPick-Setup-<version>.exe` and `electron/release/win-unpacked/` (run directly, no install, for smoke-testing a freeze).

### `trial-service/` (Cloudflare Worker)
```powershell
cd trial-service
npm install
npx wrangler dev              # local dev against a local D1 replica
npm run deploy                # ships to Cloudflare
npm run db:migrate:local       # or :remote -- applies schema.sql
```
Needs `wrangler secret put` for a Stripe and/or Razorpay credential set before checkout/webhooks work (`STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` / `STRIPE_PRICE_{MONTHLY,ANNUAL}` and/or `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` / `RAZORPAY_WEBHOOK_SECRET` / `RAZORPAY_PLAN_{MONTHLY,ANNUAL}`). `npm test` runs pure-function tests (no wrangler). Full steps in `trial-service/README.md` + `trial-service/BILLING.md`.

## Architecture

### Process model
Electron main process (`electron/src/main/index.js`) spawns the Python backend as a child process (`sidecar-manager.js`), binds it to `127.0.0.1` on a random free port, and passes a random per-launch bearer token via env var — the token and base URL never reach renderer JS. The renderer only ever calls `window.api.*` (exposed via `preload/index.js`'s `contextBridge`, `contextIsolation: true`), which round-trips through `ipcMain` handlers in `ipc-handlers.js` that call the sidecar over HTTP. Adding a new backend endpoint means touching all three: a FastAPI route, an `ipcMain.handle('sidecar:...')` in `ipc-handlers.js`, and a `window.api.xxx` exposure in `preload/index.js`.

`resolveAppDataDir()` in `sidecar-manager.js` also handles the app's rebrand history: if a fresh (BoxPick-named) userData dir has no `library.db` but the pre-rebrand `aiphotoorg-electron` one does, it points `APP_DATA_DIR` at the legacy folder instead of orphaning the user's existing library.

Before the sidecar starts, `model-manager.js::ensureModels()` runs: the two large CLIP `.onnx` files (~580 MB) are **not** in the installer — they download on first launch to `%APPDATA%/BoxPick/models/`, verified against the committed `backend/models-manifest.json` (SHA-256), with a progress overlay (`#model-setup-overlay`). The resolved dir is passed to the sidecar as `MODELS_DIR`. Dev with a full `backend/models/` skips the download. See `MODELS.md`; publish flow is `scripts/build_models_manifest.py` + upload to R2.

Auto-update is live: `electron-updater` with `publish: generic` → `downloads.getboxpick.com` (the R2 bucket `boxpick-models`, which serves both the models via `models.getboxpick.com` and the installer + `latest.yml` via `downloads.getboxpick.com`). `maybeCheckForUpdates()` in `src/main/index.js` runs on launch; a newer build downloads in the background and installs on quit. Each release must bump `electron/package.json` `version` and upload `.exe` + `.exe.blockmap` + `latest.yml` (use `trial-service/scripts/upload-r2.mjs`). See RUNNING.md § "Shipping a release".

### Backend layout (`backend/app/`)
- `api/` — one FastAPI router module per resource (`search.py`, `people.py`, `jobs.py`, `collections.py`, `duplicates.py`, `photos.py`, `system.py`, `licensing.py`). All registered in `main.py`'s `create_app()`.
- `db/repository.py` — every SQL query in the app lives here as a plain function taking a `sqlite3.Connection`. No ORM. `db/schema.sql` is applied idempotently (`CREATE TABLE IF NOT EXISTS`) on every `connect()` call.
- `ml/` — one module per model: `clip_model.py` (ONNX Runtime, semantic embeddings), `face_model.py` (OpenCV YuNet/SFace — a separate inference path from ONNX Runtime entirely; detection threshold 0.87 + a min-size + Laplacian-sharpness gate to keep plush toys / animal faces / blur out), `ocr_model.py` (RapidOCR), `mood_model.py` and `doc_classifier.py` (zero-shot CLIP classification, reuse `clip_model`'s engine — `doc_classifier` also has "not a document" prompts that veto the OCR region count, and returns a sub-type), `tokenizer.py` (pure-Python CLIP BPE tokenizer — deliberately no torch/open_clip on the runtime path).
- `indexing/` — `scanner.py` (walk + change detection), `exif.py` (date/GPS/camera + `_capture_signature`), `geocode.py` (offline reverse geocoding), `images.py` (decode/thumbnail/preprocess), `hashing.py` (SHA-256 + DCT pHash), `bktree.py` (Hamming BK-tree for pHash near-match), `worker.py` (`_process_one` does the actual per-photo pipeline: embed → mood → geocode → faces → OCR → dup signals), `manager.py` (`IndexingManager` owns the single background indexing thread, pause/resume via `threading.Event`), `dup_maintenance.py` (`DuplicateMaintenance` — separate daemon thread that backfills dup signals for pre-feature libraries).
- `licensing/` — `device_id.py` (hashed per-machine fingerprint), `client.py` (HTTP calls to `trial-service/`), `service.py` (the actual trial/subscription status logic + the `require_active()` FastAPI dependency gating `/search` and `/index/start`; also the tamper/clock-rollback/setup-grace guards — see `LICENSING.md` § Anti-tamper). Trial length is **server-controlled** (`trial_days` from the worker's `TRIAL_DAYS`); `config.py::TRIAL_DAYS` is only a pre-first-sync fallback.
- `settings.py` — the one local `config.json` (provider mode, first-run profile, cached license state), all reads/writes go through this module. The `license` block is HMAC-signed (`_STATE_KEY`, `_sign()`); `get_license_state()` flags a hand-edited block `_untrusted` and `set_license_state()` re-signs + advances `_first_seen`/`_max_seen`. The first-run profile (name/email/phone) is also pushed best-effort to the licensing worker's `installs` table via `licensing/service.py::sync_install()` — for the install count and the subscription confirmation email.
- `config.py` — every path and env-var-overridable setting (`APP_DATA_DIR`, `MODELS_DIR`, `LICENSING_SERVICE_URL`, etc.) in one place.

### Storage
Single SQLite file (`library.db`), `PRAGMA journal_mode=WAL`. Vector search via the `sqlite-vec` extension (`embeddings` virtual table, `vec0`, float[512], brute-force KNN — fast enough at the ~100k-photo target scale, no external vector DB). Full-text OCR search via FTS5 **external-content** table (`photos_fts`, content lives in `photos.ocr_text`, not duplicated) — see Gotchas below, this table is hand-maintained (insert/delete alongside the owning row), not trigger-based.

Duplicate detection (`repository.find_duplicate_groups`, `GET /duplicates`) is four independent tiers: **exact** (`photos.file_hash`, SHA-256 of file bytes), **near** (`photos.phash`, 64-bit DCT perceptual hash, Hamming <= 6, matched via a `BKTree` in `app/indexing/bktree.py`), **capture** (identical `photos.capture_sig` — an EXIF shutter-actuation fingerprint — **plus** pHash within 16 bits, so two different frames sharing a whole-second timestamp aren't grouped), **similar** (CLIP cosine >= 0.985 **and** pHash within 14 **and**, when both timestamps exist, capture times within 10 s — CLIP alone flagged different expressions of the same subject; labelled "Same moment" in the UI). All signals are computed in `worker._process_one`; for pre-existing libraries, `DuplicateMaintenance` (`app/indexing/dup_maintenance.py`) backfills them on a daemon thread started in `create_app()` -- the endpoint never blocks and reports `preparing` progress. `_migrate()` in `connect()` adds the columns/indexes to existing DBs. RAW files aren't indexed yet (no decoder). The one remaining scaling caveat is the `similar` tier's O(n²) CLIP matmul.

Face clusters can be **merged** (`POST /people/merge` — rebuilds the target's representative from the combined per-face embeddings, stored in `faces.embedding`) or **deleted** (`DELETE /people/{id}`), from a hover-select UI in the People grid. Documents get a **sub-type** (`photos.doc_type`: id_card / receipt / screenshot / note / form) and are kept out of Moods entirely. `ReclassifyMaintenance` (`app/indexing/reclassify.py`, started in `create_app()`) re-derives is_document/doc_type/mood for rows predating the CLIP document gate (`ocr_region_count IS NULL`) from the stored embedding alone.

Every photo has a `status`: `pending | indexed | error | deleted`. Nothing is ever hard-deleted from `photos` — removing a folder or losing a file just flips status to `deleted`, which is reversible (re-scanning revives it). This soft-delete pattern plus the `pending` queue is what makes indexing resumable for free: a restart just re-queries `status='pending'`.

`people` (face clusters), `collections`/`collection_photos` (user-made albums) are structurally separate from the auto-detected data (`photos.place_name`, `photos.mood`, `photos.is_document`) specifically so "only user-created things can be deleted" falls out of the schema rather than needing a permission check — there is no delete route for auto-detected data at all.

### ML pipeline specifics worth knowing before touching `ml/` or `indexing/`
- CLIP (ViT-B/32, `laion2b_s34b_b79k`) is exported to two ONNX graphs at build time (`scripts/export_clip_to_onnx.py`, requires torch/open_clip — build-time only, never in the frozen runtime). **The text encoder is batch-size-1 only at inference** (a real export constraint, not a choice — every caller already embeds one string at a time). **The image encoder fails on DirectML at actual inference time** (not session-creation time) on every onnxruntime-directml version tried — `ClipEngine._run_with_fallback()` catches this per-model and drops just that session to CPU, so GPU mode still works end-to-end, just without image-encoder acceleration. `image_provider`/`text_provider` are tracked independently for exactly this reason.
- Execution provider selection (`_select_providers` in `clip_model.py`) tries GPU-capable providers first with CPU fallback; `mode="cpu"|"auto"|"gpu"` only differs in what gets reported to the UI as a fallback warning, not in provider priority.
- Face clustering (`worker._process_faces` → `repository.match_person`) is a greedy brute-force nearest-match against every person's single representative embedding — fine at "tens of people," would need real clustering at much larger scale. Per-face vectors are now stored (`faces.embedding`) so merge rebuilds a real centroid and a future re-cluster is possible.
- "Document" classification is `doc_classifier` (CLIP zero-shot, with "not a document" veto prompts) **AND** OCR region count ≥ `ocr_model.DOCUMENT_MIN_REGIONS` (4). Region-count-alone (the old ≥6 rule) misfired on camera-LCD close-ups, signboards in landscapes, and watermarked photos.
- OCR (`ocr_model.py`) runs **only** on the sidecar's indexing thread inside `worker._process_one` — never the Electron main process or the FastAPI request loop, so it can't freeze the UI (it does contend for CPU with a concurrent search). `preprocess_for_ocr()` caps the long edge at 2200px (large photos just slow the thread), applies CLAHE on the L channel (faint receipt/whiteboard text), and deskews via a projection-profile sweep that only fires 0.8°–12° with a confidence margin (won't rotate a landscape with a stray sign). Non-Latin scripts (Telugu, Devanagari, …) need a swapped RapidOCR recognition model — a bundling/size decision, not done.

### Licensing (M7) gating model
`require_active()` (a FastAPI dependency) gates three routes: `POST /search`, `POST /index/start`, and `DELETE /photos/{id}` (removing a duplicate — a "reclaim space" action is worth paying for; the groups/figure/keeper reasoning stay visible). Nothing else — browsing already-indexed people/places/moods/documents/collections/duplicates stays available on an expired trial. **Fails open by default**: `GET /license/status` returns `{"configured": false, "allowed": true}` whenever `LICENSING_SERVICE_URL` is unset, which is the case in every dev/test environment. Never assume licensing is enforced unless you've explicitly set that env var.

## Non-obvious gotchas (each cost real debugging time — don't reintroduce)

- **FTS5 external-content corruption**: deleting a rowid from `photos_fts` that was never actually inserted corrupts the whole SQLite file, not just a no-op. A plain `SELECT ... FROM photos_fts WHERE rowid=?` can't check existence either — external-content tables read through to the live row and report "found" regardless. `mark_indexed()` in `repository.py` guards this by checking `photos.ocr_text IS NOT NULL` first, and the DELETE must run *before* the UPDATE that overwrites `ocr_text` (order matters — reversed, it deletes based on the new text instead of the old one, leaving stale FTS entries).
- **`window.prompt()` doesn't show a dialog in Electron's renderer** — exists as a function, silently returns `null`. Use the `showNamePrompt()` in-page modal pattern in `renderer.js`, never `prompt()`.
- **Combining Electron's global `.hidden` class (`display:none !important`) with a component's own `.visible` show/hide toggle silently breaks it** — `!important` beats the higher-specificity `.visible` rule outright regardless of what the DOM/class state looks like. Bit `#startup-error-overlay` once; fixed by never giving an overlay both mechanisms.
- **CSS specificity across this file's bars**: several toolbar/panel rows use `margin: Npx var(--gutter) 0` (ID-selector rules) instead of `margin: Npx auto 0` — the former hard-pins to the viewport edge instead of centering with `.page`'s `max-width`, invisible until the window is wider than ~1450px. If you add a new full-width bar, copy an existing *correct* one (`#bulk-bar`, `#grid-toolbar`) rather than the header.
- **PyInstaller must be re-run after any backend dependency change**, including pure config/env swaps like the `onnxruntime` → `onnxruntime-directml` migration — `backend/dist/` isn't rebuilt automatically and electron-builder will silently package a stale (or missing) sidecar otherwise.

## Current state

Git-initialized, M1–M7 all built and manually verified. Soft-launch infra is live: `trial-service/` deployed to `api.getboxpick.com` (Razorpay **test** mode), landing page on `getboxpick.com`, unsigned installer + auto-update feed on `downloads.getboxpick.com`. Still open before a real launch: **code signing** (unsigned → SmartScreen warning), **live payment keys**, privacy policy / ToS. See `PRODUCTION_READINESS.md` for the full gap list.
