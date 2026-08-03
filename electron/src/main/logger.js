const fs = require('fs');
const path = require('path');

// Minimal file logger for diagnostics -- writes lifecycle events (sidecar
// start/stop/crash, uncaught exceptions) to userData/logs/electron.log so a
// user without a visible terminal (the packaged app) can still send us
// something useful. The detailed model/indexing logs live in the Python
// sidecar's own backend.log in the same directory.
function createLogger(logDir) {
  fs.mkdirSync(logDir, { recursive: true });
  const logPath = path.join(logDir, 'electron.log');
  const stream = fs.createWriteStream(logPath, { flags: 'a' });

  function log(line) {
    stream.write(`[${new Date().toISOString()}] ${line}\n`);
  }

  return { log, logPath, logDir };
}

module.exports = { createLogger };
