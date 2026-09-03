# BoxPick landing page

Single self-contained static page (`index.html` — inline CSS/JS, no build step).
Deployed to **Cloudflare Pages** at **getboxpick.com**.

**Positioning:** leads with the duplicate finder + reclaimable space, then OCR
document search. Offline/private is a supporting trust section below the fold,
not the headline — the "private offline photo search" claim is already crowded
(digiKam, PhotoCHAT AI, Mylio). Section order is deliberate; the "Why not a
free tool" section exists to convert people comparing against digiKam.

Files:
- `index.html` — the page (inline CSS/JS; JSON-LD for `SoftwareApplication` + `FAQPage` + `Organization` in the `<head>`)
- `_redirects` — www → apex, `/download` → installer (Pages reads this)
- `_headers` — security headers + cache-control (Pages reads this)
- `robots.txt`, `sitemap.xml` — SEO. `sitemap.xml` lists just `/` (single page); update if that changes.
- `favicon.png`, `logo.png` — icon + OG image

## Deploy

```bash
# one-time: create the Pages project (from the repo root)
npx wrangler pages project create boxpick --production-branch main

# deploy the landing/ directory
npx wrangler pages deploy landing --project-name boxpick
```

Then in the Cloudflare dashboard → Pages → boxpick → **Custom domains**, add
`getboxpick.com` and `www.getboxpick.com` (Cloudflare provisions DNS + TLS).

Or connect the GitHub repo in the dashboard with **build output = `landing`**,
no build command — every push to `main` redeploys.

## Still to fill in

1. **OG image.** `logo.png` (the app icon) is used as the social preview —
   fine, but a purpose-built 1200×630 image would preview better.
2. **Real prices.** The pricing section and the JSON-LD `offers` hardcode
   $4.99 / $44.99 / $89 USD. Keep them in sync with the actual Stripe/Razorpay
   amounts; INR is only described ("shown at checkout"), not stated. **The
   Lifetime $89 tier is on the page but not yet in the billing backend** —
   `trial-service/` has no lifetime product/price. Wire that up (a one-time
   Stripe Payment Link / Razorpay one-time order + a `status='lifetime'` row)
   before pointing anyone at it, or the Lifetime button will 404 at checkout.
3. **Trial length** is written as "3 days" in the copy *and* the FAQ JSON-LD.
   The real value is the worker's `TRIAL_DAYS` (`../trial-service/`) — if you
   change it there, update this page too (it's just marketing copy, not wired).
4. **`version` / installer size** in the `SoftwareApplication` JSON-LD
   (`softwareVersion`, `fileSize`) — bump when they change.

## The domain, end to end

`getboxpick.com` (Cloudflare registrar) hosts:

| Subdomain | Points at |
|---|---|
| `getboxpick.com`, `www` | this Pages project |
| `api.getboxpick.com` | the licensing Worker (`trial-service/`, custom domain in `wrangler.toml`) |
| `models.getboxpick.com` | R2 bucket `boxpick-models` — serves the CLIP model files (see `../MODELS.md`) |
| `downloads.getboxpick.com` | same R2 bucket — serves the installer + `latest.yml` auto-update feed |
| `hello@getboxpick.com` | Resend for sending (SPF/DKIM), Cloudflare Email Routing for receiving |

## Local preview

```bash
python3 -m http.server -d landing 8080   # http://localhost:8080
```
