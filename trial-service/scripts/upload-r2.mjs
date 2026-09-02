import { S3Client } from '@aws-sdk/client-s3';
import { Upload } from '@aws-sdk/lib-storage';
import { createReadStream, statSync } from 'node:fs';
import path from 'node:path';

// Push one or more local files to an R2 bucket over the S3 API. `wrangler`
// can't do this here -- the OAuth login token has no R2 scope, and files
// over ~300 MB exceed the dashboard/`wrangler r2 object put` limit anyway.
//
//   R2_KEY=... R2_SECRET=... node scripts/upload-r2.mjs <bucket> <file> [file...]
//
// R2_KEY / R2_SECRET come from an "R2 API token" (Cloudflare dash -> R2 ->
// Manage R2 API Tokens -> Create, Object Read & Write). The key is on that
// bucket's key; the served URL is <custom-domain>/<basename>.
//
// Examples:
//   # a new app release -- push all three so auto-update works:
//   node scripts/upload-r2.mjs boxpick-models ../electron/release/BoxPick-Setup-0.1.0.exe ../electron/release/BoxPick-Setup-0.1.0.exe.blockmap ../electron/release/latest.yml
//   # the CLIP models:
//   node scripts/upload-r2.mjs boxpick-models ../backend/models/clip_image_encoder.onnx ../backend/models/clip_text_encoder.onnx
//
// latest.yml is uploaded with `Cache-Control: no-cache` so clients always see
// a new release immediately; still worth a cache purge on that one URL.

const ACCOUNT = '78856c66f94f1fc1006f9ba93f2eebfc';
const [KEY, SECRET] = [process.env.R2_KEY, process.env.R2_SECRET];
if (!KEY || !SECRET) throw new Error('set R2_KEY and R2_SECRET env vars (R2 API token)');

const [bucket, ...files] = process.argv.slice(2);
if (!bucket || files.length === 0) {
  throw new Error('usage: node scripts/upload-r2.mjs <bucket> <file> [file...]');
}

const s3 = new S3Client({
  region: 'auto',
  endpoint: `https://${ACCOUNT}.r2.cloudflarestorage.com`,
  credentials: { accessKeyId: KEY, secretAccessKey: SECRET },
});

const CONTENT_TYPE = {
  '.exe': 'application/vnd.microsoft.portable-executable',
  '.onnx': 'application/octet-stream',
  '.json': 'application/json',
  '.zip': 'application/zip',
  '.yml': 'text/yaml',
  '.blockmap': 'application/octet-stream',
};

for (const rel of files) {
  const file = path.resolve(rel);
  const key = path.basename(file);
  const size = statSync(file).size;
  const ext = path.extname(file).toLowerCase();
  const up = new Upload({
    client: s3,
    params: {
      Bucket: bucket,
      Key: key,
      Body: createReadStream(file),
      ContentType: CONTENT_TYPE[ext] || 'application/octet-stream',
      // The update manifest must never be served stale.
      CacheControl: ext === '.yml' ? 'no-cache, max-age=0' : undefined,
    },
  });
  up.on('httpUploadProgress', (p) =>
    process.stdout.write(`\r${key}: ${((p.loaded / size) * 100).toFixed(1)}%   `));
  await up.done();
  console.log(`\n${key} -> ${bucket} (${(size / 1e6).toFixed(0)} MB) done`);
}
