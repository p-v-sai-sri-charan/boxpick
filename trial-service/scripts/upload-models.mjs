import { S3Client } from '@aws-sdk/client-s3';
import { Upload } from '@aws-sdk/lib-storage';
import { createReadStream, statSync } from 'node:fs';
import path from 'node:path';

const ACCOUNT = '78856c66f94f1fc1006f9ba93f2eebfc';
const [KEY, SECRET] = [process.env.R2_KEY, process.env.R2_SECRET];
if (!KEY || !SECRET) throw new Error('set R2_KEY and R2_SECRET env vars');

const s3 = new S3Client({
  region: 'auto',
  endpoint: `https://${ACCOUNT}.r2.cloudflarestorage.com`,
  credentials: { accessKeyId: KEY, secretAccessKey: SECRET },
});

const dir = 'H:/nexusagents/boxpick/backend/models';
for (const name of ['clip_image_encoder.onnx', 'clip_text_encoder.onnx']) {
  const file = path.join(dir, name);
  const size = statSync(file).size;
  const up = new Upload({
    client: s3,
    params: { Bucket: 'boxpick-models', Key: name, Body: createReadStream(file) },
  });
  up.on('httpUploadProgress', (p) =>
    process.stdout.write(`\r${name}: ${((p.loaded / size) * 100).toFixed(1)}%   `));
  await up.done();
  console.log(`\n${name} done`);
}
