# BoxPick landing page

Single self-contained static page (`index.html` — inline CSS/JS, no build step).
Deployed to **Cloudflare Pages** at **getboxpick.com**.

Files:
- `index.html` — the page
- `_redirects` — www → apex, `/download` → installer (Pages reads this)
- `_headers` — basic security headers (Pages reads this)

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

1. **Download link.** `index.html` has `DOWNLOAD_URL = null` near the bottom of
   the `<script>`; every "Download" button shows a *coming soon* state until
   it's set. Point it at the GitHub Release asset (or `getboxpick.com/download`
   once `_redirects` targets a real file). There is **no signed installer
   yet** — see `../PRODUCTION_READINESS.md`.
2. **`support@` / `hello@` inbox.** The footer links `mailto:hello@getboxpick.com`.
   Set up Cloudflare Email Routing (free) to forward it to a real inbox.
3. **OG image** — none set; add one for nicer link previews.

## The domain, end to end

`getboxpick.com` (Cloudflare registrar) hosts:

| Subdomain | Points at |
|---|---|
| `getboxpick.com`, `www` | this Pages project |
| `api.getboxpick.com` | the licensing Worker (`trial-service/`, custom domain in `wrangler.toml`) |
| `models.getboxpick.com` | the R2 bucket serving the CLIP model files (see `../MODELS.md`) |
| `hello@getboxpick.com` | Resend for sending (SPF/DKIM), Cloudflare Email Routing for receiving |

## Local preview

```bash
python3 -m http.server -d landing 8080   # http://localhost:8080
```
