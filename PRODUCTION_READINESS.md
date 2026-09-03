# BoxPick — Production Readiness

Every M1–M7 feature is built and working. This is everything standing between that and a real, paying customer downloading it. Most of it is account setup only you can do, not code.

**Status: not ready to ship yet** — not because of missing features, but because the installer can't currently even be *built* (the frozen backend hasn't been repackaged since the DirectML change), nothing is signed, there's no icon, and licensing has no live Stripe/Cloudflare account behind it.

- Milestones built: **7 / 7**
- Blocking gaps: **6**
- Needs your accounts/decisions: **5**
- Git commits: **0**

---

## 1. Source control

Nothing today is safe against a bad edit or a lost machine.

- [ ] **BLOCKED — No git repository exists.** The whole project — six milestones of work — has never been committed. No history, no rollback, no tags. This should happen before anything else here, and definitely before moving to a new laptop.
  ```powershell
  # from the repo root
  git init
  git add .
  git commit -m "BoxPick v1: M1-M7 complete"
  ```

## 2. Build & package

The installer literally cannot be produced in its current state.

- [ ] **BLOCKED — No frozen backend build.** `backend/dist/boxpick-backend` doesn't exist — it's what `electron-builder` copies in as `extraResources`. Nothing has been rebuilt since the `onnxruntime` → `onnxruntime-directml` swap. A stale or missing build means `npm run dist:win` fails outright.
- [x] **FIXED — `sqlite-vec` was missing from `requirements.txt`.** `repository.py` imports it and `pyinstaller.spec` bundles its `vec0.dll` — the spec would have failed to parse without it. Added (`sqlite-vec==0.1.9`).
- [ ] **NEEDS YOUR ACCOUNT — Host the CLIP model files (~580 MB).** They're no longer in the installer — the app downloads them on first launch against `backend/models-manifest.json`. Upload the two `.onnx` files to Cloudflare R2 (or GitHub Releases / the VPS) and set the manifest `baseUrl`. See `MODELS.md`. Cuts the installer from ~1.2 GB to ~650 MB.
- [ ] **PENDING — Never tested on a clean machine.** The single biggest risk-retirement step (M4) — installing on a machine with no Python, no dev tools, then letting it download models on first run — has never happened. Watch for: `onnxruntime-directml` provider DLLs (may need `collect_dynamic_libs("onnxruntime")` in the spec), `pillow_heif` / `cv2` / `sqlite_vec` native binaries, and the first-run model download UX.
- [ ] **PENDING — HEIC/iPhone photos untested in the frozen build.** `pillow-heif`'s native binary bundling has never been verified outside the dev venv.

## 3. Code signing

Unsigned installers train users to click through security warnings — or not download at all.

