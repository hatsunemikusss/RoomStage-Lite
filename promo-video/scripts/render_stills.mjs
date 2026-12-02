import fs from 'node:fs';
import path from 'node:path';
import { bundle } from '@remotion/bundler';
import { renderStill, selectComposition } from '@remotion/renderer';

const rootDir = path.resolve(import.meta.dirname, '..');
const outDir = path.join(rootDir, 'out', 'stills_v3');
fs.mkdirSync(outDir, { recursive: true });

const chromeCandidates = [
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
];
const browserExecutable = chromeCandidates.find((p) => fs.existsSync(p));

// Exact click frames to verify pixel-accurate cursor alignment!
const frames = [
  { name: '01-reveal', frame: 180 },
  { name: '02a-click-pc', frame: 360 + 132 },      // Scene 02 checkbox 1 click
  { name: '02b-click-bt', frame: 360 + 210 },      // Scene 02 checkbox 2 click
  { name: '02c-qr-scan', frame: 360 + 460 },       // Scene 02 QR laser (no stray cursor)
  { name: '04a-click-spatial', frame: 1800 + 192 }, // Scene 04 SPATIAL toggle click
  { name: '04b-click-21', frame: 1800 + 456 },     // Scene 04 2.1 preset click
  { name: '04c-click-pink', frame: 1800 + 732 },   // Scene 04 pink noise click
  { name: '04d-drag-db', frame: 1800 + 840 },      // Scene 04 dB slider drag
  { name: '05a-mobile-next', frame: 2760 + 192 },  // Scene 05 mobile next tap
  { name: '05b-mobile-vol', frame: 2760 + 400 },   // Scene 05 mobile vol drag + keep-alive copy
];

console.log('Bundling Remotion v3 project...');
const serveUrl = await bundle({
  entryPoint: path.join(rootDir, 'src', 'index.ts'),
  publicDir: path.join(rootDir, 'public'),
});

const composition = await selectComposition({
  serveUrl,
  id: 'RoomStagePromo16x9',
  browserExecutable,
});

for (const item of frames) {
  const outFile = path.join(outDir, `16x9-${item.name}.png`);
  await renderStill({
    composition,
    serveUrl,
    output: outFile,
    frame: item.frame,
    imageFormat: 'png',
    browserExecutable,
  });
  console.log(`Rendered 16x9-${item.name}.png (frame ${item.frame})`);
}
console.log('All v3 click-alignment keyframes rendered!');
