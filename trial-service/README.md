# BoxPick licensing service

A tiny Cloudflare Worker + D1 database — the only server BoxPick needs. It:

1. Remembers when a device's trial started (so reinstalling can't reset it) and how long it runs (`TRIAL_DAYS` var, default 14).
2. Relays checkout + webhooks for **Stripe and/or Razorpay** so the desktop app never holds a payment secret key.

No accounts, no dashboard, no business logic beyond that.

**Payment routing:** India → Razorpay (INR), elsewhere → Stripe (USD), detected
from Cloudflare's edge geo-IP. If only one provider's secrets are configured,
everyone uses that one. Full details + setup for each provider: **`BILLING.md`**.

## One-time setup

You'll need a [Cloudflare account](https://dash.cloudflare.com/sign-up) (free
tier is enough) and at least one of a [Stripe](https://dashboard.stripe.com/register)
or [Razorpay](https://dashboard.razorpay.com/signup) account.

```powershell
cd trial-service
npm install
npx wrangler login
```

### 1. Create the D1 database

```powershell
npm run db:create
```

Paste the printed `database_id` into `wrangler.toml`, then apply the schema:

```powershell
npm run db:migrate:remote
```

### 2. Deploy the worker

```powershell
npm run deploy
```

Note the `*.workers.dev` URL — that's `LICENSING_SERVICE_URL` for the backend.

### 3. Configure a payment provider (or both)

See **`BILLING.md`** for Stripe and Razorpay setup — products/plans, API keys,
webhook endpoints, and the exact `wrangler secret put` commands.

- Stripe webhook: `https://<worker>/stripe/webhook`
- Razorpay webhook: `https://<worker>/razorpay/webhook`

### 4. Point the app at it

Set `LICENSING_SERVICE_URL` (the `*.workers.dev` URL) as an env var for the
Python backend — see `../LICENSING.md`. **Until this is set, the app runs
completely unrestricted** — no trial countdown, no paywall. That's intentional:
licensing fails open when unconfigured.

## Local dev

```powershell
npm run db:migrate:local
npm run dev
```

`wrangler dev` runs the worker against a local D1 replica. Point the backend's
`LICENSING_SERVICE_URL` at the printed `http://127.0.0.1:8787`. Webhooks won't
reach localhost without a tunnel — use each provider's dashboard "test webhook"
tool, or `stripe listen --forward-to localhost:8787/stripe/webhook`.

## Tests

```powershell
npm test
```

Pure-function coverage: provider resolution (the routing table), status
normalisation for both providers, and both webhook signature verifiers +
parsers. No network, no wrangler — safe for CI.

## Testing the endpoints directly

`device_id` must be a 64-char hex string (the app sends a SHA-256). Anything
else 400s.

```powershell
curl -X POST https://<worker>.workers.dev/trial/register -H "Content-Type: application/json" -d "{\"device_id\": \"0000000000000000000000000000000000000000000000000000000000000001\"}"
curl "https://<worker>.workers.dev/trial/status?device_id=0000000000000000000000000000000000000000000000000000000000000001"
curl "https://<worker>.workers.dev/providers"
curl "https://<worker>.workers.dev/pricing"
curl -X POST https://<worker>.workers.dev/checkout -H "Content-Type: application/json" -d "{\"email\": \"you@example.com\", \"plan\": \"monthly\"}"
curl "https://<worker>.workers.dev/license/status?email=you@example.com"
```
