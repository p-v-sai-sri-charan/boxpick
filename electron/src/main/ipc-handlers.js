const { ipcMain, dialog, shell, app } = require('electron');
const { spawn } = require('child_process');
const path = require('path');
const os = require('os');
const fs = require('fs');

const SUPPORT_EMAIL = 'hello@getboxpick.com';

// Places real files on the OS clipboard (not just an image blob) so the
// user can Ctrl+V them into Explorer, email, Slack, WhatsApp Desktop, etc.
// Electron's own clipboard module has no cross-platform "file drop" write,
// so this shells out to PowerShell's Set-Clipboard, which does exactly
// that on Windows.
function sharePhotosViaClipboard(filePaths) {
  return new Promise((resolve, reject) => {
    if (!filePaths || filePaths.length === 0) {
      reject(new Error('no photos selected'));
      return;
    }
    const literalList = filePaths.map((p) => `'${p.replace(/'/g, "''")}'`).join(',');
    const script = `Set-Clipboard -LiteralPath @(${literalList})`;
    const proc = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', script]);
    let stderr = '';
    proc.stderr.on('data', (d) => { stderr += d; });
    proc.on('close', (code) => {
      if (code === 0) resolve();
      else reject(new Error(stderr.trim() || `powershell exited with code ${code}`));
    });
    proc.on('error', reject);
  });
}

// Pull one file back out of the Windows Recycle Bin by its original path.
// Uses the Shell.Application COM object; the "Restore" verb text is
// localized, so we match a set of known translations and fall back to the
// last verb (Explorer lists Restore first). Rejects if the item isn't found.
function restoreFromRecycleBin(originalPath) {
  return new Promise((resolve, reject) => {
    const script = `
$ErrorActionPreference = 'Stop'
$target = ${JSON.stringify(originalPath)}
$name = Split-Path $target -Leaf
$dir  = Split-Path $target -Parent
$shell = New-Object -ComObject Shell.Application
$bin = $shell.Namespace(0xA)
$done = $false
foreach ($item in @($bin.Items())) {
  $from = ''
  try { $from = [string]$item.ExtendedProperty('System.Recycle.DeletedFrom') } catch {}
  if ($item.Name -eq $name -and ($from -eq $dir -or $from -eq $target -or $from -eq ($dir + '\\'))) {
    $restoreNames = @('Restore','Restaurer','Wiederherstellen','Restaurar','Ripristina','Herstellen','Przywroc','Herstel','还原','復元')
    $verbs = @($item.Verbs())
    $v = $verbs | Where-Object { ($_.Name -replace '&','') -in $restoreNames } | Select-Object -First 1
    if (-not $v -and $verbs.Count -gt 0) { $v = $verbs[0] }
    if ($v) { $v.DoIt(); $done = $true; break }
  }
}
if (-not $done) { throw 'not found in recycle bin' }
`;
    const proc = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', script]);
    let stderr = '';
    proc.stderr.on('data', (d) => { stderr += d; });
    proc.on('close', (code) => (code === 0 ? resolve() : reject(new Error(stderr.trim() || `restore exited ${code}`))));
    proc.on('error', reject);
  });
}

