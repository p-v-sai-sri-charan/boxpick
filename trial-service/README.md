# BoxPick licensing service

A tiny Cloudflare Worker + D1 database. This is the only server BoxPick needs — it does two things:

1. Remembers when a device's 14-day trial started (so reinstalling the app can't reset it).
2. Relays Stripe checkout/webhooks so the desktop app never holds your Stripe secret key.

No accounts, no dashboard, no business logic beyond that — everything else about billing is Stripe's problem.

## One-time setup

You'll need: a [Cloudflare account](https://dash.cloudflare.com/sign-up) (free tier is enough) and a [Stripe account](https://dashboard.stripe.com/register).

```powershell
cd trial-service
npm install
npx wrangler login
```

### 1. Create the D1 database

```powershell
npm run db:create
```

This prints a `database_id` — paste it into `wrangler.toml` in place of `REPLACE_WITH_YOUR_D1_DATABASE_ID`. Then apply the schema:

```powershell
npm run db:migrate:remote
```

### 2. Create the Stripe products/prices

In the [Stripe Dashboard](https://dashboard.stripe.com/test/products) (test mode to start):

- Create a product ("BoxPick Subscription") with two **recurring** prices:
  - Monthly: $4.99/mo
  - Annual: $44.99/yr
- Copy each price's ID (`price_...`).

### 3. Deploy the worker

```powershell
npm run deploy
```

Note the `*.workers.dev` URL it prints — that's `LICENSING_SERVICE_URL` for the backend (see below).

### 4. Set secrets

```powershell
npx wrangler secret put STRIPE_SECRET_KEY
npx wrangler secret put STRIPE_PRICE_MONTHLY
npx wrangler secret put STRIPE_PRICE_ANNUAL
```

Paste the Stripe secret key (`sk_test_...`) and the two price IDs from step 2 when prompted.

### 5. Wire the Stripe webhook

In the Stripe Dashboard → Developers → Webhooks → **Add endpoint**:

- URL: `https://<your-worker>.workers.dev/stripe/webhook`
- Events to send: `checkout.session.completed`, `customer.subscription.updated`, `customer.subscription.deleted`

Copy the webhook's **signing secret** (`whsec_...`) and set it:

```powershell
npx wrangler secret put STRIPE_WEBHOOK_SECRET
```

### 6. Point the app at it

Set `LICENSING_SERVICE_URL` (the `*.workers.dev` URL from step 3) as an environment variable for the Python backend — see `../LICENSING.md` for exactly where. **Until this is set, the app runs completely unrestricted** — no trial countdown, no paywall, nothing gated. That's intentional: licensing fails open when unconfigured, so development/testing never gets blocked by a half-set-up billing pipeline.

## Local dev

```powershell
npm run db:migrate:local
npm run dev
```

`wrangler dev` runs the worker locally against a local D1 replica. Point the backend's `LICENSING_SERVICE_URL` at the printed `http://127.0.0.1:8787` to test end-to-end without touching the deployed instance. Stripe webhooks won't reach localhost without a tunnel (e.g. `stripe listen --forward-to localhost:8787/stripe/webhook` via the Stripe CLI) — use test-mode Checkout and the Stripe CLI's webhook forwarding for a full local loop.

## Testing the endpoints directly

```powershell
curl -X POST https://<your-worker>.workers.dev/trial/register -H "Content-Type: application/json" -d "{\"device_id\": \"test123\"}"
curl "https://<your-worker>.workers.dev/trial/status?device_id=test123"
curl -X POST https://<your-worker>.workers.dev/checkout -H "Content-Type: application/json" -d "{\"email\": \"you@example.com\", \"plan\": \"monthly\"}"
curl "https://<your-worker>.workers.dev/license/status?email=you@example.com"
```
