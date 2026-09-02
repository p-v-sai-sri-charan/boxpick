# Licensing & billing (M7)

14-day free trial, then a subscription (monthly or annual). Payments go through
**Stripe** for customers outside India and **Razorpay** for customers in India
(INR), auto-selected by the licensing worker; if only one provider is
configured, everyone uses it. This is the one part of BoxPick that isn't fully
offline by design — it needs an occasional network call to check
trial/subscription status. Everything else about the app (photo indexing,
search, faces, etc.) stays exactly as offline as it's always been; licensing
never touches photo data, filenames, or metadata — only a hashed device ID and,
once you subscribe, your email.

## Architecture

- **`trial-service/`** — a tiny Cloudflare Worker + D1 database. The only custom server BoxPick needs. It does two things: remembers when a device's trial started (so reinstalling can't reset the clock), and relays Stripe **and Razorpay** checkout/webhooks so the desktop app never holds a payment secret key. Provider selection, status normalisation and per-provider setup are in **`trial-service/BILLING.md`**; deployment in `trial-service/README.md`. The app calls provider-neutral endpoints (`/checkout {email, plan, provider?}` → `{url, provider}`, `/pricing`, `/license/status`) and never branches on which provider is in play.
- **`backend/app/licensing/`** — the Python side. `device_id.py` (hashed per-machine fingerprint), `client.py` (HTTP calls to the worker), `service.py` (the actual status logic: trial countdown, offline grace period, the `require_active()` gate).
- **Electron** — a dismissible trial-countdown banner, a paywall modal (Subscribe / Activate), wired to intercept the two gated actions (search, add-folder) client-side for a nicer UX than a raw 402 — the backend's own gate is the real enforcement either way.

## Fails open by default

**Until `LICENSING_SERVICE_URL` is set, nothing is gated at all.** `GET /license/status` returns `{"configured": false, "allowed": true}`, the trial banner never shows, and `/search`/`/index/start` work exactly as before M7. This is deliberate: every dev/test environment (including yours, right now, unless you've deployed `trial-service/`) runs fully unrestricted. Flip it on only once you're actually ready to enforce it.

## What's gated, what isn't

Per the original plan: an expired trial with no active subscription blocks **new search** (`POST /search`) and **new indexing** (`POST /index/start`) — nothing else. Browsing everything already indexed (people/places/moods/documents/collections/on-this-day/duplicates) stays fully available, and nothing already indexed or thumbnailed is ever touched. The idea is friction toward subscribing, not holding existing work hostage.

## Setting it up for real

1. Deploy `trial-service/` — see `trial-service/README.md` and `trial-service/BILLING.md` (Cloudflare account + a Stripe and/or Razorpay account, all free to start in test mode).
2. Set `LICENSING_SERVICE_URL` for the Python backend to the deployed worker's URL.
   - **Packaged app** — baked in as `DEFAULT_LICENSING_SERVICE_URL` in `electron/src/main/sidecar-manager.js` (`https://api.getboxpick.com`, the Worker's custom domain — see `trial-service/wrangler.toml`). Update that constant if it changes. Not wired to a settings UI yet; an env var of the same name still overrides it.
   - **Dev mode** — stays fail-open by default. Set `LICENSING_SERVICE_URL` in your shell before `npm start` to exercise the trial/paywall.
3. That's it — the trial countdown and paywall activate themselves the next time the app starts.

The worker is currently deployed in **Razorpay test mode** (`rzp_test_` keys, ₹299/mo · ₹2,999/yr test plans). Swap to live keys per `trial-service/BILLING.md` before charging real money, and keep `LICENSING_SERVICE_URL` unset in any build you don't want gated.

## Testing it yourself

```powershell
$env:LICENSING_SERVICE_URL = "http://127.0.0.1:9/"   # any unreachable address -- exercises the "configured but offline" path
cd electron
npm start
```

With a genuinely unreachable URL, `sync_on_startup()` can't register a trial with the server, so it falls back to a **provisional local trial_start** (today) — you'll see the full 14-day banner. To see the expired/paywall state without waiting 14 days, edit `%APPDATA%\aiphotoorg-electron\config.json`'s `license.trial_start` to something 15+ days in the past and relaunch. To restore normal (unconfigured) behavior, set `license` back to `null` in that file or just don't set `LICENSING_SERVICE_URL`.

Once `trial-service/` is actually deployed, point `LICENSING_SERVICE_URL` at the real `*.workers.dev` URL and the checkout/activate flow works against real (test-mode) Stripe — see `trial-service/README.md`'s curl examples for testing the worker in isolation first.

## Known limitations

- **Placeholder Stripe keys.** `trial-service/wrangler.toml` and this repo ship no real Stripe credentials — you provide your own via `wrangler secret put` (see `trial-service/README.md`). Nothing here works against real money until you do.
- **No settings UI for `LICENSING_SERVICE_URL` yet.** It's an env var / build-time constant for now, not something a user (or even you, post-install) can change from within the app. Fine for now since nobody's actually distributing a build with this turned on yet.
- **Activation is email-based, not account-based.** There's no BoxPick login system — "activate" just asks the licensing service "does this email have an active subscription," which is enough for a single-product consumer app but wouldn't scale to anything needing real user accounts.
- **The `/license/activate` and `/license/checkout` calls are synchronous network round-trips** from inside a FastAPI request handler using blocking `urllib` (not async) — fine at this scale (called rarely, by one user, not under load), but worth knowing if this code is ever reused somewhere with real concurrency.
- **No annual/monthly plan change or cancellation flow in-app** — that's handled entirely on Stripe's side (their customer portal), which the app doesn't currently link to. Worth adding a "Manage subscription" link (Stripe's Billing Portal API) once this is closer to a real launch.
- Consistent with the rest of this project: only tested on Windows so far. `device_id.py` has a macOS fallback (`IOPlatformUUID` via `ioreg`) written to match the original plan but never run.
