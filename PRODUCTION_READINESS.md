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
- [ ] **PENDING — Never tested on a clean machine.** The single biggest risk-retirement step in the original plan (M4) — installing on a machine with no Python, no dev tools — has never actually happened. Everything so far has run against this dev environment's venv.
- [ ] **PENDING — HEIC/iPhone photos untested in the frozen build.** Flagged as a packaging risk in the original plan — `pillow-heif`'s native binary bundling has never been verified outside the dev venv.

## 3. Code signing

Unsigned installers train users to click through security warnings — or not download at all.

- [ ] **BLOCKED — No Windows Authenticode certificate.** Needs purchasing (~$100–400/yr from DigiCert, SSL.com, SignPath, etc.) and wiring into `electron-builder.yml`'s `win.certificateFile`. Until then, every install triggers a Windows SmartScreen warning — and reputation only builds after real download volume, so the first stretch will look scary regardless.
- [ ] **BLOCKED — macOS: no build, no signing, no notarization.** Needs an actual Mac (PyInstaller doesn't cross-compile) and an active Apple Developer Program membership ($99/yr). This is the single largest remaining chunk of net-new work if macOS is a launch requirement, not a v1.1.

## 4. Branding assets

It currently installs with Electron's default icon.

- [ ] **BLOCKED — No app icon.** No `icon:` set anywhere in `electron-builder.yml` — needs a real `.ico` (Windows) and eventually `.icns` (macOS). Small effort, but a default-icon installer reads as unfinished the moment someone sees it in their taskbar.

## 5. Licensing & payments

The code is done (M7). Nothing is deployed. It's currently unrestricted by design.

- [ ] **NEEDS YOUR ACCOUNT — Deploy `trial-service/`.** A Cloudflare account (free tier) and a D1 database — see `trial-service/README.md` for the exact commands.
- [ ] **NEEDS YOUR ACCOUNT — Real Stripe account, live-mode keys.** Product + two recurring prices ($4.99/mo, $44.99/yr), webhook endpoint pointed at the deployed worker. Currently only wired against placeholder env vars.
- [ ] **NEEDS A DECISION — Set `LICENSING_SERVICE_URL` for the shipped build.** Not wired to a settings UI yet — it's a launch-time constant. Until it's set, every install runs fully unrestricted, on purpose. Flip it on only once the steps above are live.
- [x] **DONE — Trial countdown, paywall, activation flow.** Built and verified end-to-end: 14-day trial, offline grace period, Stripe Checkout handoff, email-based activation. Gates only new search/indexing — nothing already indexed is ever locked.

## 6. Legal & support

You're about to collect emails and charge a card. This isn't optional once that's true.

- [ ] **BLOCKED — No privacy policy or terms of service.** Even a short, honest one — "photos never leave your device; only email/device-hash for licensing does" is true and is your actual selling point, but it needs to be a real published page, not just something the app says in-app.
- [ ] **NEEDS A DECISION — Support channel & refund policy.** A real inbox for the diagnostic reports the app already generates, and a stated refund policy (Stripe will ask for one).

## 7. Distribution & updates

There's nowhere to send someone who wants to download this yet.

- [ ] **BLOCKED — No download page.** A GitHub Releases page is the fastest zero-cost option; a simple landing page is the more credible one. Either way, "Share App"'s mailto invite currently has nowhere real to point people.
- [ ] **NEEDS A DECISION — Auto-update publish target.** `electron-updater` is wired (`main.js`) but inert — add a `publish:` block to `electron-builder.yml` once you know where builds live. Without it, every future fix means asking users to manually reinstall.

## 8. Not blocking, worth knowing

Real product tradeoffs made deliberately this build — not oversights, but worth your eyes open.

- **BY DESIGN — No crash telemetry.** A privacy-first call, not an accident — but it means support depends entirely on users manually sending the diagnostic report the app already builds for them.
- **BY DESIGN — No index backup/export.** Original photos are never touched, but a disk failure loses face-naming and collections work with no recovery path beyond re-doing it. Worth documenting the manual backup location (`%APPDATA%\BoxPick\library.db`) somewhere a user will find it.
- **BY DESIGN — GPU acceleration is partial.** DirectML works for search; the image encoder (the throughput-critical half, for indexing) falls back to CPU on every DirectML build tested — an upstream limitation, not a bug here. Safe, just slower than "GPU mode" implies on paper.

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
5. **Add signing config, rebuild signed** — once the certificate is in hand, via `win.certificateFile` / `win.certificatePassword` in `electron-builder.yml`.
6. **Publish the installer, wire auto-update** — GitHub Releases or your own host, then a matching `publish:` block so future updates reach existing installs automatically.
7. **Soft-launch to a small group first** — watch for SmartScreen friction and antivirus false-positives (common for new, low-reputation signed binaries) before a wider push.

---

See `RUNNING.md` and `LICENSING.md` in the repo for the detailed how-to behind each item above.
