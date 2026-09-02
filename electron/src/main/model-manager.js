const { app } = require('electron');
const fs = require('fs');
const fsp = require('fs/promises');
const path = require('path');
const https = require('https');
const http = require('http');
const crypto = require('crypto');

// The two large CLIP ONNX files (~580 MB) are not bundled in the installer
// (see electron-builder.yml). On first launch we download them to
// %APPDATA%/BoxPick/models/ and verify them against models-manifest.json,
// which IS bundled. App updates never re-fetch them (they're version-stable).

function manifestPath() {
  return app.isPackaged
    ? path.join(process.resourcesPath, 'models-manifest.json')
    : path.join(__dirname, '..', '..', '..', 'backend', 'models-manifest.json');
}

function bundledModelsDir() {
  return app.isPackaged
    ? path.join(process.resourcesPath, 'models')
    : path.join(__dirname, '..', '..', '..', 'backend', 'models');
}

function sha256File(file) {
  return new Promise((resolve, reject) => {
    const h = crypto.createHash('sha256');
    const s = fs.createReadStream(file);
    s.on('error', reject);
    s.on('data', (d) => h.update(d));
    s.on('end', () => resolve(h.digest('hex')));
  });
}

function downloadTo(url, dest, onBytes, redirectsLeft = 5) {
  return new Promise((resolve, reject) => {
    const lib = url.startsWith('http:') ? http : https;
    const req = lib.get(url, (res) => {
      if ([301, 302, 303, 307, 308].includes(res.statusCode) && res.headers.location) {
        res.resume();
        if (redirectsLeft <= 0) return reject(new Error('too many redirects'));
        const next = new URL(res.headers.location, url).toString();
        return resolve(downloadTo(next, dest, onBytes, redirectsLeft - 1));
      }
      if (res.statusCode !== 200) {
        res.resume();
        return reject(new Error(`HTTP ${res.statusCode} for ${url}`));
      }
      const tmp = dest + '.part';
      const out = fs.createWriteStream(tmp);
      let received = 0;
      res.on('data', (chunk) => {
        received += chunk.length;
        onBytes(received);
      });
      res.pipe(out);
      out.on('error', reject);
      out.on('finish', () => out.close(() => fs.rename(tmp, dest, (e) => (e ? reject(e) : resolve()))));
    });
    req.on('error', reject);
    req.setTimeout(60_000, () => req.destroy(new Error('download timed out')));
  });
}

/**
 * Make sure every model file the sidecar needs is present and valid, and
 * return the directory to point MODELS_DIR at.
 *
 * onProgress({ phase, file, receivedBytes, totalBytes }) is called during
 * verification and download; phase is 'verify' | 'download' | 'done'.
 */
async function ensureModels(logger, onProgress = () => {}) {
  const bundled = bundledModelsDir();
  const bigOk = (dir) =>
    fs.existsSync(path.join(dir, 'clip_image_encoder.onnx')) &&
    fs.existsSync(path.join(dir, 'clip_text_encoder.onnx'));

  // Dev with a full local models/ folder: use it as-is, no download.
  if (!app.isPackaged && bigOk(bundled)) return bundled;

  const userModels = path.join(app.getPath('userData'), 'models');
  await fsp.mkdir(userModels, { recursive: true });

  // Mirror the small bundled models (faces/, tokenizer/) once so MODELS_DIR
  // is a single self-contained directory.
  for (const sub of ['faces', 'tokenizer']) {
    const src = path.join(bundled, sub);
    const dst = path.join(userModels, sub);
    if (fs.existsSync(src) && !fs.existsSync(dst)) {
      await fsp.cp(src, dst, { recursive: true });
    }
  }

  let manifest;
  try {
    manifest = JSON.parse(await fsp.readFile(manifestPath(), 'utf8'));
  } catch (e) {
    throw new Error(`AI-model manifest missing or unreadable: ${e.message}`);
  }
  const base = String(manifest.baseUrl || '').replace(/\/?$/, '/');
  if (!base || base.includes('REPLACE')) {
    throw new Error('AI-model host is not configured (models-manifest.json baseUrl)');
  }

  const total = manifest.files.reduce((s, f) => s + f.bytes, 0);
  let doneBytes = 0;

  for (const f of manifest.files) {
    const dest = path.join(userModels, f.name);
    if (fs.existsSync(dest)) {
      onProgress({ phase: 'verify', file: f.name, receivedBytes: doneBytes, totalBytes: total });
      if ((await sha256File(dest)) === f.sha256) {
        doneBytes += f.bytes;
        continue;
      }
      await fsp.rm(dest, { force: true });
    }

    logger && logger.log(`[models] downloading ${f.name} (${(f.bytes / 1e6).toFixed(0)} MB)`);
    await downloadTo(base + f.name, dest, (received) => {
      onProgress({ phase: 'download', file: f.name, receivedBytes: doneBytes + received, totalBytes: total });
    });

    const got = await sha256File(dest);
    if (got !== f.sha256) {
      await fsp.rm(dest, { force: true });
      throw new Error(`downloaded ${f.name} is corrupt (checksum mismatch) -- please reopen BoxPick to retry`);
    }
    doneBytes += f.bytes;
    logger && logger.log(`[models] ${f.name} ok`);
  }

  onProgress({ phase: 'done', receivedBytes: total, totalBytes: total });
  return userModels;
}

module.exports = { ensureModels };
