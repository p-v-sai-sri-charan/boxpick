const { app } = require('electron');
const { spawn } = require('child_process');
const net = require('net');
const crypto = require('crypto');
const path = require('path');
const fs = require('fs');

// Dev mode: spawn the sidecar via the backend's venv Python directly.
// Packaged mode (M4): spawn the PyInstaller-frozen executable that
// electron-builder copied into extraResources -- no Python install required
// on the end user's machine.
const DEV_BACKEND_DIR = path.join(__dirname, '..', '..', '..', 'backend');
const DEV_PYTHON_EXE = path.join(DEV_BACKEND_DIR, 'venv', 'Scripts', 'python.exe');

// Licensing service (Cloudflare Worker, see trial-service/). Build-time
// constant baked into the packaged app -- an env var of the same name still
// overrides it (dev, or support debugging). Empty string = licensing stays
// fully fail-open (no trial countdown, no paywall).
//
// Custom route api.getboxpick.com -> the worker (configured in
// trial-service/wrangler.toml). The *.workers.dev URL still works as a
// fallback if the custom domain isn't provisioned yet.
const DEFAULT_LICENSING_SERVICE_URL = 'https://api.getboxpick.com';

function getFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      server.close(() => resolve(port));
    });
  });
}

// BoxPick used to be named "AI Photo Org", which put its userData folder at
// %APPDATA%\aiphotoorg-electron\ (Electron derives the folder name from
// package.json's name/productName). Renaming the app must not orphan a
// user's already-indexed library sitting in that old folder -- if the new
// (BoxPick-named) userData dir has no library.db yet but the legacy one
// does, point APP_DATA_DIR at the legacy folder instead of copying
// potentially many GB of thumbnails around.
function resolveAppDataDir() {
  const currentDir = app.getPath('userData');
  const legacyDir = path.join(app.getPath('appData'), 'aiphotoorg-electron');
  const currentHasLibrary = fs.existsSync(path.join(currentDir, 'library.db'));
  const legacyHasLibrary = fs.existsSync(path.join(legacyDir, 'library.db'));
  if (!currentHasLibrary && legacyHasLibrary) {
    console.log(`[sidecar-manager] found pre-rebrand library at ${legacyDir}, using it`);
    return legacyDir;
  }
  return currentDir;
}

function resolveLaunch(port, token, onAppDataDir, modelsDir) {
  const appDataDir = resolveAppDataDir();
  if (onAppDataDir) onAppDataDir(appDataDir);

  if (app.isPackaged) {
    const resourcesDir = process.resourcesPath;
    const exePath = path.join(resourcesDir, 'backend', 'boxpick-backend.exe');
    return {
      command: exePath,
      args: [],
      cwd: path.dirname(exePath),
      env: {
        PORT: String(port),
        AUTH_TOKEN: token,
        APP_DATA_DIR: appDataDir,
        // Set by model-manager.ensureModels() -- %APPDATA%/BoxPick/models
        // once the CLIP files are downloaded. Falls back to the (small,
        // bundled) resources/models dir if that wasn't provided.
        MODELS_DIR: modelsDir || path.join(resourcesDir, 'models'),
        APP_VERSION: app.getVersion(),
        LICENSING_SERVICE_URL: process.env.LICENSING_SERVICE_URL || DEFAULT_LICENSING_SERVICE_URL,
      },
    };
  }

  return {
    command: DEV_PYTHON_EXE,
    args: ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(port)],
    cwd: DEV_BACKEND_DIR,
    env: {
      ...process.env,
      AUTH_TOKEN: token,
      APP_DATA_DIR: appDataDir,
      PYTHONIOENCODING: 'utf-8',
      APP_VERSION: app.getVersion(),
      ...(modelsDir ? { MODELS_DIR: modelsDir } : {}),
      // Dev: only the env var (unset by default -> licensing fail-open).
      // Set LICENSING_SERVICE_URL in your shell to exercise the trial/paywall.
      LICENSING_SERVICE_URL: process.env.LICENSING_SERVICE_URL || '',
    },
  };
}

class SidecarManager {
  constructor(logger = null) {
    this.proc = null;
    this.token = null;
    this.port = null;
    this.baseUrl = null;
    this.logger = logger; // optional { log(line) } -- see logger.js
    this.appDataDir = null; // set once start() resolves it -- see resolveAppDataDir()
  }

  _log(line) {
    console.log(`[sidecar-manager] ${line}`);
    if (this.logger) this.logger.log(line);
  }

  async start(modelsDir) {
    this.token = crypto.randomBytes(32).toString('hex');
    this.port = await getFreePort();
    this.baseUrl = `http://127.0.0.1:${this.port}`;

    const launch = resolveLaunch(this.port, this.token, (dir) => { this.appDataDir = dir; }, modelsDir);
    this._log(`spawning ${launch.command} ${launch.args.join(' ')}`);

    this.proc = spawn(launch.command, launch.args, {
      cwd: launch.cwd,
      env: launch.env,
    });

    // Mirror the sidecar's own stdout/stderr to a file -- in a packaged GUI
    // app process.stdout goes nowhere, so a Python-side crash (import error,
    // bad model file) is otherwise invisible. Best-effort.
    let sidecarLog = null;
    try {
      if (this.appDataDir) {
        const logDir = path.join(this.appDataDir, 'logs');
        fs.mkdirSync(logDir, { recursive: true });
        sidecarLog = fs.createWriteStream(path.join(logDir, 'sidecar.log'), { flags: 'a' });
        sidecarLog.write(`\n--- ${new Date().toISOString()} spawn ${launch.command} ---\n`);
      }
    } catch { /* logging is a convenience */ }

    this.proc.stdout.on('data', (d) => { process.stdout.write(`[sidecar] ${d}`); if (sidecarLog) sidecarLog.write(d); });
    this.proc.stderr.on('data', (d) => { process.stderr.write(`[sidecar] ${d}`); if (sidecarLog) sidecarLog.write(d); });
    this.proc.on('exit', (code) => {
      this._log(`sidecar exited with code ${code}`);
      this.proc = null;
    });
    this.proc.on('error', (err) => {
      this._log(`sidecar failed to spawn: ${err}`);
    });

    try {
      await this._waitForHealth();
    } catch (e) {
      this._log(`sidecar failed health check: ${e}`);
      throw e;
    }
  }

  async _waitForHealth(timeoutMs = 30000) {
    const start = Date.now();
    let lastErr = null;
    while (Date.now() - start < timeoutMs) {
      try {
        const res = await fetch(`${this.baseUrl}/health`, {
          headers: { Authorization: `Bearer ${this.token}` },
        });
        if (res.ok) return;
      } catch (e) {
        lastErr = e;
      }
      await new Promise((r) => setTimeout(r, 500));
    }
    throw new Error(`Sidecar did not become healthy in time: ${lastErr}`);
  }

  async call(pathName, options = {}) {
    const res = await fetch(`${this.baseUrl}${pathName}`, {
      ...options,
      headers: {
        ...(options.headers || {}),
        Authorization: `Bearer ${this.token}`,
        'Content-Type': 'application/json',
      },
    });
    const body = await res.json().catch(() => null);
    if (!res.ok) {
      throw new Error((body && body.detail) || `Sidecar request failed: ${res.status}`);
    }
    return body;
  }

  async stop() {
    if (!this.proc) return;
    try {
      await this.call('/shutdown', { method: 'POST' });
    } catch (e) {
      // sidecar may already be gone or unreachable -- fall through to kill
    }
    await new Promise((r) => setTimeout(r, 1000));
    if (this.proc) {
      this.proc.kill();
    }
  }
}

module.exports = { SidecarManager };
