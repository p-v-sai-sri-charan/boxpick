# AI model files & first-run download

The two CLIP ONNX files are ~580 MB together — too big to commit (GitHub's
100 MB limit) and enough to bloat the installer. They are **not** shipped in
the `.exe`; the app downloads them once on first launch.

| File | ~Size | Where it lives |
|---|---|---|
| `clip_image_encoder.onnx` | 352 MB | downloaded on first run |
| `clip_text_encoder.onnx` | 254 MB | downloaded on first run |
| `models/faces/*` (yunet, sface) | 38 MB | bundled in the installer |
| `models/tokenizer/*` | 1 MB | bundled in the installer |

## How it works

- `backend/models-manifest.json` (committed, tiny) lists the external files
  with their SHA-256, byte size, and a `baseUrl` to fetch them from.
- `electron/electron-builder.yml` bundles everything in `backend/models/`
  **except** the two big `.onnx` files, plus the manifest.
- On launch, `electron/src/main/model-manager.js::ensureModels()`:
  1. In dev with a full `backend/models/`, just uses it — no download.
  2. Otherwise: mirrors the small bundled models into
     `%APPDATA%/BoxPick/models/`, then for each manifest file checks
     `%APPDATA%/BoxPick/models/<name>` against the SHA-256 and downloads it
     (with a progress bar — `#model-setup-overlay`) if missing/mismatched.
  3. Returns that directory; the sidecar is spawned with `MODELS_DIR` set to it.
- App updates never re-download — the files are keyed by content hash and
  `modelsVersion`. Bump `MODELS_VERSION` in `build_models_manifest.py` only
  when the model files themselves change.

## Publishing the models (one-time, per model change)

1. Regenerate the ONNX files if needed:
   ```
   cd backend
   .\venv\Scripts\python scripts\export_clip_to_onnx.py
   ```
2. Build the manifest with the real host URL:
   ```
   .\venv\Scripts\python scripts\build_models_manifest.py --base-url https://<your-model-host>/
   ```
3. Upload `clip_image_encoder.onnx` and `clip_text_encoder.onnx` to that host.
4. Commit the updated `backend/models-manifest.json`.
5. Build the app (the manifest is bundled into the installer).

### Recommended host: Cloudflare R2

Free egress, and you already have a Cloudflare account.

```
# once
npx wrangler r2 bucket create boxpick-models
# enable public access (dashboard: R2 > boxpick-models > Settings > Public
# access) -> gives a https://pub-<hash>.r2.dev URL, or attach a custom domain

# upload (repeat after any model change)
npx wrangler r2 object put boxpick-models/clip_image_encoder.onnx --file backend/models/clip_image_encoder.onnx
npx wrangler r2 object put boxpick-models/clip_text_encoder.onnx  --file backend/models/clip_text_encoder.onnx
```

Then `--base-url https://pub-<hash>.r2.dev/` (or your custom domain).

GitHub Releases assets or a file on the VPS also work — anything that serves
the two files over HTTPS with correct `Content-Length`.

## First-run offline

The one launch that downloads models needs internet. If it fails (offline,
corrupt download) the app shows the startup-error screen; reopening retries.
After the first successful run, BoxPick is fully offline as before.
