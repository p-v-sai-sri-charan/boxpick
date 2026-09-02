const { app, BrowserWindow } = require('electron');
const path = require('path');

// Must run before anything touches app.getPath('userData')/getName() -- this
// is the pre-rebrand app's old package.json "name", kept explicit here
// (rather than trusting package.json alone) so the effective app identity
// is deterministic across Electron versions. See sidecar-manager.js's
// resolveAppDataDir() for how an existing library under the old name gets
// picked up automatically instead of orphaned.
app.setName('BoxPick');

const { SidecarManager } = require('./sidecar-manager');
const { registerIpcHandlers } = require('./ipc-handlers');
const { createLogger } = require('./logger');
const { ensureModels } = require('./model-manager');

const logger = createLogger(path.join(app.getPath('userData'), 'logs'));
process.on('uncaughtException', (err) => {
  logger.log(`uncaughtException: ${err && err.stack ? err.stack : err}`);
});

const sidecar = new SidecarManager(logger);
let mainWindow = null;

async function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1150,
    height: 780,
    show: false,
    title: 'BoxPick',
    icon: path.join(__dirname, '..', '..', 'build', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, '..', 'preload', 'index.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  // show: false + maximize-before-show avoids a visible flash of the
  // unmaximized window on launch.
  mainWindow.once('ready-to-show', () => {
    mainWindow.maximize();
    mainWindow.show();
  });
  await mainWindow.loadFile(path.join(__dirname, '..', 'renderer', 'index.html'));
}

function maybeCheckForUpdates() {
  if (!app.isPackaged) return; // nothing to update against in dev mode
  let autoUpdater;
  try {
    ({ autoUpdater } = require('electron-updater'));
  } catch (e) {
    logger.log(`electron-updater unavailable: ${e}`);
    return;
  }
  // Feed: electron-builder.yml `publish: generic` -> downloads.getboxpick.com.
  // Downloads a newer version in the background and installs it on the next
  // quit (autoInstallOnAppQuit, the default). The user just restarts.
  autoUpdater.logger = { info: (m) => logger.log(`updater: ${m}`), warn: (m) => logger.log(`updater warn: ${m}`), error: (m) => logger.log(`updater error: ${m}`), debug: () => {} };
  autoUpdater.on('update-available', (i) => logger.log(`update available: ${i && i.version}`));
  autoUpdater.on('update-not-available', () => logger.log('no update available'));
  autoUpdater.on('update-downloaded', (i) => {
    logger.log(`update downloaded: ${i && i.version} -- will install on quit`);
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('app:updateReady', { version: i && i.version });
    }
  });
  autoUpdater.checkForUpdatesAndNotify().catch((e) => {
    logger.log(`update check skipped: ${e}`);
  });
}

app.whenReady().then(async () => {
  registerIpcHandlers(sidecar, () => mainWindow);

  await createWindow();
  mainWindow.webContents.send('sidecar:starting');

  try {
    const modelsDir = await ensureModels(logger, (p) => {
      if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send('models:progress', p);
    });
    await sidecar.start(modelsDir);
    logger.log(`sidecar ready at ${sidecar.baseUrl}`);
    mainWindow.webContents.send('sidecar:ready');
    maybeCheckForUpdates();
  } catch (e) {
    const detail = (e && e.stack) || String(e);
    logger.log(`failed to start sidecar: ${detail}`);
    mainWindow.webContents.send('sidecar:error', detail);
  }
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

let quitting = false;
app.on('before-quit', (event) => {
  if (quitting || !sidecar.proc) return;
  quitting = true;
  event.preventDefault();
  sidecar.stop().finally(() => app.exit(0));
});