- [ ] **NEEDS A CERT — Windows signing is wired, waiting on the certificate.** The pipeline is built: `electron/build/azure-sign.js` (electron-builder `win.sign` hook, no-ops locally / signs in CI) + `.github/workflows/release.yml` (tag-triggered build → sign → R2 upload → GitHub Release). What's left is buying a cert and adding the secrets. **Recommended: Azure Trusted Signing (~$10/mo, CI-native, no hardware token).** Full walkthrough incl. cert tradeoffs (EV no longer grants instant SmartScreen reputation), Azure setup, and the Certum fallback: **`SIGNING.md`**. Reputation still builds over download volume once signed, so keep the landing page's SmartScreen callout up until a clean-machine test confirms the prompt is gone.
- [ ] **BLOCKED — macOS: no build, no signing, no notarization.** Needs an actual Mac (PyInstaller doesn't cross-compile) and an active Apple Developer Program membership ($99/yr). This is the single largest remaining chunk of net-new work if macOS is a launch requirement, not a v1.1.

## 4. Branding assets

It currently installs with Electron's default icon.

- [ ] **BLOCKED — No app icon.** No `icon:` set anywhere in `electron-builder.yml` — needs a real `.ico` (Windows) and eventually `.icns` (macOS). Small effort, but a default-icon installer reads as unfinished the moment someone sees it in their taskbar.

## 5. Licensing & payments

The code is done (M7). Nothing is deployed. It's currently unrestricted by design.

- [ ] **NEEDS YOUR ACCOUNT — Deploy `trial-service/`.** A Cloudflare account (free tier) and a D1 database — see `trial-service/README.md` for the exact commands.
- [ ] **NEEDS YOUR ACCOUNT — Payment provider(s), live keys.**
  - **Stripe** (non-India, USD): product + two recurring prices, webhook → `/stripe/webhook`.
  - **Razorpay** (India, INR): two Subscription Plans, API keys, webhook → `/razorpay/webhook`. *Razorpay account activation (business KYC) takes 2–7 business days — start it now; recurring also needs RBI e-mandate to be enabled on the account.*
  - Configure either or both — the worker routes India→Razorpay / rest→Stripe, or sends everyone to whichever single provider is set. Setup for each: `trial-service/BILLING.md`.
- [ ] **NEEDS A DECISION — INR price points.** Razorpay Plan amounts are set on the Plan itself (not code). Pick India pricing (typically well below a straight USD→INR conversion). *(Test plans currently ₹299/mo · ₹2,999/yr.)*
- [ ] **OPTIONAL — Subscription confirmation email.** Worker sends "your subscription is active" via Resend when `EMAIL_API_KEY` + `EMAIL_FROM` are set (verified sender domain needed — DNS/SPF/DKIM, takes a bit). Unset = no email sent. See `trial-service/BILLING.md`.
- [x] **DONE — Install tracking.** First-run profile (name/email/phone) + app version + OS is pushed to the worker's `installs` table. `GET /stats` (with `ADMIN_TOKEN`) returns install / trial / subscription counts.
- [ ] **NEEDS A DECISION — Set `LICENSING_SERVICE_URL` for the shipped build.** Not wired to a settings UI yet — it's a launch-time constant. Until it's set, every install runs fully unrestricted, on purpose. Flip it on only once the steps above are live.
- [x] **DONE — Trial countdown, paywall, activation flow (Stripe + Razorpay).** Built and verified: server-controlled trial length (`TRIAL_DAYS` var, default 14), offline grace period, provider-neutral checkout handoff, email-based activation, region-aware pricing in the paywall with a currency toggle. Worker has pure-function tests (`npm test` in `trial-service/`). Gates only new search/indexing — nothing already indexed is ever locked. End-to-end run against Razorpay test-mode keys done.
- [x] **DONE — Licensing hardening.** Local `license` cache is HMAC-signed (tamper → `state: "tampered"`); clock-rollback guard (`_max_seen`, 26 h slack); no fabricated offline trial (3-day `SETUP_GRACE_DAYS` then `setup_incomplete`); reinstall can't reset the trial (worker keys on hashed device_id); worker rejects non-64-hex device_ids and gates `/install/register` on the `CLIENT_TOKEN` header. All obfuscation-grade — raises the bar past casual cracking, not past a disassembler. **Before flipping `LICENSING_SERVICE_URL` on: `wrangler secret put CLIENT_TOKEN` (= `client.py::_CLIENT_TOKEN`), confirm `TRIAL_DAYS`, `wrangler secret put ADMIN_TOKEN`, `npm run deploy`.** See `LICENSING.md` § Anti-tamper.

## 6. Legal & support

You're about to collect emails and charge a card. This isn't optional once that's true.

- [ ] **BLOCKED — No privacy policy or terms of service.** Even a short, honest one — "photos never leave your device; only email/device-hash for licensing does" is true and is your actual selling point, but it needs to be a real published page, not just something the app says in-app.
- [ ] **NEEDS A DECISION — Support channel & refund policy.** A real inbox for the diagnostic reports the app already generates, and a stated refund policy (Stripe will ask for one).

## 7. Distribution & updates

There's nowhere to send someone who wants to download this yet.

- [ ] **BLOCKED — No download page.** A GitHub Releases page is the fastest zero-cost option; a simple landing page is the more credible one. Either way, "Share App"'s mailto invite currently has nowhere real to point people.
- [x] **DONE — Auto-update.** `electron-updater` is wired (`src/main/index.js`) with `publish: generic` → `https://downloads.getboxpick.com` (the same R2 bucket that already serves the installer). `npm run dist:win` emits `latest.yml` + `.exe.blockmap` next to the installer; upload all three with `trial-service/scripts/upload-r2.mjs`. On launch the app checks `latest.yml`, downloads a newer build in the background, and installs it on the next quit — the user just restarts. No code signing needed (sha512 integrity check). A "Update downloaded — restart to apply" status message shows when it's staged. **Every release must bump `version` in `electron/package.json`** or the feed won't advertise it.

## 8. Not blocking, worth knowing

Real product tradeoffs made deliberately this build — not oversights, but worth your eyes open.

- **BY DESIGN — No crash telemetry.** A privacy-first call, not an accident — but it means support depends entirely on users manually sending the diagnostic report the app already builds for them.
- **BY DESIGN — No index backup/export.** Original photos are never touched, but a disk failure loses face-naming and collections work with no recovery path beyond re-doing it. Worth documenting the manual backup location (`%APPDATA%\BoxPick\library.db`) somewhere a user will find it.
- **BY DESIGN — GPU acceleration is partial.** DirectML works for search; the image encoder (the throughput-critical half, for indexing) falls back to CPU on every DirectML build tested — an upstream limitation, not a bug here. Safe, just slower than "GPU mode" implies on paper.
- **DONE — Duplicate-hash backfill moved off the request path.** `DuplicateMaintenance` (`app/indexing/dup_maintenance.py`) is a daemon thread started in `create_app()`; `GET /duplicates` returns immediately with a `preparing` progress block. The `near` tier now uses a BK-tree (`app/indexing/bktree.py`) — no photo-count ceiling.
- **PENDING — `similar` (CLIP) duplicate tier is still O(n²).** Chunked numpy matmul over every embedding pair — ~1–2 s at 50k photos, quadratic after. The `sqlite-vec` `embeddings` table already in the DB can do bounded-distance KNN instead; swap it in if anyone hits a library where the Duplicates view lags. Not blocking a launch aimed at ≤50k-photo libraries.
- **PENDING — RAW files aren't indexed.** `config.IMAGE_EXTENSIONS` is JPEG/PNG/HEIC/HEIF/TIFF/WEBP only. Adding `.cr2/.cr3/.nef/.arw/.dng/.raf/.orf/.rw2` needs a decoder — `rawpy` (libraw) is the standard choice — plus PyInstaller bundling of the native lib and a clean-machine verify (same risk class as `pillow-heif`). The `capture` duplicate tier already computes the EXIF signature that pairs a RAW with its out-of-camera JPEG; it only needs the RAW in the library. Decide before launch whether RAW support is v1 or v1.1 — photographers are a natural early audience and will expect it.

---

## The actual deploy sequence

Once phases 1–6 above are cleared, this is the order of operations:

1. **Rebuild the frozen backend** — picks up the DirectML swap and every change since the last freeze.
   ```powershell
   cd backend
   .\venv\Scripts\python -m PyInstaller pyinstaller.spec --noconfirm
   ```
2. **Smoke-test the unpacked build** before wrapping it in an installer — catches a bad freeze early.
   ```powershell
   cd ..\electron
   npm run dist:win
   # launch electron\release\win-unpacked\BoxPick.exe directly
   ```
3. **Test the real installer on a clean VM** — no Python, no dev tools, no prior BoxPick install. This is the step that's never once been done.
4. **Deploy `trial-service/` and set live Stripe keys** — per `trial-service/README.md`. Test in Stripe *test mode* end-to-end before flipping to live keys.
5. **Get a signing cert + add CI secrets** — signing config already committed; see `SIGNING.md`. Then releases are `git tag vX.Y.Z && git push --tags`.
6. **Publish the installer, wire auto-update** — GitHub Releases or your own host, then a matching `publish:` block so future updates reach existing installs automatically.
7. **Soft-launch to a small group first** — watch for SmartScreen friction and antivirus false-positives (common for new, low-reputation signed binaries) before a wider push.

---

See `RUNNING.md` and `LICENSING.md` in the repo for the detailed how-to behind each item above.
