# Billing architecture — Stripe + Razorpay

The licensing worker relays checkout and webhooks for **two** payment
providers. The desktop app never knows or cares which one is used — it calls
`/checkout` and `/license/status` and gets provider-neutral responses.

## Which provider a customer gets

`src/lib/provider.js::resolveProvider`:

| Situation | Provider |
|---|---|
| Both Stripe + Razorpay secrets set, request from India (`request.cf.country === "IN"`) | **Razorpay** (INR) |
| Both set, request from anywhere else (or geo unknown) | **Stripe** (USD) |
| Only Razorpay secrets set | **Razorpay for everyone** |
| Only Stripe secrets set | **Stripe for everyone** |
| Neither set | `/checkout` → 503; the app stays fully unrestricted (fail-open) |
| `provider` explicitly passed to `/checkout` or `/pricing` | that one, *if it's configured* |

Country comes from Cloudflare's edge geo-IP, free and automatic. The app's
paywall shows a "Pay in USD / Pay in INR instead" toggle that sets the
explicit `provider` override for people who need the other one (Indian card
abroad, or someone who wants to be billed in USD).

## Status normalisation

Each provider has its own subscription-status vocabulary. `src/lib/status.js`
collapses both into four states; **only `active` unlocks the app**:

| Normalised | Stripe | Razorpay |
|---|---|---|
| `active` | `active`, `trialing` | `active`, `authenticated` |
| `past_due` | `past_due`, `unpaid` | `pending`, `halted` |
| `canceled` | `canceled`, `incomplete_expired` | `cancelled`, `completed`, `expired` |
| `pending` | `incomplete` | `created` |

`subscriptions.status` in D1 always stores the normalised value.

## Setup

### Common

```bash
cd trial-service
npm install
npx wrangler login
npm run db:create              # paste database_id into wrangler.toml
npm run db:migrate:remote
npm run deploy                 # note the *.workers.dev URL
```

### Stripe (non-India, USD) — optional

Create a product with monthly + annual **recurring** prices, then:

```bash
npx wrangler secret put STRIPE_SECRET_KEY        # sk_live_... / sk_test_...
npx wrangler secret put STRIPE_PRICE_MONTHLY     # price_...
npx wrangler secret put STRIPE_PRICE_ANNUAL      # price_...
npx wrangler secret put STRIPE_WEBHOOK_SECRET    # whsec_... (after adding the webhook)
```

Webhook endpoint: `https://<worker>/stripe/webhook`
Events: `checkout.session.completed`, `customer.subscription.updated`, `customer.subscription.deleted`

### Razorpay (India, INR) — optional

1. **Create two Plans** (Razorpay Dashboard → Subscriptions → Plans), one
   monthly and one annual, in INR, with the amounts you want to charge
   Indian customers (set these directly on the Plan — the worker reads them
   back for the `/pricing` endpoint). Note each `plan_...` id.
2. **API keys** (Dashboard → Settings → API Keys): `rzp_live_...` / `rzp_test_...` + secret.
3. **Webhook** (Dashboard → Settings → Webhooks): URL `https://<worker>/razorpay/webhook`,
   set a secret, subscribe to: `subscription.activated`, `subscription.charged`,
   `subscription.pending`, `subscription.halted`, `subscription.cancelled`,
   `subscription.completed`.

```bash
npx wrangler secret put RAZORPAY_KEY_ID
npx wrangler secret put RAZORPAY_KEY_SECRET
npx wrangler secret put RAZORPAY_PLAN_MONTHLY
npx wrangler secret put RAZORPAY_PLAN_ANNUAL
npx wrangler secret put RAZORPAY_WEBHOOK_SECRET
```

> Razorpay recurring subscriptions rely on RBI e-mandate / UPI AutoPay — the
> customer authorises a mandate on the hosted `short_url` page; the first
> `subscription.charged` (or `subscription.activated`) is what flips the D1
> row to `active`. `subscription.pending`/`halted` mean a renewal charge is
> failing — treated as *not* active, matching Stripe's `past_due`.

### Point the app at it

