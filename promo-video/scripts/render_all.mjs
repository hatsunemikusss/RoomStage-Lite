import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { bundle } from '@remotion/bundler';
import { renderMedia, selectComposition } from '@remotion/renderer';

const rootDir = path.resolve(import.meta.dirname, '..');
const outDir = path.join(rootDir, 'out');
fs.mkdirSync(outDir, { recursive: true });

const chromeCandidates = [
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
];
const browserExecutable = chromeCandidates.find((p) => fs.existsSync(p));
const concurrency = Math.max(2, Math.min(6, Math.floor(os.cpus().length / 2)));

console.log(`Bundling Remotion project (concurrency=${concurrency})...`);
const serveUrl = await bundle({
  entryPoint: path.join(rootDir, 'src', 'index.ts'),
  publicDir: path.join(rootDir, 'public'),
});

const targets = [
  { id: 'RoomStagePromo16x9', file: 'RoomStageLite-Promo-16x9.mp4' },
  { id: 'RoomStagePromo9x16', file: 'RoomStageLite-Promo-9x16.mp4' },
];

for (const t of targets) {
  const composition = await selectComposition({
    serveUrl,
    id: t.id,
    browserExecutable,
  });
  const outPath = path.join(outDir, t.file);
  let lastPct = -10;
  const t0 = Date.now();
  console.log(`\nRendering ${t.file} (${composition.width}x${composition.height} @ ${composition.fps}fps, ${composition.durationInFrames} frames)...`);
  await renderMedia({
    composition,
    serveUrl,
    codec: 'h264',
    crf: 18,
    audioCodec: 'aac',
    audioBitrate: '192k',
    pixelFormat: 'yuv420p',
    outputLocation: outPath,
    browserExecutable,
    concurrency,
    onProgress: ({ progress }) => {
      const pct = Math.floor(progress * 100);
      if (pct >= lastPct + 10) {
        lastPct = pct;
        console.log(`  [${t.file}] ${pct}%`);
      }
    },
  });
  const sizeMB = (fs.statSync(outPath).size / (1024 * 1024)).toFixed(2);
  const elapsedS = ((Date.now() - t0) / 1000).toFixed(1);
  console.log(`Done: ${outPath} (${sizeMB} MB in ${elapsedS}s)`);
}

console.log('\nALL PROMO VIDEOS RENDERED SUCCESSFULLY!');