function registerIpcHandlers(sidecar, getMainWindow) {
  ipcMain.handle('sidecar:health', () => sidecar.call('/health'));
  ipcMain.handle('sidecar:systemInfo', () => sidecar.call('/system/info'));
  ipcMain.handle('sidecar:diagnostics', () => sidecar.call('/system/diagnostics'));
  ipcMain.handle('sidecar:resetLibrary', (event, opts) =>
    sidecar.call('/system/reset-library', {
      method: 'POST',
      body: JSON.stringify(opts || {}),
    })
  );
  ipcMain.handle('sidecar:getProfile', () => sidecar.call('/system/profile'));
  ipcMain.handle('sidecar:setProfile', (event, profile) =>
    sidecar.call('/system/profile', { method: 'POST', body: JSON.stringify(profile) })
  );

  ipcMain.handle('sidecar:licenseStatus', () => sidecar.call('/license/status'));
  ipcMain.handle('sidecar:licenseActivate', (event, email) =>
    sidecar.call('/license/activate', { method: 'POST', body: JSON.stringify({ email }) })
  );
  ipcMain.handle('sidecar:licensePricing', (event, provider) => {
    const qs = provider ? `?provider=${encodeURIComponent(provider)}` : '';
    return sidecar.call(`/license/pricing${qs}`);
  });

  ipcMain.handle('sidecar:licenseCheckout', async (event, emailAddr, plan, provider) => {
    const { url } = await sidecar.call('/license/checkout', {
      method: 'POST',
      body: JSON.stringify({ email: emailAddr, plan, ...(provider ? { provider } : {}) }),
    });
    // Only ever hand the OS an https URL on a known payment host -- don't
    // blindly openExternal whatever the response contains.
    let host = '';
    try { const u = new URL(url); host = u.protocol === 'https:' ? u.hostname : ''; } catch { /* invalid */ }
    const allowed = /(^|\.)(rzp\.io|razorpay\.com|stripe\.com)$/.test(host);
    if (!allowed) throw new Error('unexpected checkout URL');
    await shell.openExternal(url);
    return { opened: true };
  });

  ipcMain.handle('sidecar:search', (event, query, limit, filters) =>
    sidecar.call('/search', {
      method: 'POST',
      body: JSON.stringify({ query, limit: limit || 20, ...(filters || {}) }),
    })
  );

  ipcMain.handle('sidecar:places', () => sidecar.call('/places'));
  ipcMain.handle('sidecar:placePhotos', (event, placeName) =>
    sidecar.call(`/places/${encodeURIComponent(placeName)}/photos`)
  );

  ipcMain.handle('sidecar:listMoods', () => sidecar.call('/moods'));
  ipcMain.handle('sidecar:moodPhotos', (event, mood) => sidecar.call(`/moods/${encodeURIComponent(mood)}/photos`));

  ipcMain.handle('sidecar:listDocuments', () => sidecar.call('/documents'));
  ipcMain.handle('sidecar:onThisDay', () => sidecar.call('/on-this-day'));
  ipcMain.handle('sidecar:listDuplicates', () => sidecar.call('/duplicates'));

  ipcMain.handle('sidecar:listPeople', () => sidecar.call('/people'));
  ipcMain.handle('sidecar:personPhotos', (event, personId) => sidecar.call(`/people/${personId}/photos`));
  ipcMain.handle('sidecar:renamePerson', (event, personId, name) =>
    sidecar.call(`/people/${personId}/name`, {
      method: 'POST',
      body: JSON.stringify({ name }),
    })
  );
  ipcMain.handle('sidecar:deletePerson', (event, personId) =>
    sidecar.call(`/people/${personId}`, { method: 'DELETE' })
  );
  ipcMain.handle('sidecar:mergePeople', (event, targetId, sourceIds) =>
    sidecar.call('/people/merge', {
      method: 'POST',
      body: JSON.stringify({ target_id: targetId, source_ids: sourceIds }),
    })
  );

  ipcMain.handle('sidecar:listCollections', (event, kind) => sidecar.call(`/collections?kind=${encodeURIComponent(kind)}`));
  ipcMain.handle('sidecar:createCollection', (event, kind, name) =>
    sidecar.call('/collections', { method: 'POST', body: JSON.stringify({ kind, name }) })
  );
  ipcMain.handle('sidecar:deleteCollection', (event, collectionId) =>
    sidecar.call(`/collections/${collectionId}`, { method: 'DELETE' })
  );
  ipcMain.handle('sidecar:collectionPhotos', (event, collectionId) =>
    sidecar.call(`/collections/${collectionId}/photos`)
  );
  ipcMain.handle('sidecar:addToCollection', (event, collectionId, photoIds) =>
    sidecar.call(`/collections/${collectionId}/photos`, {
      method: 'POST',
      body: JSON.stringify({ photo_ids: photoIds }),
    })
  );
  ipcMain.handle('sidecar:removeFromCollection', (event, collectionId, photoIds) =>
    sidecar.call(`/collections/${collectionId}/photos/remove`, {
      method: 'POST',
      body: JSON.stringify({ photo_ids: photoIds }),
    })
  );

  ipcMain.handle('sidecar:indexStart', (event, folders) =>
    sidecar.call('/index/start', {
      method: 'POST',
      body: JSON.stringify({ folders }),
    })
  );

  ipcMain.handle('sidecar:jobsStatus', () => sidecar.call('/jobs/status'));
  ipcMain.handle('sidecar:jobsPause', () => sidecar.call('/jobs/pause', { method: 'POST' }));
  ipcMain.handle('sidecar:jobsResume', () => sidecar.call('/jobs/resume', { method: 'POST' }));

  ipcMain.handle('sidecar:listFolders', () => sidecar.call('/folders'));
  ipcMain.handle('sidecar:removeFolder', (event, folderId) => sidecar.call(`/folders/${folderId}`, { method: 'DELETE' }));

  ipcMain.handle('sidecar:setProviderMode', (event, mode) =>
    sidecar.call('/system/provider', {
      method: 'POST',
      body: JSON.stringify({ provider_mode: mode }),
    })
  );

  ipcMain.handle('dialog:pickFolder', async () => {
    const result = await dialog.showOpenDialog(getMainWindow(), {
      properties: ['openDirectory'],
    });
    if (result.canceled || result.filePaths.length === 0) return null;
    return result.filePaths[0];
  });

  ipcMain.handle('shell:showInFolder', (event, filePath) => {
    shell.showItemInFolder(filePath);
  });

  // Duplicate-review "delete" action: send the real file to the Recycle Bin
  // (reversible, unlike a permanent delete) and only then soft-delete the DB
  // row -- if the trash step fails (e.g. file locked/already gone), the
  // photo correctly stays visible rather than disappearing from the library
  // while the file remains on disk.
  ipcMain.handle('shell:trashAndDeletePhoto', async (event, photoId, filePath) => {
    await shell.trashItem(filePath);
    return sidecar.call(`/photos/${photoId}`, { method: 'DELETE' });
  });

  // Batch version for "remove all duplicates in this group". Per-item result
  // so the renderer can show "removed 3, 1 failed" and offer undo on the ones
  // that worked. Never throws for a single bad item.
  ipcMain.handle('shell:trashPhotos', async (event, items) => {
    const results = [];
    for (const { photoId, path: filePath } of items || []) {
      try {
        await shell.trashItem(filePath);
        await sidecar.call(`/photos/${photoId}`, { method: 'DELETE' });
        results.push({ photoId, path: filePath, ok: true });
      } catch (e) {
        results.push({ photoId, path: filePath, ok: false, error: String(e && e.message ? e.message : e) });
      }
    }
    return { results };
  });

  // Undo: try to pull the file back out of the Recycle Bin, then re-link the
  // library row. If the OS restore fails (locale, item purged) we still
  // restore the row and tell the renderer the file must be recovered by hand.
  ipcMain.handle('shell:restorePhoto', async (event, photoId, filePath) => {
    let fileRestored = false;
    try {
      await restoreFromRecycleBin(filePath);
      fileRestored = true;
    } catch { /* fall through -- report it */ }
    // Only re-link the library row if the file is actually back on disk,
    // otherwise the row would point at a missing file.
    if (fileRestored) {
      try {
        await sidecar.call(`/photos/${photoId}/restore`, { method: 'POST' });
      } catch { /* sidecar may be down; row stays deleted, file is safe */ }
    }
    return { fileRestored };
  });

  ipcMain.handle('shell:openRecycleBin', () => shell.openExternal('shell:RecycleBinFolder'));

  ipcMain.handle('shell:sharePhotos', (event, filePaths) => sharePhotosViaClipboard(filePaths));

  ipcMain.handle('shell:shareApp', () => {
    const subject = encodeURIComponent('Check out BoxPick');
    const body = encodeURIComponent(
      "I've been using BoxPick to organize and search my photos locally with AI -- thought you might like it too."
    );
    return shell.openExternal(`mailto:?subject=${subject}&body=${body}`);
  });

  ipcMain.handle('shell:openLogsFolder', () => {
    const base = sidecar.appDataDir || app.getPath('userData');
    return shell.openPath(path.join(base, 'logs'));
  });

  // Gathered entirely on the Electron side, deliberately not calling the
  // sidecar -- this is used for the startup-error report, precisely the
  // situation where the sidecar is down and can't answer /system/diagnostics
  // itself.
  ipcMain.handle('app:basicDiagnostics', () => {
    const logsDir = path.join(sidecar.appDataDir || app.getPath('userData'), 'logs');
    let sidecarLogTail = null;
    try {
      const buf = fs.readFileSync(path.join(logsDir, 'sidecar.log'), 'utf-8');
      sidecarLogTail = buf.length > 4000 ? buf.slice(-4000) : buf;
    } catch { /* no log yet */ }
    return {
      appVersion: app.getVersion(),
      electronVersion: process.versions.electron,
      chromeVersion: process.versions.chrome,
      nodeVersion: process.versions.node,
      platform: `${os.type()} ${os.release()} (${process.arch})`,
      isPackaged: app.isPackaged,
      logsDir,
      sidecarLogTail,
    };
  });

  // A mailto: with the whole report in the body is unreliable -- it silently
  // does nothing when there's no default mail client, and Windows drops
  // mailto URIs past ~2 KB (a stack trace blows through that). So: always
  // write the report to a file the user can attach, open the logs folder,
  // and only *then* best-effort a short mailto. The renderer also copies the
  // text to the clipboard. Returns what actually happened.
  ipcMain.handle('shell:sendDiagnosticReport', async (event, reportText) => {
    const text = String(reportText || '').slice(0, 100_000);
    const logsDir = path.join(sidecar.appDataDir || app.getPath('userData'), 'logs');
    let savedTo = null;
    try {
      fs.mkdirSync(logsDir, { recursive: true });
      savedTo = path.join(logsDir, `diagnostic-report-${Date.now()}.txt`);
      fs.writeFileSync(savedTo, text, 'utf-8');
    } catch { savedTo = null; }

    if (savedTo) shell.showItemInFolder(savedTo);

    let mailOpened = false;
    try {
      const subject = encodeURIComponent('BoxPick diagnostic report');
      const body = encodeURIComponent(
        `Please describe what happened, then attach the report file:\n${savedTo || '(see the logs folder)'}\n\n` +
          '--- report also pasted below (may be truncated by your mail app) ---\n\n' +
          text.slice(0, 1500)
      );
      await shell.openExternal(`mailto:${SUPPORT_EMAIL}?subject=${subject}&body=${body}`);
      mailOpened = true;
    } catch { mailOpened = false; }

    return { savedTo, mailOpened, supportEmail: SUPPORT_EMAIL };
  });

  ipcMain.handle('app:quit', () => app.quit());
}

module.exports = { registerIpcHandlers };