Set `LICENSING_SERVICE_URL` for the Python backend to the worker URL (see
`../LICENSING.md`). Until then the app runs unrestricted.

## Install tracking + confirmation email

- **`POST /install/register`** `{device_id, name?, email?, phone?, app_version?, platform?}`
  — upserts a row in the `installs` table (keyed by hashed `device_id`). The
  backend calls this after the first-run profile modal and again on startup.
  This is the install count and the address book for the confirmation email.
- **`GET /stats`** (send `x-admin-token: <ADMIN_TOKEN>`) — `{installs,
  installs_with_email, trials, subscriptions:[{provider,status,n}]}`.
- **Confirmation email** — when a webhook marks a subscription `active`, the
  worker sends a one-time "your subscription is active" email to that address
  (name pulled from `installs`). Requires **Resend**:
  ```
  npx wrangler secret put EMAIL_API_KEY      # re_... from resend.com
  npx wrangler secret put EMAIL_FROM         # "BoxPick <hello@yourdomain.com>" (verified sender)
  ```
  Unset → the send is a silent no-op. `subscriptions.confirmation_sent_at`
  makes it idempotent across duplicate webhooks.
- **`ADMIN_TOKEN`** secret — any random string; only guards `/stats`
  (timing-safe compared).

## Hardening knobs

- **`TRIAL_DAYS`** — plain var (set in `wrangler.toml` under `[vars]`, or
  `wrangler secret put`). Trial length in days, default 14, capped 365. The
  worker returns it as `trial_days` from `/trial/register` + `/trial/status`;
  the app applies it on next launch. **Change it here, not in the app** — no
  rebuild needed.
- **`CLIENT_TOKEN`** secret — must equal
  `backend/app/licensing/client.py::_CLIENT_TOKEN`. When set, `/install/register`
  requires the `X-BoxPick-Client` header to match (drops drive-by internet
  spam). Unset → the check is skipped. Trivially extractable from the frozen
  binary; it only filters random traffic, not a determined attacker.
- **`device_id` validation** — `/trial/register`, `/trial/status`,
  `/install/register` reject anything that isn't 64-hex (the app's SHA-256
  device id). Install fields are length-clipped before the DB write.
- The **local license cache is HMAC-signed** on the app side (tamper +
  clock-rollback guards) — see `../LICENSING.md` § Anti-tamper.

## Endpoints

| Method | Path | Notes |
|---|---|---|
| POST | `/trial/register` `{device_id}` | idempotent, returns `{trial_start, trial_days}`; `device_id` must be 64-hex |
| GET | `/trial/status?device_id=` | `{trial_start, trial_days}` or 404 |
| POST | `/install/register` | upsert install profile; `{ok:true}` |
| GET | `/stats` | counts (needs `x-admin-token`) |
| GET | `/pricing[?provider=]` | `{provider, currency, monthly, annual}` |
| POST | `/checkout` `{email, plan, provider?}` | `{url, provider}` |
| GET | `/checkout/success` · `/checkout/cancel` | static HTML |
| POST | `/stripe/webhook` · `/razorpay/webhook` | signature-verified; fires confirmation email |
| GET | `/license/status?email=` | `{status, plan, current_period_end, provider}` or `{status:"none"}` |
| GET | `/providers` | `{stripe, razorpay}` booleans (debug) |

## Migrating an already-deployed DB

`schema.sql` uses `CREATE TABLE IF NOT EXISTS`, so it won't add the new
`installs` table or the `subscriptions.confirmation_sent_at` column to a DB
that predates them. Pre-launch (test data only), just recreate:

```
npx wrangler d1 execute boxpick-licensing --remote --command "DROP TABLE IF EXISTS subscriptions; DROP TABLE IF EXISTS trials; DROP TABLE IF EXISTS installs;"
npx wrangler d1 execute boxpick-licensing --remote --file=./schema.sql
```

## Tests

```bash
npm test          # pure-function: resolveProvider table, status maps,
                  # both webhook signature verifiers, both webhook parsers
```

Webhook + real checkout still need test-mode keys and a tunnel / the
providers' dashboard test tools — the CI-safe layer is the pure functions.
